"""General with Web answers (A22 plan, lookup, A23 answer) and My meetings never looking up."""

import json
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from evra.assistant.reply import Request
from evra.assistant.views import message_view
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import LlmUnavailable
from evra.store.db import connect
from evra.web.gather import Failure, Gathered, Source
from evra.web.plan import WebPlan
from tests.unit.assistant.reply_harness import Db, fixture_db, plan_reply, run, stored
from tests.unit.notes.fakes import FakeProvider

GENERAL = Request(mode="general", text="What is an okapi, and what is it worth in rupees?")
SOURCE = Source(
    1, "wikipedia", "Okapi", "https://en.wikipedia.org/wiki/Okapi", "en.wikipedia.org", "", "Text."
)


def web_plan(**over: Any) -> str:
    base: dict[str, Any] = {
        "wikipedia": [],
        "news": "",
        "weather": {"place": "", "days": 0},
        "rates": {"from": "", "to": ""},
        "pages": [],
    }
    base.update(over)
    return json.dumps(base)


class FakeWeb:
    """Stands in for WebSources: what `gather` returns or does, and the plans it was given."""

    def __init__(self, gathered: Gathered | None = None, *, stop: str | None = None) -> None:
        self.gathered = gathered or Gathered((SOURCE,), 1, 0)
        self.stop = stop
        self.budget_s = 20.0
        self.plans: list[WebPlan] = []

    def gather(self, plan: WebPlan, cancel: Cancel, *, spent_s: float = 0.0) -> Gathered:
        self.plans.append(plan)
        if self.stop:
            cancel.set(self.stop)
            from evra.llm.provider import LlmCancelled

            raise LlmCancelled(self.stop)
        return self.gathered


@pytest.fixture
def db(tmp_path: Path) -> Db:
    return fixture_db(tmp_path)


def test_web_off_answers_as_before(db: Db) -> None:
    provider = FakeProvider([], streams=["An okapi."])
    outcome, seen = run(provider, db[0], GENERAL, web=None)
    assert provider.calls == []
    assert [s for s, _ in seen.stages] == ["writing"]
    assert outcome.prompt_version == "a16-v1"


def test_empty_plan_answers_without_lookup(db: Db) -> None:
    provider = FakeProvider([web_plan()], streams=["An okapi."])
    web = FakeWeb()
    outcome, seen = run(provider, db[0], GENERAL, web=web)  # type: ignore[arg-type]
    assert [s for s, _ in seen.stages] == ["planning", "writing"]
    assert web.plans == []
    assert outcome.answer is None and outcome.state == "answered"
    assert (
        outcome.prompt_version
        == f"{load_part('a22_web_plan').version}+{load_part('a24_general_no_lookup').version}"
    )
    assert outcome.tokens_in == 200 and outcome.tokens_out == 100
    system = provider.stream_calls[0][0][0].content
    assert "no internet" not in system.lower() and "No web lookup was made" in system
    assert "Never say you are offline or cannot browse" in system
    assert outcome.prompt_version == f"{load_part('a22_web_plan').version}+a24-v2"


def test_web_off_keeps_the_no_internet_prompt(db: Db) -> None:
    provider = FakeProvider([], streams=["An okapi."])
    run(provider, db[0], GENERAL, web=None)
    assert "You have no internet" in provider.stream_calls[0][0][0].content


def test_plan_then_lookup_then_answer(db: Db) -> None:
    provider = FakeProvider(
        [web_plan(wikipedia=["Okapi"], rates={"from": "usd", "to": "inr"})],
        streams=["It is a giraffe relative [1]."],
    )
    gathered = Gathered(
        (SOURCE, Source(2, "rates", "USD to INR", "https://x.org/", "x.org", "2026-12-08", "t")),
        2,
        0,
    )
    outcome, seen = run(provider, db[0], GENERAL, web=FakeWeb(gathered))  # type: ignore[arg-type]
    assert seen.stages == [("planning", None), ("searching", 2), ("writing", None)]
    assert outcome.answer == {
        "sources": [
            {"n": 1, "tool": "wikipedia", "title": "Okapi",
             "url": "https://en.wikipedia.org/wiki/Okapi", "site": "en.wikipedia.org", "date": ""},
            {"n": 2, "tool": "rates", "title": "USD to INR", "url": "https://x.org/",
             "site": "x.org", "date": "2026-12-08"},
        ],
        "searches": [
            {"tool": "wikipedia", "text": "Okapi"}, {"tool": "rates", "text": "USD to INR"},
        ],
    }  # fmt: skip
    messages = provider.stream_calls[0][0]
    assert "You have no internet" not in messages[0].content
    assert '<source n="1" title="Okapi"' in messages[-1].content
    assert outcome.prompt_version == f"{load_part('a22_web_plan').version}+a23-v2"
    assert outcome.reason is None


OFFLINE = Gathered((), 1, 1, (Failure("wikipedia", None, "offline"),))


@pytest.mark.parametrize("code", ["blocked", "not_text", "http", "too_big", "bad_reply", "crashed"])
def test_a_refused_link_is_not_web_failed_and_is_listed_as_skipped(db: Db, code: str) -> None:
    provider = FakeProvider([web_plan(wikipedia=["Okapi"])], streams=["Hm."])
    gathered = Gathered((), 1, 1, (Failure("page", "https://intra.example/a.pdf", code),))
    outcome, _ = run(provider, db[0], GENERAL, web=FakeWeb(gathered))  # type: ignore[arg-type]
    assert outcome.reason is None
    assert outcome.answer is not None
    assert outcome.answer["skipped"] == [{"site": "intra.example", "why": code}]
    view = message_view(connect(db[0]), stored(1, outcome))
    assert view["skipped"] == [{"site": "intra.example", "why": code}] and view["sources"] == []


def test_a_lookup_that_read_nothing_tells_the_model_it_was_tried(db: Db) -> None:
    """A link that could not be read: the model hears a lookup was tried, never that none was,
    so it does not answer "I cannot browse" above the window's "Couldn't read" line."""
    provider = FakeProvider([web_plan(wikipedia=["Okapi"])], streams=["Hm."])
    gathered = Gathered((), 1, 1, (Failure("page", "https://intra.example/a.pdf", "not_text"),))
    run(provider, db[0], GENERAL, web=FakeWeb(gathered))  # type: ignore[arg-type]
    system = provider.stream_calls[0][0][0].content
    assert "You tried to look this up" in system and "No web lookup was made" not in system
    assert "Never say you are offline or cannot browse" in system


def test_a_timed_out_lookup_with_all_failed_is_web_failed_and_still_lists_the_link(db: Db) -> None:
    provider = FakeProvider([web_plan(wikipedia=["Okapi"])], streams=["Hm."])
    failures = (Failure("page", "https://a.example/x", "timeout"),)
    outcome, _ = run(provider, db[0], GENERAL, web=FakeWeb(Gathered((), 1, 1, failures)))  # type: ignore[arg-type]
    assert outcome.reason == "web_failed"
    assert outcome.answer is not None
    assert outcome.answer["skipped"] == [{"site": "a.example", "why": "timeout"}]


def test_some_failed_offline_is_not_web_failed(db: Db) -> None:
    provider = FakeProvider([web_plan(wikipedia=["Okapi"], news="x")], streams=["Ok [1]."])
    gathered = Gathered((SOURCE,), 2, 1, (Failure("news", None, "offline"),))
    outcome, _ = run(provider, db[0], GENERAL, web=FakeWeb(gathered))  # type: ignore[arg-type]
    assert outcome.reason is None


def test_all_sources_failed_answers_with_web_failed(db: Db) -> None:
    provider = FakeProvider([web_plan(wikipedia=["Okapi"])], streams=["From memory."])
    outcome, seen = run(provider, db[0], GENERAL, web=FakeWeb(OFFLINE))  # type: ignore[arg-type]
    assert outcome.reason == "web_failed" and outcome.text == "From memory."
    assert outcome.answer is None or "sources" not in outcome.answer
    assert len(provider.stream_calls) == 1
    assert "no internet" not in provider.stream_calls[0][0][0].content.lower()
    assert seen.stages == [("planning", None), ("searching", 1), ("writing", None)]


def test_some_failed_still_uses_the_rest(db: Db) -> None:
    provider = FakeProvider([web_plan(wikipedia=["Okapi"], news="x")], streams=["Ok [1]."])
    outcome, _ = run(provider, db[0], GENERAL, web=FakeWeb(Gathered((SOURCE,), 2, 1)))  # type: ignore[arg-type]
    assert outcome.reason is None and outcome.answer is not None


@pytest.mark.parametrize("reason", ["stopped", "recording"])
def test_stop_during_lookup(db: Db, reason: str) -> None:
    provider = FakeProvider([web_plan(wikipedia=["Okapi"])], streams=["never"])
    outcome, seen = run(provider, db[0], GENERAL, web=FakeWeb(stop=reason))  # type: ignore[arg-type]
    assert (outcome.state, outcome.reason) == ("stopped", reason)
    assert provider.stream_calls == []
    assert [s for s, _ in seen.stages] == ["planning", "searching"]


def test_stop_during_the_plan_call(db: Db) -> None:
    cancel = Cancel()
    cancel.set("stopped")
    provider = FakeProvider([web_plan()], streams=["never"])
    outcome, _ = run(provider, db[0], GENERAL, web=FakeWeb(), cancel=cancel)  # type: ignore[arg-type]
    assert (outcome.state, outcome.reason) == ("stopped", "stopped")
    assert provider.stream_calls == []


def test_a_plan_call_error_fails_like_the_answer_call(db: Db) -> None:
    class Down(FakeProvider):
        def chat_json(self, *args: Any, **kwargs: Any) -> Any:
            raise LlmUnavailable("down")

    outcome, _ = run(Down([]), db[0], GENERAL, web=FakeWeb())  # type: ignore[arg-type]
    assert (outcome.state, outcome.reason) == ("failed", "ollama_down")


def test_my_meetings_never_looks_up(db: Db) -> None:
    path, _ = db
    web = FakeWeb()
    provider = FakeProvider([plan_reply(kind="general")])
    outcome, seen = run(
        provider,
        path,
        Request(mode="meetings", text="Explain a Kalman filter."),
        web=web,  # type: ignore[arg-type]
    )
    assert web.plans == [] and outcome.kind == "general"
    assert len(provider.calls) == 1  # the meetings plan only, not A22
    assert "searching" not in [s for s, _ in seen.stages]


def test_the_log_has_no_lookup_content(db: Db) -> None:
    provider = FakeProvider([web_plan(wikipedia=["Okapi"])], streams=["Answer text."])
    with capture_logs() as logs:
        run(provider, db[0], GENERAL, web=FakeWeb())  # type: ignore[arg-type]
    blob = json.dumps(logs, default=str)
    for secret in ("okapi", "Okapi", "rupees", "wikipedia.org", "Answer text"):
        assert secret not in blob


def test_the_meetings_general_command_never_looks_up(db: Db) -> None:
    """`/general` in a meetings chat answers by A16 with no plan call, no lookup, no sources."""
    web = FakeWeb()
    provider = FakeProvider([], streams=["An okapi is a forest giraffe."])  # no chat_json reply
    request = Request(mode="meetings", text="/general What is an okapi?")
    outcome, seen = run(provider, db[0], request, web=web)  # type: ignore[arg-type]
    assert provider.calls == [] and web.plans == []  # no A22 plan call, no gather
    assert [s for s, _ in seen.stages] == ["writing"]
    assert (outcome.state, outcome.kind) == ("answered", "answer")
    assert outcome.prompt_version == "a16-v1"
    assert "You have no internet" in provider.stream_calls[0][0][0].content
    assert outcome.answer is None or "sources" not in outcome.answer
    view = message_view(connect(db[0]), stored(1, outcome))
    assert view["sources"] == []


def test_an_answer_that_is_not_in_the_sources_is_searched_for_once_more(db: Db) -> None:
    provider = FakeProvider(
        [web_plan(wikipedia=["Okapi"]), web_plan(wikipedia=["Okapi price"])],
        streams=["[web]", "It has no price [1]."],
    )
    outcome, seen = run(provider, db[0], GENERAL, web=FakeWeb())  # type: ignore[arg-type]
    assert [s for s, _ in seen.stages] == [
        "planning", "searching", "planning", "searching", "writing",
    ]  # fmt: skip
    assert outcome.text == "It has no price [1]." and outcome.answer is not None
    assert [s["text"] for s in outcome.answer["searches"]] == ["Okapi", "Okapi price"]
    first, second = (call[0][-1].content for call in provider.stream_calls)
    assert second.startswith(first) and "These are all the sources" in second


def test_asking_to_search_a_third_time_says_plainly_that_it_was_not_found(db: Db) -> None:
    provider = FakeProvider(
        [web_plan(wikipedia=["Okapi"]), web_plan(wikipedia=["Okapi price"])],
        streams=["[web]", "[web]"],
    )
    outcome, _ = run(provider, db[0], GENERAL, web=FakeWeb())  # type: ignore[arg-type]
    assert outcome.text == "I searched the web, but couldn't find that."
