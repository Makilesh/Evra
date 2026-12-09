"""Run a web plan's lookups (spec §5): in parallel, inside a time budget and a token budget, and
number what comes back as sources [1], [2], ... in plan order. One slow or broken source never
sinks the rest. Logs carry counts and seconds, never a query, link, title or page text."""

from __future__ import annotations

import time
from collections.abc import Callable, Mapping
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import date
from functools import partial
from typing import Any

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


@dataclass(frozen=True)
class Gathered:
    sources: tuple[Source, ...]
    tried: int
    failed: int

    @property
    def all_failed(self) -> bool:
        return self.tried > 0 and self.failed == self.tried


Look = Callable[..., list[Found]]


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
        head = head.rpartition(" ")[0] or head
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
        self._budget_s = budget_s
        self._workers = workers
        self._token_budget = token_budget
        self._looks: Mapping[Tool, Look] = looks if looks is not None else _real_looks()

    def _jobs(self, plan: WebPlan) -> list[tuple[Tool, Callable[[], list[Found]]]]:
        lk, http = self._looks, self._http
        jobs: list[tuple[Tool, Callable[[], list[Found]]]] = [
            ("wikipedia", partial(lk["wikipedia"], http, query)) for query in plan.wikipedia
        ]
        if plan.news:
            jobs.append(("news", partial(lk["news"], http, plan.news, self._today())))
        if plan.weather_place:
            jobs.append(
                ("weather", partial(lk["weather"], http, plan.weather_place, plan.weather_days))
            )
        if plan.rates is not None:
            jobs.append(("rates", partial(lk["rates"], http, plan.rates[0], plan.rates[1])))
        jobs.extend(("page", partial(lk["page"], http, url)) for url in plan.pages)
        return jobs

    def gather(self, plan: WebPlan, cancel: Cancel) -> Gathered:
        """Raises LlmCancelled when `cancel` is set. Returns within about the budget however the
        sources behave: a lookup still running at the deadline is abandoned and counts as failed."""
        jobs = self._jobs(plan)
        if not jobs:
            return Gathered((), 0, 0)
        start = time.monotonic()
        deadline = start + self._budget_s
        # Not a `with` block: its exit would wait for lookups the deadline gave up on.
        pool = ThreadPoolExecutor(max_workers=self._workers)
        try:
            futures: list[Future[list[Found]]] = [pool.submit(job) for _, job in jobs]
            while True:
                if cancel.is_set():
                    raise LlmCancelled(cancel.reason or "stopped")
                remaining = deadline - time.monotonic()
                if remaining <= 0 or all(f.done() for f in futures):
                    break
                wait(futures, timeout=min(_POLL_S, remaining))
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

        failed = 0
        found: list[Found] = []
        for (tool, _), future in zip(jobs, futures, strict=True):
            if not future.done() or future.cancelled():
                failed += 1  # "timeout"
                continue
            err = future.exception()
            if err is None:
                found.extend(future.result())
                continue
            failed += 1
            if not isinstance(err, WebError):
                log.warning("web_lookup_crashed", tool=tool, error=type(err).__name__)
        sources = self._number(found)
        seconds = round(time.monotonic() - start, 2)
        log.info(
            "web_gathered",
            tools=sorted({tool for tool, _ in jobs}),
            tried=len(jobs),
            failed=failed,
            sources=len(sources),
            seconds=seconds,
        )
        return Gathered(sources, len(jobs), failed)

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
