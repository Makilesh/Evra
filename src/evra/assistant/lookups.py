"""The typed lookups behind My meetings list answers (spec §5.5): a question like "What's overdue?"
is answered from the rows themselves, with no model call. Each list function returns the ids in
the order shown, the counts the reply sentence needs, `lines`, the rows' text for the
conversation history (no "- " prefix), and the meetings the rows come from. Row text is content:
nothing here is logged."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

from evra.assistant.dates import DateRange
from evra.assistant.plan import CheckedPlan
from evra.services.views import meeting_summary
from evra.store.items import ItemStore, Promise, Record
from evra.store.meetings import MeetingStore
from evra.store.speakers import SpeakerStore
from evra.store.tasks import TaskStore, as_promise

What = Literal["promises", "decisions", "open_questions", "meetings"]
_LOOKUPS: tuple[What, ...] = ("promises", "decisions", "open_questions", "meetings")


@dataclass(frozen=True)
class Scope:
    dates: DateRange | None = None
    person_ids: tuple[str, ...] = ()
    meeting_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class ListAnswer:
    what: What
    ids: tuple[str, ...]  # in the order shown
    count: int
    meetings: int  # distinct meetings the rows come from
    side: Literal["you", "them", "both"]
    overdue: bool
    dates: DateRange | None
    lines: tuple[str, ...] = ()  # the rows' text, in the order of `ids`
    meeting_ids: tuple[str, ...] = ()  # the meetings the rows come from, each once, in row order


def _day(started_at_ms: int) -> date:
    return datetime.fromtimestamp(started_at_ms / 1000).date()


def scope_of(plan: CheckedPlan) -> Scope:
    """The meetings a plan is about: its dates and people; its meeting ids only when it has
    neither (the plan names meetings the question doesn't about as often as not)."""
    if plan.dates is not None or plan.person_ids:
        return Scope(dates=plan.dates, person_ids=plan.person_ids)
    return Scope(meeting_ids=plan.meeting_ids)


def meetings_in(conn: sqlite3.Connection, scope: Scope) -> list[dict[str, Any]]:
    """The meetings in scope, newest first, as the meeting list reads them plus `person_id`. A
    meeting is in a date scope by its own day; one with no "with" name is in date and meeting
    scopes, and out of a person scope."""
    people = SpeakerStore(conn).people_by_meeting()
    found: list[dict[str, Any]] = []
    for row in MeetingStore(conn).list_meetings():
        person = people.get(row["id"])
        if scope.person_ids and (person is None or person.id not in scope.person_ids):
            continue
        if scope.meeting_ids and row["id"] not in scope.meeting_ids:
            continue
        if scope.dates is not None and not (
            scope.dates.start <= _day(int(row["started_at"])) <= scope.dates.end
        ):
            continue
        view = meeting_summary({**row, "with_name": None if person is None else person.name})
        found.append({**view, "person_id": None if person is None else person.id})
    return found


def _promise_line(p: Promise) -> str:
    them = p.person.name if p.person is not None else p.who or "Them"
    who = "You" if p.owner == "You" else them
    due = p.due_on or p.due
    return f"{who}: {p.text}" + (f" (due {due})" if due else "")


def list_promises(
    conn: sqlite3.Connection, scope: Scope, *, side: str, overdue: bool, today: date
) -> ListAnswer:
    """Open promises in scope, a chat's tasks too: by the day they were said and the person who
    does them or whom they are for, and out of a scope of meetings. Overdue means `due_on` is
    before today; a due date code couldn't read is never overdue, and is listed in its own words."""
    in_scope = {m["id"] for m in meetings_in(conn, scope)}
    owners = {"you": ("You",), "them": ("Them",)}.get(side, ("You", "Them"))
    days = scope.dates
    said = [
        p
        for p in map(as_promise, TaskStore(conn).open())
        if not scope.meeting_ids
        and (days is None or days.start <= _day(p.started_at) <= days.end)
        and (not scope.person_ids or (p.person is not None and p.person.id in scope.person_ids))
    ]
    noted = [p for p in ItemStore(conn).open_promises() if p.meeting_id in in_scope]
    kept = [
        p
        for p in sorted([*noted, *said], key=lambda p: p.started_at, reverse=True)
        if p.owner in owners
        and (not overdue or (p.due_on is not None and p.due_on < today.isoformat()))
    ]
    meeting_ids = tuple(dict.fromkeys(p.meeting_id for p in kept if p.meeting_id is not None))
    return ListAnswer(
        what="promises",
        ids=tuple(p.id for p in kept),
        count=len(kept),
        meetings=len(meeting_ids),
        side="you" if side == "you" else "them" if side == "them" else "both",
        overdue=overdue,
        dates=scope.dates,
        lines=tuple(_promise_line(p) for p in kept),
        meeting_ids=meeting_ids,
    )


def list_records(
    conn: sqlite3.Connection, scope: Scope, what: Literal["decisions", "open_questions"]
) -> ListAnswer:
    in_scope = {m["id"] for m in meetings_in(conn, scope)}
    records = ItemStore(conn).current_records(
        "decision" if what == "decisions" else "open_question"
    )
    kept: list[Record] = [r for r in records if r.meeting_id in in_scope]
    meeting_ids = tuple(dict.fromkeys(r.meeting_id for r in kept))
    return ListAnswer(
        what=what,
        ids=tuple(r.id for r in kept),
        count=len(kept),
        meetings=len(meeting_ids),
        side="both",
        overdue=False,
        dates=scope.dates,
        lines=tuple(r.text for r in kept),
        meeting_ids=meeting_ids,
    )


def list_meetings(conn: sqlite3.Connection, scope: Scope) -> ListAnswer:
    found = meetings_in(conn, scope)
    return ListAnswer(
        what="meetings",
        ids=tuple(m["id"] for m in found),
        count=len(found),
        meetings=len(found),
        side="both",
        overdue=False,
        dates=scope.dates,
        lines=tuple(f"{m['title']} ({_day(int(m['started_at'])).isoformat()})" for m in found),
        meeting_ids=tuple(m["id"] for m in found),
    )


def list_answer(conn: sqlite3.Connection, plan: CheckedPlan, today: date) -> list[ListAnswer]:
    """One list per lookup the plan names, promises when it names none of these, in the plan's
    scope (`scope_of`). Only a promise is owed or due, so a plan with a side or overdue that names
    promises lists promises alone (Task 14: the plan adds decisions and open questions to "What's
    overdue?" and "What does Priya still owe me?")."""
    scope = scope_of(plan)
    wanted = [w for w in _LOOKUPS if w in plan.lookups] or ["promises"]
    if "promises" in wanted and (plan.overdue or plan.side in ("you", "them")):
        wanted = ["promises"]
    answers: list[ListAnswer] = []
    for what in wanted:
        if what == "promises":
            answers.append(
                list_promises(conn, scope, side=plan.side, overdue=plan.overdue, today=today)
            )
        elif what == "meetings":
            answers.append(list_meetings(conn, scope))
        elif what == "decisions":
            answers.append(list_records(conn, scope, "decisions"))
        else:
            answers.append(list_records(conn, scope, "open_questions"))
    return answers
