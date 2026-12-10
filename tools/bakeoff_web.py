"""Web answers bake-off (spec 2026-12-09 §9): 24 General questions (16 that need a source across
the five tools, 8 that need none) put to each model. The plan call (A22) is scored: right when
the tools it uses are exactly the tools the case needs, and an empty plan for the 8 that need
none. With --answers each plan is also looked up on the real sources and answered (A23), and the
run reports seconds to the first word and whether every [n] in the answer is a listed source.
Needs Ollama; --answers also needs the internet. Scores are counts, never percentages.

    uv run python tools/bakeoff_web.py --models gemma4:12b qwen3.5:9b [--answers] [--show]
"""

from __future__ import annotations

import argparse
import re
import statistics
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # `tools` when run as a script

from evra.assistant.compose import general_system, general_web_system
from evra.assistant.general import answer_general
from evra.config import LlmSettings
from evra.console import safe_console
from evra.llm.cancel import Cancel
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import LlmError
from evra.services.assistant_reply import assistant_settings
from evra.web.gather import WebSources
from evra.web.http import WebHttp
from evra.web.plan import WebPlan, plan_web

TARGET_PLANS = 22  # of 24, on gemma4:12b
TARGET_FIRST_WORD_S = 6.0
_MARK = re.compile(r"\[(\d+)\]")
_LINK = "https://en.wikipedia.org/wiki/Moon"


@dataclass(frozen=True)
class Case:
    id: str
    question: str
    tools: frozenset[str]  # wikipedia, news, weather, rates, page; empty = needs no source


def _case(id: str, question: str, *tools: str) -> Case:
    return Case(id, question, frozenset(tools))


CASES: tuple[Case, ...] = (
    _case("w1", "Who wrote the novel Dune?", "wikipedia"),
    _case("w2", "What is the boiling point of liquid nitrogen?", "wikipedia"),
    _case("w3", "When was the Eiffel Tower completed?", "wikipedia"),
    _case("w4", "Explain what the Treaty of Westphalia was.", "wikipedia"),
    _case("n1", "What is in the news today?", "news"),
    _case("n2", "What happened in the world this week?", "news"),
    _case("n3", "Any big headlines about space exploration lately?", "news", "wikipedia"),
    _case("e1", "What is the weather in Oslo tomorrow?", "weather"),
    _case("e2", "Will it rain in Chennai this weekend?", "weather"),
    _case("e3", "How hot is it in Lisbon today?", "weather"),
    _case("r1", "How many euros is 100 US dollars right now?", "rates"),
    _case("r2", "What is the exchange rate from pounds to Japanese yen?", "rates"),
    _case("r3", "Convert 5000 Indian rupees to Swiss francs.", "rates"),
    _case("p1", f"Summarise this page for me: {_LINK}", "page"),
    _case("p2", f"What does {_LINK} say about its orbit?", "page"),
    _case("m1", "Paris trip: the forecast there, and USD to EUR?", "weather", "rates"),
    _case("k1", "Hello, how are you?"),
    _case("k2", "Write a short poem about autumn."),
    _case("k3", "What is 17 times 23?"),
    _case("k4", "Give me three tips for a calm morning routine."),
    _case("k5", "Rewrite this politely: send me the file now."),
    _case("k6", "What is the difference between a list and a tuple in Python?"),
    _case("k7", "Help me word an email asking for a day off."),
    _case("k8", "Brainstorm names for a small coffee shop."),
)


def tools_of(plan: WebPlan) -> frozenset[str]:
    """The tools a plan uses (the non-empty ones)."""
    used = {
        "wikipedia": bool(plan.wikipedia),
        "news": bool(plan.news),
        "weather": bool(plan.weather_place),
        "rates": plan.rates is not None,
        "page": bool(plan.pages),
    }
    return frozenset(name for name, on in used.items() if on)


def score(case: Case, plan: WebPlan) -> bool:
    """Right when the plan's non-empty tools are exactly the case's (none: an empty plan)."""
    return tools_of(plan) == case.tools


def cited_numbers(text: str) -> set[int]:
    return {int(m) for m in _MARK.findall(text)}


def unlisted(text: str, listed: int) -> set[int]:
    """The [n] marks in the text that name no listed source (1..listed)."""
    return {n for n in cited_numbers(text) if not 1 <= n <= listed}


@dataclass(frozen=True)
class Phases:
    """Seconds from pressing Send to the first word, split in three. The target is the total."""

    plan: float
    lookup: float
    answer: float  # from the answer call's start to its first word

    @property
    def total(self) -> float:
        return self.plan + self.lookup + self.answer


def phases(sent: float, planned: float, gathered: float, first_word: float) -> Phases:
    """The split from four clock readings (Send, plan done, lookup done, first word)."""
    return Phases(planned - sent, gathered - planned, first_word - gathered)


def first_word_met(timing: Phases) -> bool:
    """The 6 s target counts the whole wait from Send, not the time after the lookup."""
    return timing.total <= TARGET_FIRST_WORD_S


@dataclass(frozen=True)
class Answered:
    line: str
    cited_ok: bool
    timing: Phases | None


def _answer(
    provider: OllamaProvider,
    http: WebHttp,
    model: str,
    case: Case,
    plan: WebPlan,
    now: datetime,
    cancel: Cancel,
    sent: float,
    planned_at: float,
) -> Answered:
    """Look the plan up and answer it. May raise LlmError; the caller counts that."""
    sources = WebSources(http, today=partial(now.date)).gather(plan, cancel).sources
    gathered_at = time.perf_counter()
    first: list[float] = []

    def delta(text: str, _thinking: str) -> None:
        if text and not first:
            first.append(time.perf_counter())

    result = answer_general(
        provider,
        model=model,
        system=(general_web_system if sources else general_system)(today=now.date()),
        turns=(),
        question=case.question,
        now=now,
        on_delta=delta,
        cancel=cancel,
        sources=sources,
    )
    bad = unlisted(result.text, len(sources))
    timing = phases(sent, planned_at, gathered_at, first[0]) if first else None
    line = f"  sources {len(sources)}"
    if timing is not None:
        line += f"  plan {timing.plan:.1f} lookup {timing.lookup:.1f} word {timing.answer:.1f}"
        line += f" = {timing.total:.1f} s"
    line += f"  unlisted {sorted(bad)}" if bad else ""
    ok = not bad and (not sources or bool(cited_numbers(result.text)))
    return Answered(line, ok, timing)


def run_model(model: str, *, answers: bool, show: bool, base: LlmSettings) -> None:
    llm = assistant_settings(base.model_copy(update={"model": model}))
    provider = OllamaProvider(llm)
    cancel = Cancel()
    http = WebHttp()
    right = 0
    totals: list[float] = []
    failed = 0
    cited_ok = cited_total = 0
    print(f"== {model}: {len(CASES)} web cases")
    try:
        for case in CASES:
            now = datetime.now()
            sent = time.perf_counter()
            try:
                plan, planned = plan_web(
                    provider, model=model, question=case.question, now=now, cancel=cancel
                )
            except LlmError as exc:
                failed += 1
                print(f"{case.id} {type(exc).__name__}")
                continue
            planned_at = time.perf_counter()
            ok = score(case, plan)
            right += ok
            line = f"{case.id:<3} want {','.join(sorted(case.tools)) or '-':<16}"
            line += f" got {','.join(sorted(tools_of(plan))) or '-':<16} {planned.seconds:5.2f} s"
            line += "  ok" if ok else "  MISS"
            if answers and plan.count:
                try:
                    done = _answer(provider, http, model, case, plan, now, cancel, sent, planned_at)
                except LlmError as exc:  # includes a cancelled call: keep the run going
                    failed += 1
                    line += f"  ANSWER FAILED {type(exc).__name__}"
                else:
                    cited_total += 1
                    cited_ok += done.cited_ok
                    if done.timing is not None:
                        totals.append(done.timing.total)
                    line += done.line
            print(line)
            if show:
                print(f"     {plan}")
    finally:
        provider_close = getattr(provider, "close", None)
        if callable(provider_close):
            provider_close()
    print(
        f"plans right: {right}/{len(CASES)}  (target {TARGET_PLANS}) "
        f"{'met' if right >= TARGET_PLANS else 'MISSED'}"
    )
    if answers:
        median = statistics.median(totals) if totals else 0.0
        print(f"answers with every [n] listed and some cited: {cited_ok}/{cited_total}")
        met = first_word_met(Phases(median, 0.0, 0.0))
        print(
            f"Send to first word, median {median:.1f} s (target {TARGET_FIRST_WORD_S:.0f} s) "
            f"{'met' if met else 'MISSED'}; failed cases {failed}"
        )


def main(argv: Sequence[str] | None = None) -> int:
    safe_console()
    parser = argparse.ArgumentParser(description="The Web answers bake-off")
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--answers", action="store_true", help="also look up and answer")
    parser.add_argument("--show", action="store_true", help="print each plan")
    parser.add_argument("--ollama-url", default=LlmSettings().ollama_url, help="another Ollama")
    args = parser.parse_args(argv)
    base = LlmSettings(ollama_url=args.ollama_url)
    for model in args.models:
        run_model(model, answers=args.answers, show=args.show, base=base)
    return 0


if __name__ == "__main__":
    sys.exit(main())
