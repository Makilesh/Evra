"""Run a web plan's lookups (spec §5): in parallel, inside a time budget and a token budget, and
number what comes back as sources [1], [2], ... in plan order. One slow or broken source never
sinks the rest. Logs carry counts and seconds, never a query, link, title or page text."""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import partial
from typing import Any
from urllib.parse import urlsplit

import structlog

from evra.llm.cancel import Cancel
from evra.llm.provider import LlmCancelled
from evra.web import news, pages, rates, weather, wikipedia
from evra.web.found import Found, Tool
from evra.web.http import WebError, WebHttp
from evra.web.plan import WebPlan

log = structlog.get_logger(__name__)

CHARS_PER_TOKEN = 4
_POLL_S = 0.05


@dataclass(frozen=True)
class Source:
    n: int
    tool: Tool
    title: str
    url: str
    site: str
    date: str
    text: str

    def view(self) -> dict[str, Any]:
        """Everything but the text: what the UI shows."""
        return {
            "n": self.n,
            "tool": self.tool,
            "title": self.title,
            "url": self.url,
            "site": self.site,
            "date": self.date,
        }


def _site(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:  # a typed link like "http://[::1" is not a URL
        return ""


@dataclass(frozen=True)
class Failure:
    """One lookup that gave nothing: its tool, the link for a page (else None) and why: a
    WebError code, "timeout" for a lookup unfinished at the deadline, "crashed" for the rest."""

    tool: Tool
    url: str | None
    code: str


NETWORK_CODES = frozenset({"offline", "timeout"})


@dataclass(frozen=True)
class Gathered:
    sources: tuple[Source, ...]
    tried: int
    failed: int
    failures: tuple[Failure, ...] = ()

    @property
    def all_failed(self) -> bool:
        return self.tried > 0 and self.failed == self.tried

    @property
    def web_down(self) -> bool:
        """Every lookup failed and at least one for want of a connection (not a refused link)."""
        return self.all_failed and any(f.code in NETWORK_CODES for f in self.failures)

    @property
    def skipped_links(self) -> list[dict[str, str]]:
        """The pasted links that could not be read: [{"site", "why"}], in plan order."""
        return [
            {"site": _site(f.url), "why": f.code}
            for f in self.failures
            if f.tool == "page" and f.url
        ]


Look = Callable[..., list[Found]]
Job = tuple[Tool, str | None, Callable[[], list[Found]]]


def _real_looks() -> dict[Tool, Look]:
    return {
        "wikipedia": wikipedia.look_up,
        "news": news.look_up,
        "weather": weather.look_up,
        "rates": rates.look_up,
        "page": pages.read,
    }


def _cut(text: str, limit: int) -> str:
    """At most `limit` characters, ending on a whole word."""
    if len(text) <= limit:
        return text
    head = text[:limit]
    if not text[limit].isspace():
        words = head.split()
        if len(words) > 1:
            head = head[: head.rindex(words[-1])]
    return head.rstrip()


def _shares(lengths: list[int], total: int) -> list[int]:
    """How many characters each source may keep. Earlier sources weigh more, every source keeps a
    useful share, and what a short source does not need goes to the rest."""
    n = len(lengths)
    weights = [2 * n - i for i in range(n)]
    limits = [0] * n
    open_ = list(range(n))
    room = total
    while open_:
        weight = sum(weights[i] for i in open_)
        small = [i for i in open_ if lengths[i] <= room * weights[i] / weight]
        if not small:
            for i in open_:
                limits[i] = int(room * weights[i] / weight)
            break
        for i in small:
            limits[i] = lengths[i]
            room -= lengths[i]
            open_.remove(i)
    return limits


class WebSources:
    def __init__(
        self,
        http: WebHttp,
        *,
        today: Callable[[], date],
        budget_s: float = 20.0,
        workers: int = 3,
        token_budget: int = 6000,
        looks: Mapping[Tool, Look] | None = None,
    ) -> None:
        self._http = http
        self._today = today
        self.budget_s = budget_s
        self._workers = workers
        self._token_budget = token_budget
        self._looks: Mapping[Tool, Look] = looks if looks is not None else _real_looks()

    def _jobs(self, plan: WebPlan) -> list[Job]:
        lk, http = self._looks, self._http
        jobs: list[Job] = [
            ("wikipedia", None, partial(lk["wikipedia"], http, query)) for query in plan.wikipedia
        ]
        if plan.news:
            jobs.append(("news", None, partial(lk["news"], http, plan.news, self._today())))
        if plan.weather_place:
            jobs.append(
                (
                    "weather",
                    None,
                    partial(lk["weather"], http, plan.weather_place, plan.weather_days),
                )
            )
        if plan.rates is not None:
            jobs.append(("rates", None, partial(lk["rates"], http, plan.rates[0], plan.rates[1])))
        jobs.extend(("page", url, partial(lk["page"], http, url)) for url in plan.pages)
        return jobs

    def gather(self, plan: WebPlan, cancel: Cancel, *, spent_s: float = 0.0) -> Gathered:
        """Raises LlmCancelled when `cancel` is set. Returns within about the budget, of which
        an earlier search for the same answer took `spent_s`,
        however the sources behave: a lookup still running at the deadline is abandoned and
        counts as failed."""
        jobs = self._jobs(plan)
        if not jobs:
            return Gathered((), 0, 0)
        start = time.monotonic()
        deadline = start + self.budget_s - spent_s
        # Daemon workers, so a lookup the deadline gave up on can never hold the app open. Every
        # gather has its own queues and stop flag: a late worker only ever writes into its own.
        todo: queue.SimpleQueue[int] = queue.SimpleQueue()
        done: queue.SimpleQueue[tuple[int, list[Found] | BaseException]] = queue.SimpleQueue()
        closed = threading.Event()
        for index in range(len(jobs)):
            todo.put(index)

        def work() -> None:
            while not closed.is_set():
                try:
                    index = todo.get_nowait()
                except queue.Empty:
                    return
                try:
                    done.put((index, jobs[index][2]()))
                except BaseException as err:  # one bad source never sinks the rest
                    done.put((index, err))

        results: dict[int, list[Found] | BaseException] = {}
        try:
            for _ in range(min(self._workers, len(jobs))):
                threading.Thread(target=work, daemon=True, name="web-lookup").start()
            while len(results) < len(jobs):
                if cancel.is_set():
                    raise LlmCancelled(cancel.reason or "stopped")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                try:
                    index, outcome = done.get(timeout=min(_POLL_S, remaining))
                    results[index] = outcome
                except queue.Empty:
                    pass
        finally:
            closed.set()

        failures: list[Failure] = []
        found: list[Found] = []
        for index, (tool, url, _) in enumerate(jobs):
            got = results.get(index)
            if got is None:  # still running or never started
                failures.append(Failure(tool, url, "timeout"))
            elif isinstance(got, WebError):
                failures.append(Failure(tool, url, got.code))
            elif isinstance(got, BaseException):
                failures.append(Failure(tool, url, "crashed"))
                log.warning("web_lookup_crashed", tool=tool, error=type(got).__name__)
            else:
                found.extend(got)
        failed = len(failures)
        sources = self._number(found)
        seconds = round(time.monotonic() - start, 2)
        log.info(
            "web_gathered",
            tools=sorted({tool for tool, _, _ in jobs}),
            tried=len(jobs),
            failed=failed,
            sources=len(sources),
            seconds=seconds,
        )
        return Gathered(sources, len(jobs), failed, tuple(failures))

    def _number(self, found: list[Found]) -> tuple[Source, ...]:
        seen: set[tuple[str, ...]] = set()
        kept: list[Found] = []
        for item in found:
            # A news page holds many items under one link; the rest are one source per link.
            key = (item.url, item.text) if item.tool == "news" else (item.url,)
            if key not in seen:
                seen.add(key)
                kept.append(item)
        limits = _shares([len(f.text) for f in kept], self._token_budget * CHARS_PER_TOKEN)
        return tuple(
            Source(n, f.tool, f.title, f.url, f.site, f.date, _cut(f.text, limit))
            for n, (f, limit) in enumerate(zip(kept, limits, strict=True), start=1)
        )
