"""What the prep brief (A13 v3) reads, and the assistant's topic answers and catch-up with it: a
note's points as lines, then its records still open (RC8), each task led once by who owes it. A
brief reads the notes of a person's newest 1:1s that have one, m:1 the latest. Notes, records and
names are content: nothing here logs."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence
from dataclasses import replace
from typing import Any

from evra.notes.brief import BRIEF_MEETINGS, BriefSource
from evra.notes.extract import ALL_KINDS, ITEM_SECTIONS, ItemKind
from evra.notes.templates import load_template
from evra.notes.title import NOTE_CHARS, as_lines, note_text
from evra.store.items import ItemStore, StoredItem
from evra.store.meetings import MeetingStore
from evra.store.notes import SUGGESTIONS, NoteStore, StoredNote
from evra.store.people import OWNER_NAME, Person
from evra.store.speakers import THEM, SpeakerStore

# how a decision and a question read among a note's lines for a brief (RC8)
_RECORD_LEADS: dict[ItemKind, str] = {"decision": "Decision", "open_question": "Open question"}


def _meetings_with(conn: sqlite3.Connection, person: Person) -> list[dict[str, Any]]:
    """The person's 1:1s, newest first, as `list_meetings` reads them."""
    people = SpeakerStore(conn).people_by_meeting()
    return [
        row
        for row in MeetingStore(conn).list_meetings()
        if (found := people.get(row["id"])) is not None and found.id == person.id
    ]


def owed(text: str, owner: str | None, due: str | None) -> str:
    """A task as one line: led once by who owes it ("You: …" or "Them: …"), in place of a "You:"
    or "Them:" lead the text already has, then its due date when the text doesn't already say
    it. A task no one took on has no lead."""
    line = text
    if owner:
        labels = sorted({OWNER_NAME, THEM, owner}, key=len, reverse=True)
        lead = re.compile(rf"^(?:{'|'.join(re.escape(n) for n in labels)})\s*:\s*", re.IGNORECASE)
        line = f"{owner}: {lead.sub('', text)}"
    if due and due.casefold() not in text.casefold():
        line = f"{line} (due {due})"
    return line


def _record_kinds(template_id: str) -> list[ItemKind]:
    """The kinds of record in the order the note's template shows their sections."""
    try:
        sections = [section.id for section in load_template(template_id).sections]
    except KeyError:  # a template since removed: the kinds' own order
        sections = []

    def place(kind: ItemKind) -> int:
        section = ITEM_SECTIONS[kind]
        return sections.index(section) if section in sections else len(sections)

    return sorted(ALL_KINDS, key=place)


def open_records_text(items: Sequence[StoredItem], template_id: str) -> str:
    """A note's records still open (RC8), as lines in the order the note shows them: "Decision:
    …", a task led by its stored owner ("You: …" or "Them: …", the notes' own words) with its due
    date, "Open question: …". A task done or set aside is left out. They get their own room
    (whole lines, NOTE_CHARS), so the note's points are never cut for them."""
    lines: list[str] = []
    for kind in _record_kinds(template_id):
        for item in items:
            if item.kind != kind or item.status != "open":
                continue
            if kind == "action_item":
                lines.append(owed(item.text, item.owner, item.due))
            else:
                lines.append(f"{_RECORD_LEADS[kind]}: {item.text}")
    return as_lines(lines, NOTE_CHARS)


def note_with_records(note: StoredNote, items: Sequence[StoredItem]) -> str:
    """A note as a brief reads it: its points as lines, as the title reads them, then its records
    still open. "" for a note with neither. What Evra suggested in a talk and the owner did not
    agree to is no part of it."""
    records = open_records_text(items, note.template)
    owned = replace(note, blocks=tuple(b for b in note.blocks if b.section != SUGGESTIONS))
    return "\n".join(part for part in (note_text(owned), records) if part)


def brief_sources(
    conn: sqlite3.Connection, person: Person, limit: int = BRIEF_MEETINGS
) -> list[BriefSource]:
    """The notes of the person's newest 1:1s that have one, m:1 the latest. Each is read as the
    title reads a note (its points), then its records still open: what a brief asks about."""
    notes, items = NoteStore(conn), ItemStore(conn)
    sources: list[BriefSource] = []
    for row in _meetings_with(conn, person):
        note = notes.current_note(row["id"]) if row["has_note"] else None
        if note is None:
            continue
        text = note_with_records(note, items.for_generation(note.generation_id))
        if not text:
            continue
        alias = f"m:{len(sources) + 1}"
        sources.append(
            BriefSource(alias, row["id"], str(row["title"]), int(row["started_at"]), text)
        )
        if len(sources) == limit:
            break
    return sources
