"""The Assistant's bake-off (tools/bakeoff_assistant.py): plans scored field by field, a failed
call counted as a miss, the summary's counts, and the check mode on the committed files."""

import dataclasses
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from evra.assistant.dates import DateRange
from evra.assistant.plan import CheckedPlan
from tools import bakeoff_assistant as bakeoff
from tools.bakeoff_assistant import RUNS, PlanScore, main, score_plan, summary
from tools.bakeoff_questions import (
    Observed,
    QuestionScore,
    keyword_hit,
    question_summary,
    question_targets,
    score_question,
)
from tools.documents_specs import CONTRACT, DECK, HANDBOOK, SPEC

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


# --- step 1's questions (--questions) ------------------------------------------------------------

KEYS = {
    "m1": "meeting-1",
    "m4": "meeting-4",
    "m5": "meeting-5",
    "m1.p1": "promise-1",
    "m5.p1": "promise-5",
    "Priya Raman": "person-p",
}


def seen(**changes: Any) -> Observed:
    base: dict[str, Any] = {
        "kind": "topic",
        "state": "answered",
        "rows": (),
        "cited": (),
        "text": "",
        "searched": 8,
        "person_ids": (),
        "standalone": "",
        "calls": ("plan", "embed", "answer"),
        "read_content": True,
        "seconds": 5.0,
        "steps": {"plan": 2.0, "embed": 0.1, "answer": 2.9},
        "first_token_s": None,
    }
    return Observed(**{**base, **changes})


def question(group: str, expect: dict[str, Any]) -> dict[str, Any]:
    return {"id": "q01", "group": group, "question": "?", "after": None, "expect": expect}


def test_keywords_match_whole_words() -> None:
    assert keyword_hit("Sam had nine pull requests waiting.", "nine|9")
    assert not keyword_hit("Due 2026-11-19.", "nine|9")  # RULING 9: a number never in a date
    assert keyword_hit("It handles 1,200 requests a second.", "1,200|1200")
    assert not keyword_hit("The budget is 400 a seat.", "40")
    assert keyword_hit("Alerting paged nobody.", "alert")  # an ending a word takes
    assert keyword_hit("Code reviews wait a day.", "review")
    assert not keyword_hit("The reviewer left.", "review")  # not any longer word
    assert keyword_hit("It ships behind a feature flag.", "feature flag")
    assert not keyword_hit("Nothing about that.", "outage")


def test_a_list_must_show_exactly_its_rows() -> None:
    q = question("list", {"kind": "list", "rows": ["m1.p1", "m5.p1"]})
    right = seen(kind="list", rows=("promise-5", "promise-1"), calls=("plan",))
    assert score_question(q, right, KEYS, 8) == QuestionScore(
        "q01", "list", True, True, None, None, None, None, None, None
    )
    for wrong in (
        seen(kind="list", rows=("promise-1",)),  # one missing
        seen(kind="list", rows=("promise-1", "promise-5", "promise-5")),  # one twice
        seen(kind="list", rows=("promise-1", "promise-5", "meeting-1")),  # one more
        seen(kind="topic", rows=("promise-1", "promise-5")),  # not a list answer
    ):
        assert score_question(q, wrong, KEYS, 8).rows_ok is False


def test_a_topic_cites_its_meetings_says_its_keywords_and_reaches_its_answer_call() -> None:
    q = question("across", {"kind": "topic", "meetings": ["m1", "m4"], "keywords": ["40"]})
    right = seen(cited=("meeting-4", "meeting-1", "meeting-5"), text="A 40 a seat budget.")
    score = score_question(q, right, KEYS, 8)
    assert (score.kind_ok, score.meetings_ok, score.keywords_ok, score.answer_call_ok) == (
        True,
        True,
        True,
        True,
    )
    assert score.misses() == []
    one_cited = score_question(q, seen(cited=("meeting-1",), text="40"), KEYS, 8)
    assert one_cited.meetings_ok is False and one_cited.misses() == ["meetings"]
    unsaid = score_question(q, seen(cited=("meeting-1", "meeting-4"), text="400"), KEYS, 8)
    assert unsaid.keywords_ok is False
    unread = seen(state="not_found", calls=("plan", "embed"), cited=())
    assert score_question(q, unread, KEYS, 8).answer_call_ok is False
    detail = score_question(q, seen(kind="detail", cited=("meeting-1", "meeting-4")), KEYS, 8)
    assert detail.kind_ok is False


def test_an_absent_topic_says_what_was_searched_without_an_answer_call() -> None:
    q = question("absent", {"kind": "topic", "not_found": True})
    unread = seen(state="not_found", calls=("plan", "embed"))
    assert score_question(q, unread, KEYS, 8).not_found_ok is True
    assert score_question(q, unread, KEYS, 8).answer_call_ok is None
    for wrong in (
        seen(state="not_found", calls=("plan", "embed", "answer")),  # read, then found nothing
        seen(state="answered", calls=("plan", "embed", "answer")),
        seen(state="not_found", calls=("plan",), searched=3),  # not every meeting
        seen(state="not_found", calls=("plan",), searched=None),
    ):
        assert score_question(q, wrong, KEYS, 8).not_found_ok is False


def test_general_never_searches() -> None:
    q = question("general", {"kind": "general"})
    clean = seen(kind="answer", calls=("general",), read_content=False, first_token_s=0.4)
    score = score_question(q, clean, KEYS, 8)
    assert (score.kind_ok, score.no_search_ok) == (True, True)
    for wrong in (
        seen(kind="answer", calls=("plan", "general"), read_content=False),
        seen(kind="answer", calls=("embed", "general"), read_content=False),
        seen(kind="answer", calls=("general",), read_content=True),  # a meeting read
    ):
        assert score_question(q, wrong, KEYS, 8).no_search_ok is False
    assert score_question(q, seen(kind="general"), KEYS, 8).kind_ok is False  # My meetings' offer


def test_a_catch_up_is_on_its_person() -> None:
    q = question("catchup", {"kind": "catchup", "person": "Priya Raman"})
    assert score_question(q, seen(kind="catchup", person_ids=("person-p",)), KEYS, 8).person_ok
    other = score_question(q, seen(kind="catchup", person_ids=("person-l",)), KEYS, 8)
    assert other.person_ok is False and other.kind_ok is True
    asked = score_question(
        question("catchup", {"kind": "ask_back"}), seen(kind="ask_back"), KEYS, 8
    )
    assert asked.kind_ok is True and asked.person_ok is None


def test_question_summary_counts_and_targets() -> None:
    questions = [
        question("list", {"kind": "list", "rows": ["m1.p1"]}),
        question("topic", {"kind": "topic", "meetings": ["m1"], "keywords": ["outage"]}),
        question("absent", {"kind": "topic", "not_found": True}),
        question("general", {"kind": "general"}),
        question("topic", {"kind": "topic", "meetings": ["m4"]}),
    ]
    observed = [
        seen(kind="list", rows=("promise-1",), calls=("plan",), seconds=2.5, steps={"plan": 2.5}),
        seen(cited=("meeting-1",), text="The outage.", seconds=9.0),
        seen(state="not_found", calls=("plan", "embed", "answer"), seconds=6.0),
        seen(
            kind="answer",
            calls=("general",),
            read_content=False,
            steps={"general": 3.0},
            first_token_s=0.5,
        ),
        seen(state="not_found", calls=("plan", "embed"), seconds=1.0, steps={"plan": 1.0}),
    ]
    scores = [score_question(q, o, KEYS, 8) for q, o in zip(questions, observed, strict=True)]
    got = question_summary(questions, scores, observed)
    assert got.fields["kind"] == (5, 5)
    assert got.fields["rows"] == (1, 1)
    assert got.fields["not_found"] == (0, 1)
    assert got.fields["no_search"] == (1, 1)
    assert got.fields["answer_call"] == (1, 2)
    assert got.by_group == {"list": (1, 1), "topic": (2, 2), "absent": (1, 1), "general": (1, 1)}
    # a topic that made no answer call is not timed as one
    assert (got.lists_s, got.first_token_s, got.topics_s) == ((2.5,), (0.5,), (9.0,))
    assert got.plan_s == (2.5, 2.0, 2.0, 1.0) and got.answer_s == (2.9, 2.9)
    assert "rows 1/1" in got.lines()[0]
    met = {name: (value, ok) for name, value, ok in question_targets(got)}
    assert met["every list exact"] == ("1/1", True)
    assert met["every absent topic says what was searched, no answer call"] == ("0/1", False)
    assert met["median typed list answer <= 3 s"][1] is True
    assert met["median first General token <= 1.5 s"][1] is True
    assert met["median topic answer <= 10 s"][1] is True
    slow = dataclasses.replace(got, lists_s=(2.0, 3.5, 4.0), first_token_s=(), topics_s=(10.5,))
    missed = {name: (value, ok) for name, value, ok in question_targets(slow)}
    assert missed["median typed list answer <= 3 s"] == ("3.50 s (worst 4.00 s)", False)
    assert missed["median first General token <= 1.5 s"] == ("-", False)
    assert missed["median topic answer <= 10 s"][1] is False


@pytest.mark.parametrize(
    ("flags", "held"),
    [([], ()), (["--documents"], (CONTRACT, SPEC, DECK, HANDBOOK))],
)
def test_plan_cases_can_run_with_the_made_up_documents_listed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, flags: list[str], held: tuple[str, ...]
) -> None:
    seen: list[tuple[str, ...]] = []

    def planned(*_: Any, lists: Any, **__: Any) -> CheckedPlan:
        seen.append(lists.documents)
        return plan()

    monkeypatch.setattr(bakeoff, "make_plan", planned)
    monkeypatch.setattr(bakeoff, "RUNS", tmp_path)
    assert main(["fake:1b", "--plans", *flags]) == 0
    assert len(seen) > 50  # the warm call and every case
    assert set(seen) == {held}


@pytest.mark.parametrize("argv", [["fake:1b", "--questions"], ["--check"]])
def test_documents_without_the_plan_cases_is_refused(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    def never(*_: Any, **__: Any) -> Any:
        raise AssertionError("ran")

    for name in ("run_plans", "run_questions", "fresh_database"):
        monkeypatch.setattr(bakeoff, name, never)
    with pytest.raises(SystemExit) as refused:
        main([*argv, "--documents"])
    assert refused.value.code == 2
    assert "--documents goes with the plan cases" in capsys.readouterr().err
