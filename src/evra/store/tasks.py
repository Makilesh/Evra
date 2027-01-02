"""Tasks said in a chat and their reminders (migration 0009, chat tasks design §7). A task's words
are content: they go to the owner's window and a Windows notification only, never to a log."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from evra.store.db import writing
from evra.store.items import STATUSES, Promise
from evra.store.meetings import new_id, now_ms
from evra.store.people import Person

_READ = (
    "SELECT t.*, r.at, r.sent_at, c.title AS chat_title, p.display_name AS person"
    " FROM task t LEFT JOIN reminder r ON r.task_id = t.id"
    " LEFT JOIN conversation c ON c.id = t.conversation_id"
    " LEFT JOIN person p ON p.id = t.person_id"
)


@dataclass(frozen=True)
class Task:
    id: str
    created_at: int
    chat_id: str | None
    chat_title: str | None
    message_id: str | None
    text: str
    who: str | None  # None: the owner
    for_whom: str | None
    person_id: str | None
    person: str | None
    due: str | None
    due_on: str | None
    due_at: int | None
    ask: bool  # a time was given that code could not read
    status: str
    remind_at: int | None
    sent_at: int | None
    changed: bool = False  # the turn it is shown under changed or dropped it: Undo puts it back


@dataclass(frozen=True)
class Timing:
    """When a task is due and reminded of."""

    due: str | None = None
    due_on: str | None = None
    due_at: int | None = None
    remind_at: int | None = None
    ask: bool = False


def _task(row: sqlite3.Row) -> Task:
    return Task(
        id=row["id"],
        created_at=row["created_at"],
        chat_id=row["conversation_id"],
        chat_title=row["chat_title"],
        message_id=row["message_id"],
        text=row["text"],
        who=row["who"],
        for_whom=row["for_whom"],
        person_id=row["person_id"],
        person=row["person"],
        due=row["due"],
        due_on=row["due_on"],
        due_at=row["due_at"],
        ask=bool(row["ask"]),
        status=row["status"],
        remind_at=row["at"],
        sent_at=row["sent_at"],
        changed=row["before_json"] is not None,
    )


def as_promise(task: Task) -> Promise:
    """A chat's task as the Promises page and the lists show it, beside the meetings' ones."""
    linked = task.person_id is not None and task.person is not None
    return Promise(
        id=task.id,
        text=task.text,
        due=task.due,
        due_on=task.due_on,
        owner="You" if task.who is None else "Them",
        meeting_id=None,
        meeting_title=task.chat_title or "",
        started_at=task.created_at,
        person=Person(str(task.person_id), str(task.person)) if linked else None,
        utterance_id=None,
        start_ms=None,
        chat_id=task.chat_id,
        who=None if linked else task.who or task.for_whom,
        remind_at=task.remind_at if task.sent_at is None else None,
    )


class TaskStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(
        self,
        *,
        text: str,
        timing: Timing,
        chat_id: str | None = None,
        message_id: str | None = None,
        who: str | None = None,
        for_whom: str | None = None,
        person_id: str | None = None,
    ) -> Task:
        task_id = new_id()
        with writing(self._conn):
            self._conn.execute(
                "INSERT INTO task (id, created_at, conversation_id, message_id, text, who,"
                " for_whom, person_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (task_id, now_ms(), chat_id, message_id, text, who, for_whom, person_id),
            )
            self._time(task_id, timing)
        return self.get(task_id)

    def get(self, task_id: str) -> Task:
        """Raises KeyError for no such task."""
        row = self._conn.execute(f"{_READ} WHERE t.id = ?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(task_id)
        return _task(row)

    def change(
        self, task_id: str, *, text: str, timing: Timing, message_id: str | None = None
    ) -> Task:
        """New words and times. `message_id` is the turn that changed it, if one did: the task is
        shown under it from now on. A reminder already sent is set again by a new time."""
        with writing(self._conn):
            self.get(task_id)
            if message_id is not None:
                self._keep_before(task_id)
            self._conn.execute(
                "UPDATE task SET text = ?, message_id = COALESCE(?, message_id) WHERE id = ?",
                (text, message_id, task_id),
            )
            self._time(task_id, timing)
        return self.get(task_id)

    def drop(self, task_id: str, message_id: str | None) -> Task:
        """Set aside by a turn, and shown under it."""
        with writing(self._conn):
            self._keep_before(task_id)
            self._conn.execute(
                "UPDATE task SET status = 'dismissed', status_changed_at = ?,"
                " message_id = COALESCE(?, message_id) WHERE id = ?",
                (now_ms(), message_id, task_id),
            )
        return self.get(task_id)

    def undo(self, task_id: str) -> bool:
        """What the last turn did to it: a task it changed or dropped is as before, one it added
        goes with its reminder. In a saved chat it is remembered as undone, for the chat's note."""
        with writing(self._conn):
            row = self._conn.execute(
                "SELECT before_json, conversation_id FROM task WHERE id = ? AND status != 'undone'",
                (task_id,),
            ).fetchone()
            if row is None:
                return False
            if row["before_json"] is None:
                if row["conversation_id"] is None:
                    self._conn.execute("DELETE FROM task WHERE id = ?", (task_id,))
                    return True
                self._conn.execute("DELETE FROM reminder WHERE task_id = ?", (task_id,))
                self._conn.execute("UPDATE task SET status = 'undone' WHERE id = ?", (task_id,))
                return True
            old = json.loads(row["before_json"])
            self._conn.execute(
                "UPDATE task SET text = ?, message_id = ?, status = 'open', before_json = ?"
                " WHERE id = ?",
                (old["text"], old["message_id"], old.get("before"), task_id),
            )
            self._time(task_id, Timing(**old["timing"]), old.get("sent_at"))
        return True

    def take_back(self, message_id: str) -> None:
        """What a turn did, before it is read again with more words: a task it added is gone, and
        not remembered as the owner's own undoing."""
        with writing(self._conn):
            for task in self.of_message(message_id):
                if task.changed:
                    self.undo(task.id)
                else:
                    self._conn.execute("DELETE FROM task WHERE id = ?", (task.id,))

    def _keep_before(self, task_id: str) -> None:
        """For `undo`, with what an earlier turn changed inside: each Undo takes back one turn."""
        old = self.get(task_id)
        timing = Timing(old.due, old.due_on, old.due_at, old.remind_at, old.ask)
        row = self._conn.execute("SELECT before_json FROM task WHERE id = ?", (task_id,)).fetchone()
        kept = {
            "text": old.text,
            "message_id": old.message_id,
            "timing": asdict(timing),
            "sent_at": old.sent_at,
            "before": row["before_json"],
        }
        self._conn.execute(
            "UPDATE task SET before_json = ? WHERE id = ?", (json.dumps(kept), task_id)
        )

    def set_status(self, task_id: str, status: str) -> bool:
        if status not in STATUSES:
            return False
        cursor = self._conn.execute(
            "UPDATE task SET status = ?, status_changed_at = ? WHERE id = ? AND status != 'undone'",
            (status, now_ms(), task_id),
        )
        return cursor.rowcount == 1

    def open(self) -> list[Task]:
        """The newest first."""
        return self._read("WHERE t.status = 'open' ORDER BY t.created_at DESC, t.rowid DESC")

    def set_aside(self) -> list[Task]:
        """The most recently set aside first."""
        return self._read("WHERE t.status = 'dismissed' ORDER BY t.status_changed_at DESC")

    def of_message(self, message_id: str) -> list[Task]:
        return self._read(
            "WHERE t.message_id = ? AND t.status != 'undone' ORDER BY t.rowid", message_id
        )

    def of_messages(self, message_ids: Sequence[str], newest: int) -> list[Task]:
        """The last open tasks said in these messages' chat, the oldest of them first. By its
        messages, since a chat that is not saved has no row to go by."""
        where = (
            "WHERE t.message_id IN (SELECT value FROM json_each(?)) AND t.status = 'open'"
            " ORDER BY t.rowid DESC LIMIT ?"
        )
        return self._read(where, json.dumps(list(message_ids)), newest)[::-1]

    def due_reminders(self, now: int) -> list[Task]:
        """Open tasks whose reminder's time has come and was not sent, the earliest first."""
        where = "WHERE r.sent_at IS NULL AND r.at <= ? AND t.status = 'open' ORDER BY r.at, t.rowid"
        return self._read(where, now)

    def next_reminder(self) -> int | None:
        """When the next one not sent is due (it may be past); None when none waits."""
        row = self._conn.execute(
            "SELECT MIN(r.at) AS at FROM reminder r JOIN task t ON t.id = r.task_id"
            " WHERE r.sent_at IS NULL AND t.status = 'open'"
        ).fetchone()
        at: int | None = row["at"]
        return at

    def mark_sent(self, task_ids: Sequence[str], at: int) -> None:
        with writing(self._conn):
            self._conn.executemany(
                "UPDATE reminder SET sent_at = ? WHERE task_id = ?", [(at, t) for t in task_ids]
            )

    def remind_again(self, task_id: str, at: int) -> bool:
        cursor = self._conn.execute(
            "UPDATE reminder SET at = ?, sent_at = NULL WHERE task_id = ?", (at, task_id)
        )
        return cursor.rowcount == 1

    def _read(self, where: str, *values: object) -> list[Task]:
        return [_task(r) for r in self._conn.execute(f"{_READ} {where}", values).fetchall()]

    def _time(self, task_id: str, timing: Timing, sent_at: int | None = None) -> None:
        """A reminder that was sent and keeps its time stays sent."""
        row = self._conn.execute(
            "SELECT at, sent_at FROM reminder WHERE task_id = ?", (task_id,)
        ).fetchone()
        if row is not None and row["at"] == timing.remind_at:
            sent_at = row["sent_at"]
        self._conn.execute(
            "UPDATE task SET due = ?, due_on = ?, due_at = ?, ask = ? WHERE id = ?",
            (timing.due, timing.due_on, timing.due_at, timing.ask, task_id),
        )
        self._conn.execute("DELETE FROM reminder WHERE task_id = ?", (task_id,))
        if timing.remind_at is not None:
            self._conn.execute(
                "INSERT INTO reminder (task_id, at, sent_at) VALUES (?, ?, ?)",
                (task_id, timing.remind_at, sent_at),
            )
