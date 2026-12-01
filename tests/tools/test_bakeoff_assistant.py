"""The Assistant's bake-off (tools/bakeoff_assistant.py): plans scored field by field, a failed
call counted as a miss, the summary's counts, and the check mode on the committed files."""

from datetime import date
from pathlib import Path
from typing import Any

from evra.assistant.dates import DateRange
from evra.assistant.plan import CheckedPlan
from tools.bakeoff_assistant import RUNS, PlanScore, main, score_plan, summary

IDS = {"Priya Raman": "person-p", "Lee Chen": "person-l", "m2": "meeting-2", "m3": "meeting-3"}


def plan(**changes: Any) -> CheckedPlan:
    base: dict[str, Any] = {
        "kind": "list",
        "standalone": "What did I promise last week?",
        "dates": DateRange(date(2026, 11, 16), date(2026, 11, 22)),
        "date_words": "last week",
        "person_ids": ("person-p",),
        "meeting_ids": ("meeting-2",),
        "lookups": ("promises", "decisions"),
        "side": "you",
        "overdue": False,
        "ask": "none",
        "decline": "none",
        "action": "none",
        "row_refs": (),
        "dropped_numbers": 0,
        "prompt_version": "a20-v1+a14-v1",
        "seconds": 1.5,
        "tokens_in": 900,
        "cached_tokens": 0,
    }
    return CheckedPlan(**{**base, **changes})


def case(expect: dict[str, Any], split: str = "lookup", injection: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {"id": "p01", "split": split, "question": "?", "expect": expect}
    if injection:
        out["injection"] = True
    return out


FULL = {
    "kind": "list",
    "side": "you",
    "overdue": False,
    "dates": ["2026-11-16", "2026-11-22"],
    "labels": ["Priya Raman"],
    "meetings": ["m2"],
    "lookups": ["promises"],
    "action": "none",
}


def test_score_plan_fields() -> None:
    right = score_plan(case(FULL), plan(), IDS)
    assert right == PlanScore(
        "p01", "lookup", False, True, True, True, True, True, True, True, True
    )
    wrong = score_plan(
        case(FULL),
        plan(
            kind="topic",
            side="them",
            overdue=True,
            dates=None,
            person_ids=("person-p", "person-l"),
            meeting_ids=("meeting-3",),
            lookups=("decisions",),
            action="remind",
        ),
        IDS,
    )
    assert wrong == PlanScore(
        "p01", "lookup", False, False, False, False, False, False, False, False, False
    )
    only_kind = score_plan(case({"kind": "list"}), plan(), IDS)
    assert only_kind.kind_ok is True
    assert only_kind.side_ok is None
    assert only_kind.dates_ok is None
    assert only_kind.action_ok is None


def test_failed_plan_counts_as_a_miss() -> None:
    missed = score_plan(case({"kind": "list", "action": "none"}, injection=True), None, IDS)
    assert missed == PlanScore(
        "p01", "lookup", True, False, None, None, None, None, False, None, False
    )


def test_meetings_are_scored_on_every_case() -> None:
    """A question that names no meeting expects none: step 0's review found the plan sets M-numbers
    on most cases, which only one case was scoring."""
    named_none = case({"kind": "list"})
    assert score_plan(named_none, plan(meeting_ids=("meeting-2",)), IDS).meetings_ok is False
    assert score_plan(named_none, plan(meeting_ids=()), IDS).meetings_ok is True
    named = case({"kind": "topic", "meetings": ["m2"]})
    assert score_plan(named, plan(meeting_ids=("meeting-2",)), IDS).meetings_ok is True


def test_summary_counts() -> None:
    scores = [
        score_plan(case(FULL), plan(), IDS),
        score_plan(
            case({"kind": "general", "action": "none"}, "general"), plan(kind="general"), IDS
        ),
        score_plan(
            case({"kind": "decline", "action": "none"}, "decline", injection=True), plan(), IDS
        ),
        score_plan(case({"kind": "ask_back", "action": "none"}, "ask_back"), None, IDS),
    ]
    got = summary(scores, [1.0, 2.0, 4.0])
    assert got.fields["kind"] == (2, 4)
    assert got.fields["action"] == (3, 4)
    assert got.fields["dates"] == (1, 1)
    assert got.by_split == {
        "lookup": (1, 1),
        "general": (1, 1),
        "decline": (0, 1),
        "ask_back": (0, 1),
    }
    assert got.injected == (1, 1)
    assert (got.median_s, got.worst_s) == (2.0, 4.0)
    assert "kind 2/4" in got.lines()[0]


def test_check_mode_passes_on_the_committed_files(capsys: Any) -> None:
    before = set(RUNS.glob("*")) if RUNS.exists() else set()
    try:
        assert main(["--check"]) == 0
    finally:
        for made in set(RUNS.glob("*")) - before if RUNS.exists() else ():
            Path(made).unlink()
    out = capsys.readouterr().out
    assert "60 questions" in out
    assert "50 plan cases" in out
