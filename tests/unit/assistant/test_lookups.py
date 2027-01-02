import json
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from evra.assistant.dates import DateRange, week_of
from evra.assistant.lookups import (
    Scope,
    list_answer,
    list_meetings,
    list_promises,
    list_records,
    meetings_in,
    scope_of,
)
from evra.assistant.plan import CheckedPlan
from evra.notes.extract import CheckedItem
from evra.notes.validate import CheckedBullet, CheckedNote
from evra.store.db import connect
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.store.notes import NoteStore
from evra.store.tasks import TaskStore, Timing
from tools.assistant_fixture import FIXTURE, NOW, load_fixture

TODAY = NOW.date()
QUESTIONS = FIXTURE.parent / "questions.json"


@pytest.fixture
def loaded(tmp_path: Path) -> tuple[sqlite3.Connection, dict[str, str]]:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    ids = load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))
    return conn, ids


def expected(question: str) -> list[str]:
    for q in json.loads(QUESTIONS.read_text(encoding="utf-8")):
        if q["question"] == question:
            return list(q["expect"]["rows"])
    raise AssertionError(question)


def plan(**kw: Any) -> CheckedPlan:
    base: dict[str, Any] = dict(
        kind="list",
        standalone="",
        dates=None,
        date_words="",
        person_ids=(),
        meeting_ids=(),
        lookups=(),
        side="both",
        overdue=False,
        ask="none",
        decline="none",
        action="none",
        row_refs=(),
        dropped_numbers=0,
        prompt_version="",
        seconds=0.0,
        tokens_in=0,
        cached_tokens=0,
    )
    return CheckedPlan(**{**base, **kw})


def test_overdue_uses_due_on_against_today(
    loaded: tuple[sqlite3.Connection, dict[str, str]],
) -> None:
    conn, ids = loaded
    found = list_promises(conn, Scope(), side="both", overdue=True, today=TODAY)
    assert set(found.ids) == {ids[k] for k in expected("What's overdue?")}
    assert found.count == 11 and found.overdue is True
    assert found.meetings == 7
    assert len(found.lines) == found.count


def test_unread_due_is_never_overdue(loaded: tuple[sqlite3.Connection, dict[str, str]]) -> None:
    conn, ids = loaded
    unread = ids["m5.p3"]  # "before the launch": no date
    overdue = list_promises(conn, Scope(), side="both", overdue=True, today=TODAY)
    everything = list_promises(conn, Scope(), side="both", overdue=False, today=TODAY)
    assert unread not in overdue.ids and unread in everything.ids
    line = everything.lines[everything.ids.index(unread)]
    assert line.endswith("(due before the launch)")


def test_side_splits_you_from_them(loaded: tuple[sqlite3.Connection, dict[str, str]]) -> None:
    conn, _ = loaded
    mine = list_promises(conn, Scope(), side="you", overdue=False, today=TODAY)
    theirs = list_promises(conn, Scope(), side="them", overdue=False, today=TODAY)
    both = list_promises(conn, Scope(), side="both", overdue=False, today=TODAY)
    owners = {p.id: p.owner for p in ItemStore(conn).open_promises()}
    assert mine.side == "you" and all(owners[i] == "You" for i in mine.ids)
    assert theirs.side == "them" and all(owners[i] == "Them" for i in theirs.ids)
    assert set(mine.ids) | set(theirs.ids) == set(both.ids)
    assert not set(mine.ids) & set(theirs.ids)
    assert mine.count and theirs.count
    assert all(line.startswith("You: ") for line in mine.lines)
    assert any(line.startswith("Priya Raman: ") for line in theirs.lines)  # their name
    assert [line for line in theirs.lines if line.startswith("Them: ")]  # m5 has no name
    assert not any(line.startswith("You: ") for line in theirs.lines)


def test_dates_scope_by_meeting_day(loaded: tuple[sqlite3.Connection, dict[str, str]]) -> None:
    conn, ids = loaded
    day = DateRange(date(2026, 11, 13), date(2026, 11, 13))
    assert [m["id"] for m in meetings_in(conn, Scope(dates=day))] == [ids["m4"]]
    week = [m["id"] for m in meetings_in(conn, Scope(dates=week_of(date(2026, 11, 16))))]
    assert week == [ids["m6"], ids["m5"]]  # newest first
    found = list_records(conn, Scope(dates=day), "decisions")
    assert set(found.ids) == {ids[k] for k in expected("What was decided on Nov 13?")}
    assert found.meetings == 1 and found.dates == day


def test_meeting_without_a_label_counts_in_date_scope(
    loaded: tuple[sqlite3.Connection, dict[str, str]],
) -> None:
    conn, ids = loaded  # m5 has no "with" name
    in_week = meetings_in(conn, Scope(dates=week_of(date(2026, 11, 16))))
    unlabelled = next(m for m in in_week if m["id"] == ids["m5"])
    assert unlabelled["with_name"] is None and unlabelled["person_id"] is None
    assert ids["m5"] not in {
        m["id"] for m in meetings_in(conn, Scope(person_ids=(ids["Priya Raman"],)))
    }
    named = list_meetings(conn, Scope(person_ids=(ids["Priya Raman"],)))
    assert named.ids == (ids["m8"], ids["m4"], ids["m1"])
    assert named.lines[0] == f"{MeetingStore(conn).get_meeting(ids['m8'])['title']} (2026-11-25)"


def test_only_current_notes(loaded: tuple[sqlite3.Connection, dict[str, str]]) -> None:
    conn, ids = loaded
    before = list_promises(
        conn, Scope(meeting_ids=(ids["m1"],)), side="both", overdue=False, today=TODAY
    )
    assert before.count
    note = CheckedNote(
        summary=(CheckedBullet("Rewritten.", ("u1",)),),
        sections=(),
        kept=1,
        dropped=0,
        drop_reasons={},
    )
    version = MeetingStore(conn).current_transcript_version(ids["m1"])
    assert version is not None
    NoteStore(conn).save_generation(
        meeting_id=ids["m1"],
        transcript_version_id=version,
        note=note,
        provider="fake",
        model="fake",
        prompt_version="x",
        template="one_on_one",
        tokens_in=0,
        tokens_out=0,
        items=[CheckedItem("decision", "Only this.", (), None, None, None)],
    )
    scope = Scope(meeting_ids=(ids["m1"],))
    assert list_promises(conn, scope, side="both", overdue=False, today=TODAY).count == 0
    assert list_records(conn, scope, "decisions").lines == ("Only this.",)
    assert list_records(conn, scope, "open_questions").count == 0


def test_list_answer_scopes_by_dates_and_people_before_meetings(
    loaded: tuple[sqlite3.Connection, dict[str, str]],
) -> None:
    conn, ids = loaded
    day = DateRange(date(2026, 11, 13), date(2026, 11, 13))
    both = list_answer(
        conn, plan(lookups=("decisions", "meetings"), dates=day, meeting_ids=(ids["m1"],)), TODAY
    )
    assert [a.what for a in both] == ["decisions", "meetings"]
    assert both[1].ids == (ids["m4"],)  # the plan's meeting id is ignored
    only_meeting = list_answer(conn, plan(lookups=("meetings",), meeting_ids=(ids["m1"],)), TODAY)
    assert only_meeting[0].ids == (ids["m1"],)
    default = list_answer(conn, plan(dates=None, date_words="sometime"), TODAY)
    assert [a.what for a in default] == ["promises"]


def test_current_records(loaded: tuple[sqlite3.Connection, dict[str, str]]) -> None:
    conn, ids = loaded
    found = list_records(conn, Scope(), "open_questions")
    assert set(found.ids) == {ids[k] for k in ("m1.q1", "m1.x2", "m3.q1", "m5.q1", "m8.q1")}
    assert found.what == "open_questions" and found.side == "both" and not found.overdue
    assert found.meetings == 4 and len(found.lines) == 5


def test_scope_of_takes_dates_and_people_before_meetings() -> None:
    day = DateRange(date(2026, 11, 13), date(2026, 11, 13))
    both = plan(dates=day, person_ids=("p",), meeting_ids=("m",))
    assert scope_of(both) == Scope(dates=day, person_ids=("p",))
    assert scope_of(plan(dates=day, meeting_ids=("m",))) == Scope(dates=day)
    assert scope_of(plan(person_ids=("p",), meeting_ids=("m",))) == Scope(person_ids=("p",))
    assert scope_of(plan(meeting_ids=("m",))) == Scope(meeting_ids=("m",))
    assert scope_of(plan()) == Scope()


def test_lists_name_the_meetings_their_rows_come_from(
    loaded: tuple[sqlite3.Connection, dict[str, str]],
) -> None:
    conn, ids = loaded
    priya = Scope(person_ids=(ids["Priya Raman"],))
    owed = list_promises(conn, priya, side="them", overdue=False, today=TODAY)
    assert owed.meeting_ids == (ids["m8"], ids["m4"])  # newest first, each once
    assert owed.meetings == len(owed.meeting_ids)
    questions = list_records(conn, Scope(), "open_questions")
    assert questions.meeting_ids == tuple(ids[k] for k in ("m8", "m5", "m3", "m1"))
    week = list_meetings(conn, Scope(dates=week_of(date(2026, 11, 16))))
    assert week.meeting_ids == week.ids == (ids["m6"], ids["m5"])


def test_a_side_or_overdue_lists_promises_only(
    loaded: tuple[sqlite3.Connection, dict[str, str]],
) -> None:
    """Only a promise is owed or due (Task 14): the plan names decisions and open questions too for
    "What's overdue?" and "What does Priya still owe me?", and their rows would follow."""
    conn, ids = loaded
    every = ("promises", "decisions", "open_questions")
    overdue = list_answer(conn, plan(lookups=every, overdue=True), TODAY)
    assert [a.what for a in overdue] == ["promises"]
    assert set(overdue[0].ids) == {ids[k] for k in expected("What's overdue?")}
    priya = plan(lookups=every, side="them", person_ids=(ids["Priya Raman"],))
    owed = list_answer(conn, priya, TODAY)
    assert [a.what for a in owed] == ["promises"]
    assert set(owed[0].ids) == {ids[k] for k in expected("What does Priya still owe me?")}
    # with neither, every list asked for; a side with no promises asked for keeps what was asked
    both = list_answer(conn, plan(lookups=every), TODAY)
    assert [a.what for a in both] == list(every)
    mine = list_answer(conn, plan(lookups=("decisions",), side="you"), TODAY)
    assert [a.what for a in mine] == ["decisions"]


def test_a_chats_tasks_are_listed_by_who_and_by_when_due(
    loaded: tuple[sqlite3.Connection, dict[str, str]],
) -> None:
    conn, ids = loaded
    priya = ids["Priya Raman"]
    store = TaskStore(conn)
    quote = store.add(
        text="Send the quote", timing=Timing("Monday", "2000-01-03"), for_whom="Priya Raman",
        person_id=priya,
    )  # fmt: skip
    arjun = store.add(text="Send the numbers", timing=Timing(), who="Arjun")
    [late] = list_answer(conn, plan(lookups=("promises",), overdue=True), TODAY)
    assert quote.id in late.ids and arjun.id not in late.ids
    [owed] = list_answer(conn, plan(lookups=("promises",), side="you", person_ids=(priya,)), TODAY)
    assert quote.id in owed.ids
    [theirs] = list_answer(conn, plan(lookups=("promises",), side="them"), TODAY)
    assert arjun.id in theirs.ids and any("Arjun" in line for line in theirs.lines)
