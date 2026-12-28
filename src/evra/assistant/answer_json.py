"""The stored shapes of a My meetings answer (spec §5.5; RULINGs 10, 12, 16-18): the lists,
points and ask-back JSON a message keeps, with the plan that made it; the choices and chips code
builds, and the plan each runs once the owner picks it, with no plan call; the coverage line;
and the rows a later plan sees as R1…. Pure functions of their inputs: nothing here reads the
database or logs."""

from __future__ import annotations

import dataclasses
from collections.abc import Collection, Mapping, Sequence
from datetime import datetime
from typing import Any, Literal

from evra.assistant.commands import code_plan
from evra.assistant.compose import positioned_turns
from evra.assistant.dates import DateRange, resolve_range
from evra.assistant.grounded import Point
from evra.assistant.lookups import ListAnswer
from evra.assistant.plan import CheckedPlan, Row, plan_to_json
from evra.llm.schemas import PlanKind
from evra.store.chats import Message
from evra.store.people import Person

Ask = Literal["who", "when", "which_meeting"]
Offer = Literal["general", "meetings"]
# an ask-back `when` offers these codes; each runs with its words, read as dates by code
WHEN_WORDS = {"this_week": "this week", "last_week": "last week", "this_month": "this month"}
_LIST_LOOKUPS = frozenset({"promises", "decisions", "open_questions", "meetings"})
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
    """The checked points with what each cites, "passages" only on a point that cites any;
    "offer" only when there is one (RULING 16)."""
    answer: dict[str, Any] = {
        "points": [_point(p) for p in points],
        "plan": plan_to_json(plan),
        "chips": [dict(c) for c in chips],
    }
    if offer is not None:
        answer["offer"] = offer
    return answer


def _point(point: Point) -> dict[str, Any]:
    stored: dict[str, Any] = {
        "text": point.text,
        "meeting_ids": list(point.meeting_ids),
        "utterance_ids": list(point.utterance_ids),
    }
    if point.passages:
        stored["passages"] = [
            {
                "document_id": p.document_id,
                "chunk_id": p.chunk_id,
                "name": p.name,
                "ext": p.ext,
                "page": p.page,
                "heading": p.heading,
                "part": p.part,
            }
            for p in point.passages
        ]
    return stored


def ask_answer(ask: Ask, choices: Sequence[Mapping[str, Any]], plan: CheckedPlan) -> dict[str, Any]:
    return {"ask": ask, "choices": [dict(c) for c in choices], "plan": plan_to_json(plan)}


def person_choices(people: Sequence[Person]) -> list[dict[str, Any]]:
    return [{"kind": "person", "person_id": p.id, "name": p.name} for p in people]


def date_choices() -> list[dict[str, Any]]:
    return [{"kind": "dates", "when": when} for when in WHEN_WORDS]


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


def after_ask(plan: CheckedPlan) -> PlanKind:
    """The kind a model's ask_back runs once the owner has chosen (RULING 18): a list when it
    looks up a list's rows, a detail when it reads lines, a topic when it reads notes; with no
    lookup, a catch-up when it asked who, else a topic."""
    lookups = set(plan.lookups)
    if lookups & _LIST_LOOKUPS:
        return "list"
    if "lines" in lookups:
        return "detail"
    if "notes" in lookups:
        return "topic"
    return "catchup" if plan.ask == "who" else "topic"


def apply_choice(plan: CheckedPlan, choice: Mapping[str, Any], now: datetime) -> CheckedPlan:
    """The stored plan with the owner's choice filled in (RULING 18). A person becomes its one
    person; a dates code its date words, read as days by code; a meeting its whole scope, since
    a plan's dates and people would leave its meeting ids unread (`scope_of`)."""
    kind = choice["kind"]
    if kind == "person":
        return dataclasses.replace(plan, person_ids=(str(choice["person_id"]),))
    if kind == "dates":
        words = WHEN_WORDS[str(choice["when"])]
        return dataclasses.replace(plan, date_words=words, dates=resolve_range(words, now))
    if kind == "meeting":
        meeting = (str(choice["meeting_id"]),)
        return dataclasses.replace(
            plan, meeting_ids=meeting, dates=None, date_words="", person_ids=()
        )
    raise ValueError(f"no such choice: {kind!r}")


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


def apply_chip(plan: CheckedPlan, chip: Mapping[str, Any]) -> CheckedPlan:
    """The plan a chip runs (RULING 18): the answer's promises, in the same dates, people and
    meetings, overdue only or one side only, with no action carried over; or a catch-up on the
    one person the answer named."""
    name = chip["chip"]
    if name == "catch_up":
        return code_plan("catchup", person_ids=(str(chip["person_id"]),))
    listed = dataclasses.replace(
        plan, kind="list", lookups=("promises",), action="none", row_refs=()
    )
    if name == "only_overdue":
        return dataclasses.replace(listed, overdue=True)
    if name == "theirs_only":
        return dataclasses.replace(listed, side="them")
    if name == "mine_only":
        return dataclasses.replace(listed, side="you")
    raise ValueError(f"no such chip: {name!r}")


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


def coverage(
    *, searched: int, read: int, dates: DateRange | None, source: str, documents: int = 0
) -> dict[str, Any]:
    """The line above a grounded answer (spec §5.5): how many meetings were searched, over which
    dates (null for all dates), and how many notes, or meetings' lines, were read; "documents",
    how many documents were searched, only when any were."""
    line: dict[str, Any] = {
        "searched": searched,
        "read": read,
        "from": None if dates is None else dates.start.isoformat(),
        "to": None if dates is None else dates.end.isoformat(),
        "source": source,
    }
    if documents > 0:
        line["documents"] = documents
    return line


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
