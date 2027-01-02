"""Action items, decisions and open questions as records (BUILD.md §8.2, Plan B), each kept with
the generation that found it. An action item also has a status the owner sets: open, done or
dismissed. When the note is written again, a new action item that repeats one of the meeting's
earlier ones keeps that one's status, so a Done tick survives a rewrite. An open action item that
"You" or "Them" took on is a promise, listed across the 1:1s on the Promises page (Plan C). Item
text is content: it goes to the owner's window only, never to a log."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal

import structlog

from evra.notes.due import resolve_due
from evra.notes.extract import ALL_KINDS, CheckedItem, ItemKind, is_repeat
from evra.store.meetings import new_id, now_ms
from evra.store.people import Person
from evra.store.speakers import OneOnOne, SpeakerStore

log = structlog.get_logger(__name__)

ItemStatus = Literal["open", "done", "dismissed"]
STATUSES: tuple[ItemStatus, ...] = ("open", "done", "dismissed")
# each kind's table and the column naming who owns, made or raised it
_TABLES: dict[ItemKind, tuple[str, str]] = {
    "action_item": ("action_item", "owner_speaker_id"),
    "decision": ("decision", "made_by_speaker_id"),
    "open_question": ("open_question", "raised_by_speaker_id"),
}
# promises as their notes list them: newest meeting first, then in the order found
_NOTE_ORDER = "m.started_at DESC, m.created_at DESC, a.rowid"


@dataclass(frozen=True)
class StoredItem:
    id: str
    kind: ItemKind
    text: str
    owner: str | None  # the speaker's label: "You" or "Them"
    due: str | None
    citations: tuple[str, ...]  # utterance ids, and "user"
    status: str  # open | done | dismissed; a decision or a question is always open
    remind_at: int | None = None  # of the chat's task that it is, while still to come


@dataclass(frozen=True)
class Promise:
    id: str
    text: str
    due: str | None
    due_on: str | None  # the date `due` names, ISO, read against its meeting's day
    owner: Literal["You", "Them"]
    meeting_id: str | None  # None: a task said in a chat (`TaskStore.promises`)
    meeting_title: str  # or its chat's, "" once that is gone
    started_at: int  # when it was said, for a chat's
    person: Person | None
    utterance_id: str | None
    start_ms: int | None
    chat_id: str | None = None
    who: str | None = None  # the name said in the chat, when it is no person's the owner named
    remind_at: int | None = None  # a reminder still to come


@dataclass(frozen=True)
class Record:
    id: str
    kind: ItemKind
    text: str
    meeting_id: str
    meeting_title: str
    started_at: int
    person: Person | None
    utterance_id: str | None
    start_ms: int | None


@dataclass(frozen=True)
class Step:
    """A next step of a talk's note that is no task yet, with the words for when it is due."""

    id: str
    text: str
    owner: str
    due: str
    said_ms: int
    chat_id: str
    answer_id: str | None  # the answer to the words it was said in


@dataclass(frozen=True)
class _Earlier:
    text: str
    citations: tuple[str, ...]
    status: str
    changed_at: int | None


def _local_day(started_at_ms: int) -> date | None:
    """The meeting's local day; None for a start time no date can be made of (a corrupt row)."""
    try:
        return datetime.fromtimestamp(started_at_ms / 1000).date()
    except (OverflowError, OSError, ValueError):
        return None


def _due_on(phrase: str | None, started_at_ms: int) -> str | None:
    day = _local_day(started_at_ms)
    found = None if day is None else resolve_due(phrase, day)
    return None if found is None else found.isoformat()


def _speaker(pair: OneOnOne | None, owner: str | None) -> str | None:
    if pair is None or owner is None:
        return None
    return {"You": pair.you, "Them": pair.them}.get(owner)


def _carried(
    earlier: Sequence[_Earlier], item: CheckedItem, *, promise: bool
) -> tuple[str, int | None]:
    """The status of the earlier action item this one repeats, the newest note's first (the same
    words, or similar words about a common line: one line can hold two tasks). Not a promise
    ("dismissed") goes only to a `promise`: a task with no owner set aside would be lost, since
    its note leaves set-aside tasks out and Set aside lists only promises."""
    for old in earlier:
        if is_repeat(old.text, old.citations, item.text, item.citations):
            if old.status == "dismissed" and not promise:
                return "open", None
            return old.status, old.changed_at
    return "open", None


class ItemStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def save(self, *, meeting_id: str, generation_id: str, items: Sequence[CheckedItem]) -> None:
        """Runs inside the caller's transaction: a note and its items are saved together."""
        unknown = sorted({str(i.kind) for i in items if i.kind not in _TABLES})
        if unknown:
            raise ValueError(f"unknown item kinds: {unknown}")
        owned = any(i.owner is not None for i in items)
        pair = SpeakerStore(self._conn).one_on_one(meeting_id) if owned else None
        earlier = self._earlier_actions(meeting_id, generation_id)
        started = self._conn.execute(
            "SELECT started_at FROM meeting WHERE id = ?", (meeting_id,)
        ).fetchone()
        for item in items:
            owner = _speaker(pair, item.owner)
            if owner is None and item.owner is not None and item.owner not in ("You", "Them"):
                owner = SpeakerStore(self._conn).named(meeting_id, item.owner)
            citations = json.dumps(list(item.citations))
            if item.kind == "action_item":
                # a promise is a 1:1's task that You or Them took on (`_speaker`)
                status, changed_at = _carried(earlier, item, promise=owner is not None)
                self._conn.execute(
                    "INSERT INTO action_item (id, meeting_id, generation_id, text,"
                    " owner_speaker_id, due, due_on, status, confidence, citations_json,"
                    " status_changed_at, task_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        new_id(),
                        meeting_id,
                        generation_id,
                        item.text,
                        owner,
                        item.due,
                        None
                        if started is None
                        else _due_on(
                            item.due, self._said_ms(item.due, citations, started["started_at"])
                        ),
                        status,
                        item.confidence,
                        citations,
                        changed_at,
                        item.task_id,
                    ),
                )
                continue
            table, column = _TABLES[item.kind]
            self._conn.execute(
                f"INSERT INTO {table} (id, meeting_id, generation_id, text, {column},"
                " citations_json) VALUES (?, ?, ?, ?, ?, ?)",
                (new_id(), meeting_id, generation_id, item.text, owner, citations),
            )

    def _said_ms(self, due: str | None, citations_json: str, started_at: int) -> int:
        """When an item's due phrase was said. A talk's chat can run over days: the day of the
        cited line with the phrase, or of the last one. For a recorded meeting, its start."""
        rows = self._conn.execute(
            "SELECT text, said_at FROM utterance WHERE said_at IS NOT NULL"
            " AND id IN (SELECT value FROM json_each(?)) ORDER BY seq DESC",
            (citations_json,),
        ).fetchall()
        phrase = (due or "").casefold()
        with_it = [r["said_at"] for r in rows if phrase in r["text"].casefold()]
        return int((with_it or [r["said_at"] for r in rows] or [started_at])[0])

    def _answer_to(self, citations_json: str) -> str | None:
        """The last answer to the owner's last cited message: a task said there stands under it."""
        row = self._conn.execute(
            "SELECT a.id FROM message a JOIN (SELECT q.conversation_id, q.position FROM utterance u"
            " JOIN message q ON q.id = u.message_id AND q.role = 'user'"
            " WHERE u.id IN (SELECT value FROM json_each(?)) ORDER BY q.position DESC LIMIT 1) q"
            " ON a.conversation_id = q.conversation_id AND a.position > q.position"
            " WHERE a.role = 'assistant' AND NOT EXISTS (SELECT 1 FROM message n"
            " WHERE n.conversation_id = a.conversation_id AND n.role = 'user'"
            " AND n.position > q.position AND n.position < a.position)"
            " ORDER BY a.position DESC LIMIT 1",
            (citations_json,),
        ).fetchone()
        return None if row is None else str(row["id"])

    def unlinked_steps(self, generation_id: str) -> list[Step]:
        """The open next steps of a talk's note that someone took on by a time, and that are not
        yet a task. None once its chat is deleted: what was undone there is not known any more."""
        rows = self._conn.execute(
            "SELECT i.id, i.text, i.due, i.citations_json, s.label, m.started_at, m.conversation_id"
            " FROM action_item i JOIN speaker s ON s.id = i.owner_speaker_id"
            " JOIN meeting m ON m.id = i.meeting_id"
            " WHERE i.generation_id = ? AND m.mode = 'solo' AND i.task_id IS NULL"
            " AND m.conversation_id IS NOT NULL"
            " AND i.due IS NOT NULL AND i.status = 'open' ORDER BY i.rowid",
            (generation_id,),
        ).fetchall()
        return [
            Step(
                r["id"],
                r["text"],
                r["label"],
                r["due"],
                self._said_ms(r["due"], r["citations_json"], r["started_at"]),
                r["conversation_id"],
                self._answer_to(r["citations_json"]),
            )
            for r in rows
        ]

    def link_task(self, item_id: str, task_id: str) -> None:
        self._conn.execute("UPDATE action_item SET task_id = ? WHERE id = ?", (task_id, item_id))

    def fill_due_dates(self) -> int:
        """Read `due_on` for every action item with a due phrase and no date yet (notes saved
        before the column existed); the count of those it found a date for."""
        rows = self._conn.execute(
            "SELECT a.id, a.due, a.citations_json, m.started_at FROM action_item a"
            " JOIN meeting m ON m.id = a.meeting_id"
            " WHERE a.due IS NOT NULL AND a.due_on IS NULL"
        ).fetchall()
        filled = skipped = 0
        for r in rows:
            try:  # it runs at every start: a row no date can be read for never fails it
                day = _local_day(r["started_at"])
                said_ms = self._said_ms(r["due"], r["citations_json"], r["started_at"])
                due_on = None if day is None else _due_on(r["due"], said_ms)
            except (OverflowError, OSError, ValueError, TypeError):
                day = None
            if day is None:
                skipped += 1
                continue
            if due_on is not None:
                self._conn.execute(
                    "UPDATE action_item SET due_on = ? WHERE id = ?", (due_on, r["id"])
                )
                filled += 1
        if skipped:
            log.warning("due_dates_skipped", count=skipped)
        return filled

    def for_generation(self, generation_id: str) -> list[StoredItem]:
        """A generation's items: action items, then decisions, then open questions, each in the
        order they were found."""
        found: list[StoredItem] = []
        for kind in ALL_KINDS:
            table, column = _TABLES[kind]
            due, status, task = "NULL", "'open'", ""
            remind_at = "NULL"
            if kind == "action_item":  # one that is a chat's task is as that task is
                due = "CASE WHEN t.id IS NULL THEN i.due ELSE t.due END"
                status = (
                    "CASE WHEN t.status = 'undone' THEN 'dismissed'"
                    " ELSE COALESCE(t.status, i.status) END"
                )
                remind_at = "CASE WHEN r.sent_at IS NULL THEN r.at END"
                task = (
                    " LEFT JOIN task t ON t.id = i.task_id LEFT JOIN reminder r ON r.task_id = t.id"
                )
            rows = self._conn.execute(
                f"SELECT i.id, i.text, i.citations_json, {due} AS due, {status} AS status,"
                f" {remind_at} AS remind_at, s.label AS owner"
                f" FROM {table} i LEFT JOIN speaker s ON s.id = i.{column}{task}"
                " WHERE i.generation_id = ? ORDER BY i.rowid",
                (generation_id,),
            ).fetchall()
            found += [
                StoredItem(
                    r["id"],
                    kind,
                    r["text"],
                    r["owner"],
                    r["due"],
                    tuple(json.loads(r["citations_json"])),
                    r["status"],
                    r["remind_at"],
                )
                for r in rows
            ]
        return found

    def set_status(self, item_id: str, status: str) -> bool:
        """Tick an action item done, dismiss it, or open it again. Only those three values, and
        only action items; the time of the change is kept. One that is a chat's task changes
        with it."""
        if status not in STATUSES:
            return False
        self._conn.execute(
            "UPDATE task SET status = ?, status_changed_at = ? WHERE status != 'undone'"
            " AND id = (SELECT task_id FROM action_item WHERE id = ?)",
            (status, now_ms(), item_id),
        )
        cursor = self._conn.execute(
            "UPDATE action_item SET status = ?, status_changed_at = ? WHERE id = ?",
            (status, now_ms(), item_id),
        )
        return cursor.rowcount == 1

    def open_promises(self) -> list[Promise]:
        """Every open task the owner ("You") or the other person ("Them") took on, from each
        meeting's current note only (a rewritten note replaces its items), newest meeting first
        and in the order found. Each has who the 1:1 was with and the first line of the
        meeting's transcript it cites, so the window can open the meeting at that line."""
        return self._promises("open", _NOTE_ORDER)

    def set_aside_promises(self) -> list[Promise]:
        """Every promise the owner set aside as not one ("dismissed"), from each meeting's
        current note only, the most recently set aside first: the window lists them apart, so
        one set aside by mistake can be put back."""
        return self._promises("dismissed", f"a.status_changed_at DESC NULLS LAST, {_NOTE_ORDER}")

    def _promises(self, status: str, order: str) -> list[Promise]:
        rows = self._conn.execute(
            "SELECT a.id, a.text, a.due, a.due_on, a.citations_json, s.label AS owner,"
            " m.id AS meeting_id, m.title, m.started_at FROM action_item a"
            " JOIN generation g ON g.id = a.generation_id AND g.is_current = 1"
            " JOIN speaker s ON s.id = a.owner_speaker_id"
            " JOIN meeting m ON m.id = a.meeting_id"
            " WHERE a.status = ? AND (s.label IN ('You', 'Them') OR m.mode = 'solo')"
            f" AND a.task_id IS NULL ORDER BY {order}",  # a chat's task is listed as that
            (status,),
        ).fetchall()
        cited = {r["id"]: json.loads(r["citations_json"]) for r in rows}
        starts = self._line_starts([c for ids in cited.values() for c in ids])
        people = SpeakerStore(self._conn).people_by_meeting()
        promises: list[Promise] = []
        for r in rows:
            line = next((c for c in cited[r["id"]] if c in starts), None)
            promises.append(
                Promise(
                    id=r["id"],
                    text=r["text"],
                    due=r["due"],
                    due_on=r["due_on"],
                    owner="You" if r["owner"] == "You" else "Them",
                    meeting_id=r["meeting_id"],
                    meeting_title=r["title"],
                    started_at=r["started_at"],
                    person=people.get(r["meeting_id"]),
                    utterance_id=line,
                    start_ms=None if line is None else starts[line],
                    who=None if r["owner"] in ("You", "Them") else r["owner"],  # named in a talk
                )
            )
        return promises

    def current_records(self, kind: Literal["decision", "open_question"]) -> list[Record]:
        """Every decision or open question from each meeting's current note only, newest meeting
        first and in the note's order, each with the first transcript line it cites."""
        table = _TABLES[kind][0]
        rows = self._conn.execute(
            f"SELECT a.id, a.text, a.citations_json, m.id AS meeting_id, m.title, m.started_at"
            f" FROM {table} a JOIN generation g ON g.id = a.generation_id AND g.is_current = 1"
            f" JOIN meeting m ON m.id = a.meeting_id ORDER BY {_NOTE_ORDER}"
        ).fetchall()
        cited = {r["id"]: json.loads(r["citations_json"]) for r in rows}
        starts = self._line_starts([c for ids in cited.values() for c in ids])
        people = SpeakerStore(self._conn).people_by_meeting()
        records: list[Record] = []
        for r in rows:
            line = next((c for c in cited[r["id"]] if c in starts), None)
            records.append(
                Record(
                    r["id"],
                    kind,
                    r["text"],
                    r["meeting_id"],
                    r["title"],
                    r["started_at"],
                    people.get(r["meeting_id"]),
                    line,
                    None if line is None else starts[line],
                )
            )
        return records

    def _line_starts(self, cited: Sequence[str]) -> dict[str, int]:
        """When each cited line starts, for lines in their meeting's current transcript (a
        citation of the owner's notes, "user", is no line)."""
        rows = self._conn.execute(
            "SELECT u.id, u.start_ms FROM utterance u"
            " JOIN transcript_version v ON v.id = u.version_id AND v.is_current = 1"
            " WHERE u.id IN (SELECT value FROM json_each(?))",
            (json.dumps(sorted(set(cited))),),
        ).fetchall()
        return {r["id"]: r["start_ms"] for r in rows}

    def _earlier_actions(self, meeting_id: str, generation_id: str) -> list[_Earlier]:
        rows = self._conn.execute(
            "SELECT a.text, a.citations_json, a.status, a.status_changed_at FROM action_item a"
            " JOIN generation g ON g.id = a.generation_id"
            " WHERE a.meeting_id = ? AND a.generation_id != ?"
            " ORDER BY g.created_at DESC, g.rowid DESC, a.rowid",
            (meeting_id, generation_id),
        ).fetchall()
        return [
            _Earlier(
                r["text"],
                tuple(json.loads(r["citations_json"])),
                r["status"],
                r["status_changed_at"],
            )
            for r in rows
        ]
