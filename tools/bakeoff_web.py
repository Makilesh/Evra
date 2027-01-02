"""Web answers bake-off (spec 2026-12-09 §9): 24 General questions (16 that need a source across
the five tools, 8 that need none) put to each model. The plan call (A22) is scored: right when
the tools it uses are exactly the tools the case needs, and an empty plan for the 8 that need
none. With --answers each plan is also looked up on the real sources and answered (A23), and the
run reports seconds to the first word and whether every [n] in the answer is a listed source.
Needs Ollama; --answers also needs the internet. Scores are counts, never percentages.

    uv run python tools/bakeoff_web.py --models gemma4:12b qwen3.5:9b [--answers] [--show]
    uv run python tools/bakeoff_web.py --models gemma4:12b --follow-ups
    uv run python tools/bakeoff_web.py --models gemma4:12b --talk [--show]  (and the internet)
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import statistics
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # `tools` when run as a script

from evra.assistant.compose import Turn, general_system, general_web_system
from evra.assistant.general import answer_general
from evra.config import LlmSettings
from evra.console import safe_console
from evra.llm.cancel import Cancel
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import LlmError
from evra.services.assistant_reply import assistant_settings
from evra.store.chats import MemoryChats
from evra.talk.mind import PartnerMind
from evra.web.gather import WebSources
from evra.web.http import WebHttp
from evra.web.plan import WebPlan, plan_web

TARGET_PLANS = 22  # of 24, on gemma4:12b
TARGET_FOLLOW_UPS = 22  # of 24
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
    _case("w1", "Who is the current Prime Minister of Japan?", "wikipedia"),
    _case("w2", "What is the population of Lagos?", "wikipedia"),
    _case("w3", "When was the Eiffel Tower completed?", "wikipedia"),
    _case("w4", "Explain what the Treaty of Westphalia was.", "wikipedia"),
    _case("n1", "What is in the news today?", "news"),
    _case("n2", "What happened in the world this week?", "news"),
    _case("n3", "Any big headlines about space exploration lately?", "news"),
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


@dataclass(frozen=True)
class FollowUp:
    """A question whose subject is only in what was said before it: (the owner, Evra) turns."""

    id: str
    before: tuple[tuple[str, str], ...]
    question: str
    tool: str  # the one tool that can answer it
    subject: str  # a word the search must hold


def _after(
    id: str, owner: str, evra: str, question: str, subject: str, tool: str = "wikipedia"
) -> FollowUp:
    return FollowUp(id, ((owner, evra),), question, tool, subject)


_LATER = ("I might cook tonight.", "Pick something quick, so that you really do it.")

FOLLOW_UPS: tuple[FollowUp, ...] = (
    _after("f1", "Who runs Mistral AI?", "Arthur Mensch does.", "How old is he?", "mensch"),
    _after(
        "f2",
        "Tell me about Lagos.",
        "It is Nigeria's largest city.",
        "How many people live there?",
        "lagos",
    ),
    _after("f3", "Who wrote Dune?", "Frank Herbert wrote it.", "When did he die?", "herbert"),
    _after(
        "f4",
        "I'm off to Lisbon on Friday.",
        "Nice time of year for it.",
        "Will it rain?",
        "lisbon",
        "weather",
    ),
    _after(
        "f5",
        "I'm paying someone in Japan.",
        "Then you will want yen.",
        "So what's the rate from euros?",
        "jpy",
        "rates",
    ),
    _after(
        "f6",
        "What is the Artemis programme?",
        "NASA's plan to return to the Moon.",
        "Anything new on that this week?",
        "artemis",
        "news",
    ),
    _after(
        "f7",
        "My daughter is reading about Marie Curie.",
        "She won two Nobel Prizes.",
        "What was the second one for?",
        "curie",
    ),
    _after(
        "f8",
        "We are staying in Oslo.",
        "Pack for the cold.",
        "And the weather there tomorrow?",
        "oslo",
        "weather",
    ),
    _after(
        "f9",
        "What's the tallest building in the world?",
        "The Burj Khalifa in Dubai.",
        "When was it finished?",
        "burj",
    ),
    _after(
        "f10",
        "I like the band Radiohead.",
        "Their early records are loved.",
        "Where are they from, exactly?",
        "radiohead",
    ),
    _after("f11", "Who is the king of Norway?", "Harald V.", "And his wife?", "harald"),
    _after(
        "f12",
        "I get paid in Swiss francs.",
        "A steady currency.",
        "What's a hundred of them in dollars?",
        "chf",
        "rates",
    ),
    _after(
        "f13",
        "Tell me about the Eiffel Tower.",
        "It is an iron tower in Paris.",
        "So how high is it, anyway?",
        "eiffel",
    ),
    _after(
        "f14",
        "There was an earthquake in Chile.",
        "I hope everyone is safe.",
        "What's the latest on it?",
        "chile",
        "news",
    ),
    _after(
        "f15",
        "I want to read about Alan Turing.",
        "He helped found computer science.",
        "Where was he born?",
        "turing",
    ),
    _after(
        "f16",
        "We may move to Pune.",
        "It is a large city in India.",
        "How hot is it there this week?",
        "pune",
        "weather",
    ),
    _after("f17", "Who founded Ikea?", "Ingvar Kamprad.", "What year was that?", "ikea"),
    _after(
        "f18",
        "I saw the film Oppenheimer.",
        "Christopher Nolan made it.",
        "Did it win best picture?",
        "oppenheimer",
    ),
    _after(
        "f19",
        "Is Greenland a country?",
        "It is a self-governing part of Denmark.",
        "How big is it?",
        "greenland",
    ),
    _after(
        "f20",
        "What happened at Chernobyl?",
        "A reactor exploded in 1986.",
        "How far is that from Kyiv?",
        "chernobyl",
    ),
    FollowUp(
        "f21",
        (("Who painted Guernica?", "Pablo Picasso."), _LATER),
        "Where does that painting hang now?",
        "wikipedia",
        "guernica",
    ),
    FollowUp(
        "f22",
        (("I'm flying to Toronto.", "Long flight."), _LATER),
        "Back to my trip: is it snowing there?",
        "weather",
        "toronto",
    ),
    FollowUp(
        "f23",
        (("Who leads the World Bank?", "Ajay Banga."), _LATER),
        "What did he do before that job?",
        "wikipedia",
        "banga",
    ),
    FollowUp(
        "f24",
        (("Tell me about the Great Barrier Reef.", "It lies off Queensland."), _LATER),
        "How long is the reef we talked about?",
        "wikipedia",
        "reef",
    ),
)


def has_subject(case: FollowUp, plan: WebPlan) -> bool:
    """The search for it uses the right tool and names what the owner means."""
    said = {
        "wikipedia": " ".join(plan.wikipedia),
        "news": plan.news,
        "weather": plan.weather_place,
        "rates": " ".join(plan.rates or ()),
    }[case.tool]
    return case.subject in said.lower()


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


def run_follow_ups(model: str, *, show: bool, base: LlmSettings) -> None:
    provider = OllamaProvider(assistant_settings(base.model_copy(update={"model": model})))
    right = 0
    seconds: list[float] = []
    for case in FOLLOW_UPS:
        plan, planned = plan_web(
            provider,
            model=model,
            question=case.question,
            now=datetime.now(),
            cancel=Cancel(),
            turns=[Turn(*turn) for turn in case.before],
        )
        ok = has_subject(case, plan)
        right += ok
        seconds.append(planned.seconds)
        print(f"{case.id:<4}{planned.seconds:5.2f} s  {'ok' if ok else 'MISS'}")
        if show or not ok:
            print(f"     {case.question} -> {plan}")
    met = "met" if right >= TARGET_FOLLOW_UPS else "MISSED"
    print(f"follow-ups with their subject: {right}/{len(FOLLOW_UPS)} {met}")
    print(f"median {statistics.median(seconds):.2f} s a plan")


TALK_TURNS: tuple[tuple[str, bool], ...] = (  # what is said, and whether it needs the web
    ("What's the weather like in Oslo tomorrow?", True),
    ("How many euros do I get for a hundred dollars today?", True),
    ("Who's the prime minister of Japan right now?", True),
    ("What's been in the news this week?", True),
    ("how many people live in Lagos these days", True),
    ("Is it going to rain in Chennai this weekend?", True),
    ("When did the Eiffel Tower open, exactly?", True),
    ("Anything new on the Artemis moon missions?", True),
    ("What's the pound worth in yen at the moment?", True),
    ("Who runs the World Bank now?", True),
    ("I think I should quit my job and open a cafe.", False),
    ("I keep putting off my tax return.", False),
    ("What do you think, is it better to rent or to buy?", False),
    ("Give me a good first line for a wedding speech.", False),
    ("We should cut the price by half, everyone will come back.", False),
    ("What's seventeen times twenty three?", False),
    ("How does a heat pump work?", False),
    ("I decided to run a marathon, my knee hurts but it's fine.", False),
    ("Can you sum up what I've said so far?", False),
    ("Yes.", False),
)


def run_talk(model: str, *, show: bool, base: LlmSettings) -> None:
    """Each turn in a chat of its own, answered as a talk answers, with the real sources."""
    llm = base.model_copy(update={"model": model})
    web = WebSources(WebHttp(), today=lambda: datetime.now().date())
    chats = MemoryChats()
    mind = PartnerMind(
        connect=lambda: sqlite3.connect(":memory:"),
        memory=chats,
        llm=lambda: llm,
        provider_factory=OllamaProvider,
        now=datetime.now,
        renamed=lambda: None,
        web=lambda: web,
    )
    mind.load(Cancel())
    counts = {True: 0, False: 0}
    waits: list[float] = []
    for said, needs in TALK_TURNS:
        chat = chats.create(mode="general", title="Talk")
        chats.add(chat.id, role="user", mode="general", state="sent", text=said)
        chats.add(chat.id, role="assistant", mode="general", state="asking", kind="answer")
        searched: list[float] = []
        after: list[float] = []
        began = time.perf_counter()

        def heard(text: str, at: list[float] = after, since: list[float] = searched) -> None:
            if since and not at and text.strip():
                at.append(time.perf_counter())

        def search(at: list[float] = searched) -> None:
            at.append(time.perf_counter())

        result = mind.answer(chat.id, said, heard, search, Cancel())
        counts[needs] += bool(searched)
        if after:
            waits.append(after[0] - began)
        wait = f"{waits[-1]:5.2f} s" if after else "       "
        print(f"{'ok  ' if bool(searched) == needs else 'MISS'} {wait}  {said}")
        if show:
            print(f"       {result.text}\n       {(result.web or {}).get('searches')}")
    met = counts[True] >= 9 and counts[False] <= 1
    print(
        f"looked up: {counts[True]}/10 that need it, {counts[False]}/10 others",
        "met" if met else "MISSED",
    )
    if waits:
        median, worst = statistics.median(waits), max(waits)
        print(f"to the answer's first word: median {median:.1f} s, worst {worst:.1f} s")


def main(argv: Sequence[str] | None = None) -> int:
    safe_console()
    parser = argparse.ArgumentParser(description="The Web answers bake-off")
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--answers", action="store_true", help="also look up and answer")
    parser.add_argument("--follow-ups", action="store_true", help="only the 24 follow-ups")
    parser.add_argument("--talk", action="store_true", help="only the 20 spoken turns")
    parser.add_argument("--show", action="store_true", help="print each plan")
    parser.add_argument("--ollama-url", default=LlmSettings().ollama_url, help="another Ollama")
    args = parser.parse_args(argv)
    base = LlmSettings(ollama_url=args.ollama_url)
    for model in args.models:
        if args.talk:
            run_talk(model, show=args.show, base=base)
            continue
        if args.follow_ups:
            run_follow_ups(model, show=args.show, base=base)
            continue
        run_model(model, answers=args.answers, show=args.show, base=base)
    return 0


if __name__ == "__main__":
    sys.exit(main())
