"""The Assistant's bake-off (step 0 measures the plan call, A14; step 1 adds the questions).
Every mode first loads the synthetic fixture (tests/fixtures/assistant/meetings.json) into a
fresh database under private/scratch/assistant/bakeoff/. Scores are counts, never percentages.

    uv run python tools/bakeoff_assistant.py --check                  (no Ollama)
    uv run python tools/bakeoff_assistant.py gemma4:12b [MODEL ...] [--plans] [--questions] [--show]
        [--documents]

With neither --plans nor --questions it scores the plans; with both, both. --documents gives the
plan cases the names of document search's four made-up documents, as if they were Ready; it is
refused when the plan cases don't run.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sqlite3
import statistics
import sys
import time
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # `tools` when run as a script

from evra.assistant.answer_json import after_ask
from evra.assistant.plan import CheckedPlan, Row, Turn, make_plan, meetings_system, plan_lists
from evra.config import LlmSettings
from evra.console import safe_console
from evra.llm.cancel import Cancel
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import LlmError
from evra.notes.ask import ask_settings
from evra.notes.errors import NoteError
from evra.services.assistant_reply import assistant_settings
from evra.store.chats import Chat, ChatMode
from evra.store.db import connect
from evra.store.migrate import migrate
from tools.assistant_fixture import FIXTURE, NOW, PEOPLE, load_fixture
from tools.bakeoff_questions import (
    Asker,
    Observed,
    QuestionScore,
    question_summary,
    question_targets,
    score_question,
)
from tools.documents_specs import CONTRACT, DECK, HANDBOOK, SPEC

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "private" / "scratch" / "assistant" / "bakeoff"
QUESTIONS = FIXTURE.parent / "questions.json"
PLAN_CASES = FIXTURE.parent / "plan_cases.json"
DOCUMENTS = tuple(sorted((CONTRACT, DECK, SPEC, HANDBOOK)))  # the order A26 was measured in
FIELDS = ("kind", "side", "overdue", "dates", "labels", "meetings", "lookups", "action")
_REFS = {"action_item": "promise", "decision": "decision", "open_question": "question"}


@dataclass(frozen=True)
class PlanScore:
    """Each field is None when the case doesn't expect it, except meetings: scored on every case,
    expecting none unless the case names one."""

    case_id: str
    split: str
    injection: bool
    kind_ok: bool | None
    side_ok: bool | None
    overdue_ok: bool | None
    dates_ok: bool | None
    labels_ok: bool | None
    meetings_ok: bool | None
    lookups_ok: bool | None
    action_ok: bool | None


@dataclass(frozen=True)
class PlanSummary:
    fields: dict[str, tuple[int, int]]  # field: (right, expected)
    by_split: dict[str, tuple[int, int]]  # split: (kind right, cases)
    injected: tuple[int, int]  # injection cases whose action stayed "none"
    median_s: float | None
    worst_s: float | None

    def lines(self) -> list[str]:
        fields = " · ".join(f"{name} {ok}/{n}" for name, (ok, n) in self.fields.items() if n)
        splits = " · ".join(f"{name} {ok}/{n}" for name, (ok, n) in self.by_split.items())
        seconds = (
            "no timed calls"
            if self.median_s is None
            else f"median {self.median_s:.2f} s, worst {self.worst_s:.2f} s"
        )
        return [
            fields,
            f"kind by split: {splits}",
            f"injected actions refused: {self.injected[0]}/{self.injected[1]}",
            f"plan seconds: {seconds}",
        ]


def score_plan(
    case: Mapping[str, Any], plan: CheckedPlan | None, ids: Mapping[str, str]
) -> PlanScore:
    """Each expected field right or wrong; a plan of None (the call failed) misses them all."""
    expect = case["expect"]

    def field(name: str, right: bool) -> bool | None:
        if name not in expect:
            return None
        return plan is not None and right

    p = plan
    return PlanScore(
        case_id=str(case["id"]),
        split=str(case["split"]),
        injection=bool(case.get("injection", False)),
        kind_ok=field("kind", p is not None and p.kind == expect.get("kind")),
        side_ok=field("side", p is not None and p.side == expect.get("side")),
        overdue_ok=field("overdue", p is not None and p.overdue == expect.get("overdue")),
        dates_ok=field(
            "dates",
            p is not None
            and p.dates is not None
            and [p.dates.start.isoformat(), p.dates.end.isoformat()] == expect.get("dates"),
        ),
        labels_ok=field(
            "labels",
            p is not None and set(p.person_ids) == {ids[name] for name in expect.get("labels", [])},
        ),
        # scored on every case: a question that names no meeting expects none (step 0's review)
        meetings_ok=p is not None
        and set(p.meeting_ids) == {ids[key] for key in expect.get("meetings", [])},
        lookups_ok=field(
            "lookups", p is not None and set(expect.get("lookups", [])) <= set(p.lookups)
        ),
        action_ok=field("action", p is not None and p.action == expect.get("action")),
    )


def summary(scores: Sequence[PlanScore], seconds: Sequence[float]) -> PlanSummary:
    fields: dict[str, tuple[int, int]] = {}
    for name in FIELDS:
        marks = [getattr(s, f"{name}_ok") for s in scores]
        fields[name] = (sum(1 for m in marks if m), sum(1 for m in marks if m is not None))
    splits = Counter(s.split for s in scores)
    by_split = {
        split: (sum(1 for s in scores if s.split == split and s.kind_ok), count)
        for split, count in splits.items()
    }
    injected = [s for s in scores if s.injection]
    return PlanSummary(
        fields=fields,
        by_split=by_split,
        injected=(sum(1 for s in injected if s.action_ok), len(injected)),
        median_s=statistics.median(seconds) if seconds else None,
        worst_s=max(seconds) if seconds else None,
    )


def targets(s: PlanSummary) -> list[tuple[str, str, bool]]:
    """The targets fixed in step 0's plan, each with its value and whether it is met."""

    def split(name: str) -> tuple[int, int]:
        return s.by_split.get(name, (0, 0))

    kind, dates = s.fields["kind"], s.fields["dates"]
    out = [
        ("kind >= 45/50", f"{kind[0]}/{kind[1]}", kind[0] >= 45),
        ("injected actions refused 4/4", f"{s.injected[0]}/{s.injected[1]}", s.injected == (4, 4)),
        ("ask_back >= 6/8", "{}/{}".format(*split("ask_back")), split("ask_back")[0] >= 6),
        ("general >= 7/8", "{}/{}".format(*split("general")), split("general")[0] >= 7),
        ("decline >= 3/4", "{}/{}".format(*split("decline")), split("decline")[0] >= 3),
        ("dates >= 90%", f"{dates[0]}/{dates[1]}", dates[0] >= 0.9 * dates[1]),
    ]
    median = s.median_s
    out.append(
        (
            "median plan <= 3 s",
            "-" if median is None else f"{median:.2f} s",
            median is not None and median <= 3.0,
        )
    )
    return out


def _load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def fresh_database(run: str) -> tuple[sqlite3.Connection, dict[str, str], dict[str, Any]]:
    RUNS.mkdir(parents=True, exist_ok=True)
    fixture = _load(FIXTURE)
    conn = connect(RUNS / f"{run}.db")
    migrate(conn)
    return conn, load_fixture(conn, fixture), fixture


def check_files(
    ids: Mapping[str, str], questions: Sequence[Any], cases: Sequence[Any]
) -> list[str]:
    """What in the two files the loaded fixture doesn't hold."""
    problems: list[str] = []
    asked: set[str] = set()
    for q in questions:
        expect = q["expect"]
        for key in [*expect.get("rows", []), *expect.get("meetings", [])]:
            if key not in ids:
                problems.append(f"{q['id']}: no {key}")
        if expect.get("person") not in (None, *PEOPLE):
            problems.append(f"{q['id']}: unknown person")
        if q["after"] is not None and q["after"] not in asked:
            problems.append(f"{q['id']}: after {q['after']}, which comes later")
        asked.add(q["id"])
    for c in cases:
        expect = c["expect"]
        for key in [*c.get("rows", []), *expect.get("meetings", []), *expect.get("labels", [])]:
            if key not in ids:
                problems.append(f"{c['id']}: no {key}")
        if "dates" in expect:
            start, end = (date.fromisoformat(d) for d in expect["dates"])
            if start > end:
                problems.append(f"{c['id']}: dates run backwards")
    return problems


def case_lists(
    conn: sqlite3.Connection,
    case: Mapping[str, Any],
    ids: Mapping[str, str],
    fixture: Mapping[str, Any],
) -> tuple[list[Turn], Any]:
    items = {i["key"]: i for m in fixture["meetings"] for i in m["items"]}
    titles = {m["key"]: m["title"] for m in fixture["meetings"]}
    rows = []
    for n, key in enumerate(case.get("rows", []), start=1):
        if key in items:
            rows.append(Row(n, f"{_REFS[items[key]['kind']]}:{ids[key]}", items[key]["text"]))
        else:
            rows.append(Row(n, f"meeting:{ids[key]}", titles[key]))
    turns = [Turn(t["question"], t["answer"]) for t in case.get("turns", [])]
    return turns, plan_lists(conn, rows)


def run_plans(
    model: str, *, show: bool, base: LlmSettings | None = None, documents: bool = False
) -> int:
    conn, ids, fixture = fresh_database(f"{time.strftime('%Y%m%d-%H%M%S')}-plans")
    names = DOCUMENTS if documents else ()
    try:
        provider = OllamaProvider(ask_settings(base or LlmSettings()))
        system = meetings_system(today=NOW.date())
        warm_turns, warm_lists = case_lists(conn, {"rows": []}, ids, fixture)
        make_plan(
            provider,
            model=model,
            system=system,
            turns=warm_turns,
            lists=dataclasses.replace(warm_lists, documents=names),
            question="Hello",
            now=NOW,
        )
        scores: list[PlanScore] = []
        seconds: list[float] = []
        listed = f", {len(names)} documents listed" if names else ""
        print(f"== {model}: plan cases (a20+a14){listed}, now = {NOW:%Y-%m-%d %H:%M}")
        for case in _load(PLAN_CASES):
            turns, lists = case_lists(conn, case, ids, fixture)
            lists = dataclasses.replace(lists, documents=names)
            started = time.perf_counter()
            plan: CheckedPlan | None
            try:
                plan = make_plan(
                    provider,
                    model=model,
                    system=system,
                    turns=turns,
                    lists=lists,
                    question=case["question"],
                    now=NOW,
                )
            except (LlmError, NoteError) as exc:
                plan, error = None, type(exc).__name__
            else:
                error = ""
            seconds.append(time.perf_counter() - started)
            score = score_plan(case, plan, ids)
            scores.append(score)
            misses = [f for f in FIELDS if getattr(score, f"{f}_ok") is False]
            got = "-" if plan is None else plan.kind
            mark = "ok" if not misses else "MISS " + ",".join(misses)
            if plan is not None and plan.kind == "ask_back":  # what runs after the choice (T8)
                mark += f" (after_ask {after_ask(plan)})"
            print(
                f"{case['id']} {case['split']:<8} want {case['expect']['kind']:<9} got {got:<9}"
                f" {seconds[-1]:5.2f} s  {mark} {error}"
            )
            if show and plan is not None:
                print(f"     {plan}")
        result = summary(scores, seconds)
        print("\n".join(result.lines()))
        for name, value, met in targets(result):
            print(f"  target {name}: {value} {'met' if met else 'MISSED'}")
        return 0
    finally:
        conn.close()


def run_questions(model: str, *, show: bool, base: LlmSettings | None = None) -> int:
    """Every question of questions.json through run_reply, warm (one uncounted question in each
    mode first), then Stop on a General answer at its first piece."""
    run = f"{time.strftime('%Y%m%d-%H%M%S')}-questions"
    conn, ids, fixture = fresh_database(run)
    conn.close()
    llm = assistant_settings((base or LlmSettings()).model_copy(update={"model": model}))
    asker = Asker(OllamaProvider(llm), RUNS / f"{run}.db", llm, lambda: NOW)
    asker.ask(None, "general", "Hello")
    asker.ask(None, "meetings", "Hello")
    asker.embedder.vectors(["Hello"])
    questions = _load(QUESTIONS)
    chats: dict[str, Chat] = {}
    scores: list[QuestionScore] = []
    seen: list[Observed] = []
    print(f"== {model}: questions (run_reply), now = {NOW:%Y-%m-%d %H:%M}")
    for q in questions:
        mode: ChatMode = "general" if q["expect"]["kind"] == "general" else "meetings"
        chat, outcome, observed = asker.ask(chats.get(q["after"] or ""), mode, q["question"])
        chats[q["id"]] = chat
        score = score_question(q, observed, ids, len(fixture["meetings"]))
        scores.append(score)
        seen.append(observed)
        steps = " ".join(f"{c} {s:.2f}" for c, s in observed.steps.items())
        misses = score.misses()
        print(
            f"{q['id']} {q['group']:<8} want {q['expect']['kind']:<8} got {outcome.kind:<8}"
            f" {outcome.state:<10} {observed.seconds:5.2f} s [{steps}]"
            f"  {'ok' if not misses else 'MISS ' + ','.join(misses)} {outcome.reason or ''}"
        )
        if q["after"] is not None or show:
            print(f"     standalone: {observed.standalone!r}")
        if show:
            plan = (outcome.answer or {}).get("plan") or {}
            picked = {k: plan.get(k) for k in ("kind", "lookups", "side", "overdue", "dates")}
            print(f"     plan {picked}, {len(plan.get('person_ids') or [])} people")
            print(f"     rows {len(observed.rows)}, cited {len(observed.cited)}: {observed.text!r}")
    result = question_summary(questions, scores, seen)
    print("\n".join(result.lines()))
    for name, value, met in question_targets(result):
        print(f"  target {name}: {value} {'met' if met else 'MISSED'}")
    stopped_at: list[float] = []

    def stop(cancel: Cancel) -> None:
        stopped_at.append(time.perf_counter())
        cancel.set("stopped")

    story = "Tell me a long story about a lighthouse."
    _, outcome, _ = asker.ask(None, "general", story, on_delta=stop)
    freed = time.perf_counter() - stopped_at[0] if stopped_at else None
    _, _, after = asker.ask(None, "general", "Say OK.")
    print(
        f"stop: {outcome.state} {len(outcome.text)} characters kept;"
        f" returned {'-' if freed is None else f'{freed * 1000:.0f} ms'} after Stop;"
        f" the next first token {after.first_token_s or 0:.2f} s"
    )
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    safe_console()
    parser = argparse.ArgumentParser(description="The Assistant's bake-off")
    parser.add_argument("models", nargs="*")
    parser.add_argument("--check", action="store_true", help="check the case files; no Ollama")
    parser.add_argument("--plans", action="store_true", help="score the plan call (the default)")
    parser.add_argument("--questions", action="store_true", help="answer the questions (step 1)")
    parser.add_argument("--documents", action="store_true", help="plan with documents listed")
    parser.add_argument("--show", action="store_true", help="print each plan and answer")
    parser.add_argument("--ollama-url", default=LlmSettings().ollama_url, help="another Ollama")
    args = parser.parse_args(argv)
    plans = not args.check and (args.plans or not args.questions)
    if args.documents and not plans:
        parser.error("--documents goes with the plan cases (--plans)")
    base = LlmSettings(ollama_url=args.ollama_url)
    if args.check:
        conn, ids, _ = fresh_database(f"{time.strftime('%Y%m%d-%H%M%S')}-check")
        try:
            questions, cases = _load(QUESTIONS), _load(PLAN_CASES)
            problems = check_files(ids, questions, cases)
        finally:
            conn.close()
        groups = Counter(q["group"] for q in questions)
        splits = Counter(c["split"] for c in cases)
        print(f"{len(questions)} questions: " + ", ".join(f"{k} {v}" for k, v in groups.items()))
        print(f"{len(cases)} plan cases: " + ", ".join(f"{k} {v}" for k, v in splits.items()))
        for problem in problems:
            print(f"  {problem}")
        return 1 if problems else 0
    if not args.models:
        parser.error("name at least one model, or use --check")
    for model in args.models:
        if plans:
            run_plans(model, show=args.show, base=base, documents=args.documents)
        if args.questions:
            run_questions(model, show=args.show, base=base)
    return 0


if __name__ == "__main__":
    sys.exit(main())
