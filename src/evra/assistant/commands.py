"""Slash commands and the starter questions' presets (spec §5.5). None of them makes a model call:
each becomes a ready `CheckedPlan` (no prompt version, no seconds or tokens) that `list_answer`
reads, or a plain General question. Names and titles are content and are never logged."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from evra.assistant.dates import DateRange, week_of
from evra.assistant.lookups import Scope, list_promises, list_records, meetings_in
from evra.assistant.plan import CheckedPlan
from evra.llm.schemas import PlanKind, PlanLookup
from evra.store.people import Person, PersonStore

Preset = Literal["promised_this_week", "overdue", "decided_last_week", "catch_up", "open_from_last"]
COMMANDS = ("/promises", "/week", "/catchup", "/general")  # step 1's picker


@dataclass(frozen=True)
class Command:
    plan: CheckedPlan | None
    general: str | None
    ask_who: bool


def code_plan(
    kind: PlanKind,
    *,
    lookups: tuple[PlanLookup, ...] = (),
    dates: DateRange | None = None,
    date_words: str = "",
    person_ids: tuple[str, ...] = (),
    meeting_ids: tuple[str, ...] = (),
    side: Literal["you", "them", "both"] = "both",
    overdue: bool = False,
    standalone: str = "",
) -> CheckedPlan:
    """A plan code makes, with no model call: no prompt version, seconds or tokens."""
    return CheckedPlan(
        kind=kind,
        standalone=standalone,
        dates=dates,
        date_words=date_words,
        person_ids=person_ids,
        meeting_ids=meeting_ids,
        lookups=lookups,
        side=side,
        overdue=overdue,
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


def _match(people: list[Person], name: str) -> Person | None:
    """A name equal to it (any case), else the one person with a word that starts with it."""
    wanted = name.casefold()
    if not wanted:
        return None
    for person in people:
        if person.name.casefold() == wanted:
            return person
    starting = [p for p in people if any(w.startswith(wanted) for w in p.name.casefold().split())]
    return starting[0] if len(starting) == 1 else None


def parse_command(conn: sqlite3.Connection, text: str, now: datetime) -> Command | None:
    """A slash command as a plan, or None for text that is not one of COMMANDS (it goes on as a
    question)."""
    word, _, rest = text.strip().partition(" ")
    rest = rest.strip()
    command = word.casefold()
    if command == "/promises":
        return Command(code_plan("list", lookups=("promises",)), None, False)
    if command == "/week":
        return Command(
            code_plan(
                "list",
                lookups=("promises", "decisions", "open_questions"),
                dates=week_of(now.date()),
                date_words="this week",
            ),
            None,
            False,
        )
    if command == "/catchup":
        person = _match(PersonStore(conn).list_people(), rest)
        if person is None:
            return Command(None, None, True)
        return Command(code_plan("catchup", person_ids=(person.id,)), None, False)
    if command == "/general" and rest:
        return Command(None, rest, False)
    return None


def _newest_with_note(conn: sqlite3.Connection, person_id: str) -> str | None:
    for meeting in meetings_in(conn, Scope(person_ids=(person_id,))):
        if meeting["has_note"]:
            return str(meeting["id"])
    return None


def preset_plan(
    conn: sqlite3.Connection, preset: Preset, person_id: str | None, now: datetime
) -> CheckedPlan:
    this_week = week_of(now.date())
    if preset == "promised_this_week":
        return code_plan(
            "list", lookups=("promises",), dates=this_week, date_words="this week", side="you"
        )
    if preset == "overdue":
        return code_plan("list", lookups=("promises",), overdue=True)
    if preset == "decided_last_week":
        return code_plan(
            "list",
            lookups=("decisions",),
            dates=week_of(now.date() - timedelta(days=7)),
            date_words="last week",
        )
    people = () if person_id is None else (person_id,)
    if preset == "catch_up":
        return code_plan("catchup", person_ids=people)
    last = None if person_id is None else _newest_with_note(conn, person_id)
    # only the meeting's id scopes it; with no such meeting the person's meetings are the scope
    return code_plan(
        "list",
        lookups=("promises", "open_questions"),
        meeting_ids=() if last is None else (last,),
        person_ids=people if last is None else (),
    )


def starters(conn: sqlite3.Connection, now: datetime) -> dict[str, Any]:
    """Which starter questions to show: true only when the list would have a row; the person of
    the newest 1:1 with a note, as {id, name}, for the two that need one."""
    today = now.date()
    week = Scope(dates=week_of(today))
    last_week = Scope(dates=week_of(today - timedelta(days=7)))
    promised = list_promises(conn, week, side="you", overdue=False, today=today).count > 0
    overdue = list_promises(conn, Scope(), side="both", overdue=True, today=today).count > 0
    decided = list_records(conn, last_week, "decisions").count > 0
    person: dict[str, str] | None = None
    names = {p.id: p.name for p in PersonStore(conn).list_people()}
    for meeting in meetings_in(conn, Scope()):
        if meeting["has_note"] and meeting["person_id"] in names:
            person = {"id": meeting["person_id"], "name": names[meeting["person_id"]]}
            break
    return {
        "promised_this_week": promised,
        "overdue": overdue,
        "decided_last_week": decided,
        "catch_up": person,
        "open_from_last": person,
    }
