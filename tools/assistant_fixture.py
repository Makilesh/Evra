"""The Assistant's test meetings (step 0): eight short synthetic 1:1s across four weeks of
November 2026 with three made-up people, the lines planted in them, the frozen fixture's shape
and its loader. tools/make_assistant_fixture.py writes tests/fixtures/assistant/meetings.json
from these specs with a local model and Evra's own note job; the bake-off
(tools/bakeoff_assistant.py) and the tests load it with `load_fixture`. Everything here is made
up, so it is safe to commit."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from evra.notes.extract import CheckedItem
from evra.notes.validate import CheckedBullet, CheckedNote, CheckedSection
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore
from evra.store.notes import NoteStore
from evra.store.people import PersonStore
from evra.store.speakers import SpeakerStore
from tools.assistant_specs import (
    ABSENT,
    MEETINGS,
    PEOPLE,
    Absent,
    MeetingSpec,
    Planted,
    shares_keywords,
)

FIXTURE = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "assistant" / "meetings.json"
NOW = datetime(2026, 11, 27, 17, 0)  # the bake-off's clock, local time (a Friday)
MINUTES = 10
TEMPLATE = "one_on_one"
_DAYS = "monday|tuesday|wednesday|thursday|friday|saturday|sunday"
_MONTHS = (
    "january|february|march|april|may|june|july|august|september|october|november|december"
    "|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec"
)
# Every form step 1's due-date reader resolves, and two it won't; matched on the lower-cased due.
DUE_FORMS: dict[str, str] = {
    "a weekday": rf"(on )?({_DAYS})",
    "by Friday": rf"by ({_DAYS})",
    "next week": r"(by |in )?next week",
    "end of the week": r"(by )?(the )?end of (the |this )?week",
    "end of the month": r"(by )?(the )?end of (the |this )?month",
    "today": r"(by )?(the end of )?today",
    "tomorrow": r"(by )?tomorrow",
    "next Monday": rf"(by )?next ({_DAYS})",
    "a month and day": (
        rf"(by |on )?(({_MONTHS})\.? \d{{1,2}}(st|nd|rd|th)?"
        rf"|\d{{1,2}}(st|nd|rd|th)? ({_MONTHS})\.?)"
    ),
    "an ISO date": r"(by |on )?\d{4}-\d{2}-\d{2}",
    "soon": r"soon",
    "before the launch": r"before the launch",
}


__all__ = [
    "ABSENT",
    "DUE_FORMS",
    "FIXTURE",
    "MEETINGS",
    "MINUTES",
    "NOW",
    "PEOPLE",
    "TEMPLATE",
    "Absent",
    "MeetingSpec",
    "Planted",
    "load_fixture",
    "shares_keywords",
    "started_at_ms",
]


def started_at_ms(started_at: str) -> int:
    """A fixture's local ISO time ("2026-11-02T10:00:00") as epoch milliseconds."""
    return int(datetime.fromisoformat(started_at).timestamp() * 1000)


def load_fixture(conn: sqlite3.Connection, fixture: Mapping[str, Any]) -> dict[str, str]:
    """Load the fixture into a migrated database through Evra's stores, as the note job saves a
    note. Returns the database ids by fixture key: meetings ("m1"), items ("m1.p1", "m1.x1")
    and people (by name). Each store call keeps its own transaction, as the app's do."""
    ids: dict[str, str] = {}
    people = PersonStore(conn)
    for name in fixture["people"]:
        ids[name] = people.find_or_create(name).id
    meetings, notes, items = MeetingStore(conn), NoteStore(conn), ItemStore(conn)
    for meeting in fixture["meetings"]:
        mid = meetings.create_meeting(
            title=meeting["title"],
            mode="one_on_one",
            situation="call_headphones",
            template=meeting["note"]["template"],
            started_at_ms=started_at_ms(meeting["started_at"]),
        )
        ids[meeting["key"]] = mid
        vid = meetings.create_transcript_version(mid, kind="final", model="fixture")
        line_ids = [
            meetings.add_utterance(
                version_id=vid,
                meeting_id=mid,
                channel=int(u["ch"]),
                start_ms=int(u["start_ms"]),
                end_ms=int(u["end_ms"]),
                text=str(u["text"]),
            ).id
            for u in meeting["utterances"]
        ]
        if meeting["with"]:
            SpeakerStore(conn).set_person(mid, ids[meeting["with"]])
        meetings.finish_meeting(mid)
        # finish_meeting stamps the load time; the call ended `minutes` after it started
        ended = started_at_ms(meeting["started_at"]) + int(meeting["minutes"]) * 60_000
        conn.execute("UPDATE meeting SET ended_at = ? WHERE id = ?", (ended, mid))
        note, found = _note(meeting, line_ids), _items(meeting, line_ids)
        generation_id = notes.save_generation(
            meeting_id=mid,
            transcript_version_id=vid,
            note=note,
            provider="fixture",
            model="fixture",
            prompt_version="fixture",
            template=meeting["note"]["template"],
            tokens_in=0,
            tokens_out=0,
            items=found,
        )
        stored = items.for_generation(generation_id)
        for item, row in zip(_in_store_order(meeting["items"]), stored, strict=True):
            ids[item["key"]] = row.id
            if item["kind"] == "action_item" and item["status"] != "open":
                items.set_status(row.id, item["status"])
    return ids


def _cited(lines: Sequence[int], line_ids: Sequence[str]) -> tuple[str, ...]:
    return tuple(line_ids[i] for i in lines)


def _note(meeting: Mapping[str, Any], line_ids: Sequence[str]) -> CheckedNote:
    note = meeting["note"]
    summary = tuple(CheckedBullet(p["text"], _cited(p["lines"], line_ids)) for p in note["summary"])
    sections = tuple(
        CheckedSection(
            s["id"],
            s["title"],
            tuple(CheckedBullet(p["text"], _cited(p["lines"], line_ids)) for p in s["points"]),
        )
        for s in note["sections"]
    )
    kept = len(summary) + sum(len(s.bullets) for s in sections)
    return CheckedNote(summary, sections, kept, 0, {})


def _in_store_order(items: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    """`ItemStore.for_generation`'s order: action items, decisions, then open questions, each
    in the order saved."""
    order = {"action_item": 0, "decision": 1, "open_question": 2}
    return sorted(items, key=lambda item: order[str(item["kind"])])


def _items(meeting: Mapping[str, Any], line_ids: Sequence[str]) -> list[CheckedItem]:
    return [
        CheckedItem(
            item["kind"],
            item["text"],
            _cited(item["lines"], line_ids),
            item["owner"],
            item["due"],
            None,
        )
        for item in _in_store_order(meeting["items"])
    ]
