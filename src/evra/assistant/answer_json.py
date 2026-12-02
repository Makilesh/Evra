"""The stored shapes of a My meetings answer (spec §5.5; RULINGs 10, 12, 16, 17): the lists,
points and ask-back JSON a message keeps, with the plan that made it, so a choice or a chip runs
it again with no plan call; the choices and chips code builds; the coverage line; and the rows a
later plan sees as R1…. Pure functions of their inputs: nothing here reads the database or
logs."""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any, Literal

from evra.assistant.compose import positioned_turns
from evra.assistant.dates import DateRange
from evra.assistant.grounded import Point
from evra.assistant.lookups import ListAnswer
from evra.assistant.plan import CheckedPlan, Row, plan_to_json
from evra.store.chats import Message
from evra.store.people import Person

Ask = Literal["who", "when", "which_meeting"]
Offer = Literal["general", "meetings"]
WHEN = ("this_week", "last_week", "this_month")  # the dates an ask-back `when` offers
_REFS = {
    "promises": "promise",
    "decisions": "decision",
    "open_questions": "question",
    "meetings": "meeting",
}


def list_entry(answer: ListAnswer) -> dict[str, Any]:
    """One entry of a stored answer's "lists" (RULING 10): its rows by id with their history
    lines, its counts, and its dates as ISO "from" and "to" (null for all dates)."""
    dates = answer.dates
    return {
        "what": answer.what,
        "ids": list(answer.ids),
        "count": answer.count,
        "meetings": answer.meetings,
        "side": answer.side,
        "overdue": answer.overdue,
        "from": None if dates is None else dates.start.isoformat(),
        "to": None if dates is None else dates.end.isoformat(),
        "lines": list(answer.lines),
    }


def lists_answer(
    lists: Sequence[ListAnswer], plan: CheckedPlan, chips: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    return {
        "lists": [list_entry(a) for a in lists],
        "plan": plan_to_json(plan),
        "chips": [dict(c) for c in chips],
    }


def points_answer(
    points: Sequence[Point],
    plan: CheckedPlan,
    chips: Sequence[Mapping[str, Any]],
    *,
    offer: Offer | None = None,
) -> dict[str, Any]:
    """The checked points with what each cites; "offer" only when there is one (RULING 16)."""
    answer: dict[str, Any] = {
        "points": [
            {
                "text": p.text,
                "meeting_ids": list(p.meeting_ids),
                "utterance_ids": list(p.utterance_ids),
            }
            for p in points
        ],
        "plan": plan_to_json(plan),
        "chips": [dict(c) for c in chips],
    }
    if offer is not None:
        answer["offer"] = offer
    return answer


def ask_answer(ask: Ask, choices: Sequence[Mapping[str, Any]], plan: CheckedPlan) -> dict[str, Any]:
    return {"ask": ask, "choices": [dict(c) for c in choices], "plan": plan_to_json(plan)}


def person_choices(people: Sequence[Person]) -> list[dict[str, Any]]:
    return [{"kind": "person", "person_id": p.id, "name": p.name} for p in people]


def date_choices() -> list[dict[str, Any]]:
    return [{"kind": "dates", "when": when} for when in WHEN]


def meeting_choices(meetings: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """`meetings` as the meeting list reads them (`lookups.meetings_in`)."""
    return [
        {
            "kind": "meeting",
            "meeting_id": str(m["id"]),
            "title": str(m["title"]),
            "started_at": int(m["started_at"]),
        }
        for m in meetings
    ]


def chips(
    lists: Sequence[ListAnswer] = (),
    *,
    any_overdue: bool = False,
    named: Sequence[Person] = (),
) -> list[dict[str, Any]]:
    """The follow-ups an answer offers (spec §5.5, S10), built from its rows, never by a model:
    "Only overdue" under a promise list that isn't overdue-only when one of its rows is
    (`any_overdue`); "Theirs only" and "Mine only" under one of both sides that has rows; "Catch
    me up on {name}" when the answer names exactly one label (`named`)."""
    promises = [a for a in lists if a.what == "promises"]
    found: list[dict[str, Any]] = []
    if any_overdue and any(not a.overdue for a in promises):
        found.append({"chip": "only_overdue"})
    if any(a.side == "both" and a.count for a in promises):
        found += [{"chip": "theirs_only"}, {"chip": "mine_only"}]
    if len(named) == 1:
        found.append({"chip": "catch_up", "person_id": named[0].id, "name": named[0].name})
    return found


def named_people(
    meeting_ids: Collection[str], people_by_meeting: Mapping[str, Person]
) -> list[Person]:
    """The labels of the meetings an answer comes from, each once, in the meetings' order; a
    meeting with no "with" name names no one."""
    named: dict[str, Person] = {}
    for meeting_id in meeting_ids:
        person = people_by_meeting.get(meeting_id)
        if person is not None:
            named.setdefault(person.id, person)
    return list(named.values())


def coverage(*, searched: int, read: int, dates: DateRange | None, source: str) -> dict[str, Any]:
    """The line above a grounded answer (spec §5.5): how many meetings were searched, over which
    dates (null for all dates), and how many notes, or meetings' lines, were read."""
    return {
        "searched": searched,
        "read": read,
        "from": None if dates is None else dates.start.isoformat(),
        "to": None if dates is None else dates.end.isoformat(),
        "source": source,
    }


def last_rows(history: Sequence[Message]) -> tuple[Row, ...]:
    """The rows of the conversation's last kept My meetings answer (folded or not), with their
    history lines, numbered R1… across its lists as the next plan sees them; none when that
    answer is not a list."""
    turns = positioned_turns(history, mode="meetings", after=-1)
    position = turns[-1][1] if turns else None
    last = next((m for m in history if m.position == position), None)
    found: list[Row] = []
    for entry in ((last.answer if last else None) or {}).get("lists") or []:
        ref = _REFS.get(str(entry.get("what")))
        if ref is None:
            continue
        lines = entry.get("lines") or []
        for row_id, line in zip(entry.get("ids") or [], lines, strict=False):
            found.append(Row(len(found) + 1, f"{ref}:{row_id}", str(line)))
    return tuple(found)
