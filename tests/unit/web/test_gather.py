from __future__ import annotations

import threading
import time
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest
from structlog.testing import capture_logs

from evra.llm.cancel import Cancel
from evra.llm.provider import LlmCancelled
from evra.web.found import Found, Tool
from evra.web.gather import Failure, Gathered, Source, WebSources
from evra.web.http import WebError
from evra.web.plan import WebPlan

HTTP: Any = object()
TODAY = date(2026, 12, 9)


def found(tool: Tool, name: str, text: str = "some text here") -> Found:
    return Found(tool, name, f"https://x.example/{name}", "x.example", text)


def fake(tool: Tool, name: str, text: str = "some text here") -> Callable[..., list[Found]]:
    def look(*args: Any, **kwargs: Any) -> list[Found]:
        return [found(tool, name, text)]

    return look


def raising(*args: Any, **kwargs: Any) -> list[Found]:
    raise WebError("offline")


FULL = WebPlan(
    wikipedia=("a", "b"),
    news="news words",
    weather_place="Paris",
    weather_days=2,
    rates=("USD", "INR"),
    pages=("https://p.example/1",),
)


def sources(looks: dict[Tool, Callable[..., list[Found]]], **kw: Any) -> WebSources:
    return WebSources(HTTP, today=lambda: TODAY, looks=looks, **kw)


def test_numbers_sources_in_plan_order() -> None:
    def wiki(http: Any, query: str) -> list[Found]:
        if query == "a":
            time.sleep(0.1)  # finishes after "b": numbering still follows the plan
        return [found("wikipedia", query), found("wikipedia", query)]  # a duplicate URL

    looks: dict[Tool, Callable[..., list[Found]]] = {
        "wikipedia": wiki,
        "news": fake("news", "n"),
        "weather": fake("weather", "w"),
        "rates": fake("rates", "r"),
        "page": fake("page", "p"),
    }
    got = sources(looks).gather(FULL, Cancel())
    assert [(s.n, s.tool, s.title) for s in got.sources] == [
        (1, "wikipedia", "a"),
        (2, "wikipedia", "b"),
        (3, "news", "n"),
        (4, "weather", "w"),
        (5, "rates", "r"),
        (6, "page", "p"),
    ]
    assert got.tried == 6 and got.failed == 0 and not got.all_failed


def test_view_leaves_out_the_text() -> None:
    got = sources({"rates": fake("rates", "r", "secret body")}).gather(
        WebPlan(rates=("USD", "INR")), Cancel()
    )
    view = got.sources[0].view()
    assert "text" not in view
    assert view["n"] == 1 and view["tool"] == "rates" and view["url"] == "https://x.example/r"
    assert isinstance(got.sources[0], Source)


def test_one_failure_keeps_the_rest() -> None:
    looks: dict[Tool, Callable[..., list[Found]]] = {
        "wikipedia": fake("wikipedia", "a"),
        "news": raising,
        "weather": fake("weather", "w"),
        "rates": fake("rates", "r"),
        "page": fake("page", "p"),
    }
    got = sources(looks).gather(FULL, Cancel())
    assert got.failed == 1  # only news fails; the second wikipedia query repeats "a"
    assert {s.tool for s in got.sources} == {"wikipedia", "weather", "rates", "page"}


def test_a_non_web_error_counts_as_failed_without_sinking_the_rest() -> None:
    def boom(*args: Any, **kwargs: Any) -> list[Found]:
        raise ValueError("secret query text")

    got = sources({"news": boom, "rates": fake("rates", "r")}).gather(
        WebPlan(news="x", rates=("USD", "INR")), Cancel()
    )
    assert got.failed == 1 and [s.tool for s in got.sources] == ["rates"]


def test_all_failed() -> None:
    looks: dict[Tool, Callable[..., list[Found]]] = {
        t: raising for t in ("wikipedia", "news", "weather", "rates", "page")
    }
    got = sources(looks).gather(FULL, Cancel())
    assert got.all_failed and got.sources == () and got.tried == 6 and got.failed == 6


def test_failures_keep_tool_url_and_code() -> None:
    def blocked(*args: Any, **kwargs: Any) -> list[Found]:
        raise WebError("blocked")

    def boom(*args: Any, **kwargs: Any) -> list[Found]:
        raise ValueError("x")

    def slow(*args: Any, **kwargs: Any) -> list[Found]:
        time.sleep(1)
        return []

    looks: dict[Tool, Callable[..., list[Found]]] = {
        "page": blocked, "news": boom, "rates": slow, "weather": fake("weather", "w")
    }  # fmt: skip
    plan = WebPlan(
        news="x", rates=("USD", "INR"), weather_place="Paris", weather_days=1,
        pages=("https://p.example/1",),
    )  # fmt: skip
    got = sources(looks, budget_s=0.2).gather(plan, Cancel())
    by_tool = {f.tool: f for f in got.failures}
    assert by_tool["page"].url == "https://p.example/1" and by_tool["page"].code == "blocked"
    assert by_tool["news"].url is None and by_tool["news"].code == "crashed"
    assert by_tool["rates"].code == "timeout"
    assert got.failed == 3 and not got.all_failed


def test_a_malformed_link_that_failed_is_still_listed() -> None:
    got = Gathered((), 1, 1, (Failure("page", "http://[::1", "blocked"),))
    assert got.skipped_links == [{"site": "", "why": "blocked"}]


def test_empty_plan_is_not_all_failed() -> None:
    got = sources({}).gather(WebPlan(), Cancel())
    assert got == Gathered((), 0, 0) and not got.all_failed


def test_trims_to_the_token_budget() -> None:
    big = " ".join(f"w{i}" for i in range(4000))
    looks: dict[Tool, Callable[..., list[Found]]] = {
        "wikipedia": lambda http, q: [found("wikipedia", q, big)],
        "news": fake("news", "n", big),
    }
    plan = WebPlan(wikipedia=("a", "b"), news="k")
    got = sources(looks, token_budget=6000).gather(plan, Cancel())
    lengths = [len(s.text) for s in got.sources]
    assert len(lengths) == 3 and sum(lengths) <= 24_000
    assert lengths[0] > lengths[-1] > 4_000
    for s in got.sources:  # cut at a word boundary
        assert s.text == " ".join(s.text.split()) and s.text.split()[-1] in big.split()


def test_short_sources_are_kept_whole() -> None:
    got = sources({"rates": fake("rates", "r", "1 USD = 83 INR")}).gather(
        WebPlan(rates=("USD", "INR")), Cancel()
    )
    assert got.sources[0].text == "1 USD = 83 INR"


def test_stop_ends_gathering() -> None:
    release = threading.Event()

    def slow(*args: Any, **kwargs: Any) -> list[Found]:
        release.wait(5)
        return []

    cancel = Cancel()
    threading.Timer(0.2, cancel.set, args=("stopped",)).start()
    start = time.monotonic()
    try:
        with pytest.raises(LlmCancelled):
            sources({"news": slow}).gather(WebPlan(news="x"), cancel)
        assert time.monotonic() - start < 1.5
    finally:
        release.set()


def test_already_stopped_raises_at_once() -> None:
    cancel = Cancel()
    cancel.set("stopped")
    with pytest.raises(LlmCancelled):
        sources({"news": fake("news", "n")}).gather(WebPlan(news="x"), cancel)


def test_budget_seconds() -> None:
    release = threading.Event()

    def slow(*args: Any, **kwargs: Any) -> list[Found]:
        release.wait(5)
        return [found("news", "n")]

    looks: dict[Tool, Callable[..., list[Found]]] = {
        "news": slow,
        "rates": fake("rates", "r"),
    }
    start = time.monotonic()
    try:
        got = sources(looks, budget_s=0.2).gather(WebPlan(news="x", rates=("USD", "INR")), Cancel())
        assert time.monotonic() - start < 1.0
    finally:
        release.set()
    assert got.failed == 1 and got.tried == 2
    assert [s.tool for s in got.sources] == ["rates"]


def test_queued_lookups_past_the_deadline_count_as_failed() -> None:
    release = threading.Event()

    def slow(*args: Any, **kwargs: Any) -> list[Found]:
        release.wait(5)
        return []

    plan = WebPlan(wikipedia=("a", "b"), pages=("https://p.example/1",), news="n")
    try:
        got = sources(
            {"wikipedia": slow, "news": slow, "page": slow}, budget_s=0.2, workers=1
        ).gather(plan, Cancel())
    finally:
        release.set()
    assert got.tried == 4 and got.failed == 4


def test_lookups_run_on_daemon_threads() -> None:
    seen: list[bool] = []

    def look(*args: Any, **kwargs: Any) -> list[Found]:
        seen.append(threading.current_thread().daemon)
        return []

    sources({"news": look}).gather(WebPlan(news="x"), Cancel())
    assert seen == [True]


def test_cuts_on_any_whitespace() -> None:
    text = "alpha\nbeta\tgamma\ndelta"
    got = sources({"news": fake("news", "n", text)}, token_budget=3).gather(  # 12 chars
        WebPlan(news="x"), Cancel()
    )
    assert got.sources[0].text == "alpha\nbeta"


def test_a_late_lookup_never_writes_into_a_later_gather() -> None:
    release = threading.Event()
    calls = 0

    def look(*args: Any, **kwargs: Any) -> list[Found]:
        nonlocal calls
        calls += 1
        if calls == 1:
            release.wait(5)
            return [found("news", "late")]
        return [found("news", "fresh")]

    ws = sources({"news": look}, budget_s=0.2)
    try:
        first = ws.gather(WebPlan(news="x"), Cancel())
        assert first.failed == 1
        second = ws.gather(WebPlan(news="x"), Cancel())
    finally:
        release.set()
    time.sleep(0.1)
    assert [s.title for s in second.sources] == ["fresh"]


def test_web_gathered_logs_counts_only() -> None:
    def boom(*args: Any, **kwargs: Any) -> list[Found]:
        raise ValueError("secret-query-text")

    looks: dict[Tool, Callable[..., list[Found]]] = {
        "wikipedia": lambda http, q: [found("wikipedia", "SecretTitle", "secret-page-text")],
        "news": boom,
    }
    plan = WebPlan(wikipedia=("secret-query",), news="secret-news")
    with capture_logs() as logs:
        sources(looks).gather(plan, Cancel())
    loud = [r for r in logs if r["log_level"] not in ("debug",)]
    done = [r for r in loud if r["event"] == "web_gathered"]
    assert len(done) == 1
    assert set(done[0]) == {
        "event",
        "log_level",
        "tools",
        "tried",
        "failed",
        "sources",
        "seconds",
    }
    assert done[0]["tools"] == ["news", "wikipedia"] and done[0]["failed"] == 1
    crashed = [r for r in loud if r["event"] == "web_lookup_crashed"]
    assert len(crashed) == 1 and crashed[0]["log_level"] == "warning"
    assert set(crashed[0]) == {"event", "log_level", "tool", "error"}
    assert crashed[0]["error"] == "ValueError"
    text = repr(loud)
    for secret in ("secret-query", "secret-news", "SecretTitle", "secret-page-text", "x.example"):
        assert secret not in text
