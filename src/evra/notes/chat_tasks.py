"""A talk's next steps and the tasks saved from its chat (chat tasks design §7). The saved task is
the one that counts, one taken back stays away, and a step with a time still to come becomes a task
with its reminder. Nothing here logs a task's words."""

from __future__ import annotations

import dataclasses
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import time
from difflib import SequenceMatcher
from typing import Any, Final

from evra.notes.extract import CheckedItem
from evra.notes.validate import content_words, shared_words
from evra.store.items import ItemStore
from evra.store.meetings import now_ms
from evra.store.people import PersonStore
from evra.store.tasks import TaskStore
from evra.tasks.save import timing_of
from evra.tasks.when import MORNING

SAME: Final = 0.75  # two wordings of one task
SAME_TURN: Final = 0.5  # ...when they rest on the same words of the owner's


@dataclass(frozen=True)
class _Saved:
    id: str
    text: str
    status: str
    question: str | None  # the message it was said in


def _of_chat(conn: sqlite3.Connection, meeting: dict[str, Any]) -> list[_Saved]:
    """The tasks saved from the meeting's chat, and those its note is linked to already."""
    rows = conn.execute(
        "SELECT t.id, t.text, t.status, (SELECT q.id FROM message a JOIN message q"
        " ON q.conversation_id = a.conversation_id AND q.role = 'user' AND q.position < a.position"
        " WHERE a.id = t.message_id ORDER BY q.position DESC LIMIT 1) AS question FROM task t"
        " WHERE t.conversation_id = ?"
        " OR t.id IN (SELECT task_id FROM action_item WHERE meeting_id = ?) ORDER BY t.rowid",
        (meeting["conversation_id"], meeting["id"]),
    ).fetchall()
    return [_Saved(r["id"], r["text"], r["status"], r["question"]) for r in rows]


def _alike(task: _Saved, item: CheckedItem) -> float:
    """How surely the step is the task; 0 when it isn't. Said in the same words, any near wording
    will do. Else the step may say nothing that the task doesn't: "Send the contract" is not
    "Send the quote"."""
    theirs, ours = content_words(task.text), content_words(item.text)
    both = shared_words(item.text, task.text)
    ratio = SequenceMatcher(None, task.text.casefold(), item.text.casefold()).ratio()
    near = max(ratio, both / max(theirs, ours, 1))
    if task.question in {c.rpartition("-")[0] for c in item.citations}:
        return near if near >= SAME_TURN else 0.0
    return near if near >= SAME and both == ours else 0.0


def linker(
    conn: sqlite3.Connection, meeting: dict[str, Any]
) -> Callable[[Sequence[CheckedItem]], list[CheckedItem | None]]:
    """Each next step with the saved task that it is, the surest first and a task once; None for
    one that was taken back."""
    tasks = _of_chat(conn, meeting)

    def link(steps: Sequence[CheckedItem]) -> list[CheckedItem | None]:
        linked: list[CheckedItem | None] = list(steps)
        pairs = [
            (_alike(t, s), t.status != "undone", n, t) for n, s in enumerate(steps) for t in tasks
        ]
        pairs.sort(key=lambda p: p[:2], reverse=True)
        settled: set[int] = set()
        taken: set[str] = set()
        for near, stands, n, task in pairs:
            if not near or n in settled or task.id in taken:
                continue
            settled.add(n)
            taken.add(task.id)
            linked[n] = dataclasses.replace(steps[n], task_id=task.id) if stands else None
        return linked

    return link


def add_tasks(conn: sqlite3.Connection, generation_id: str, *, morning: time = MORNING) -> int:
    """Each of a new note's next steps with a reminder still to come, as a task of its own."""
    items = ItemStore(conn)
    people = {p.name.casefold(): p.id for p in PersonStore(conn).list_people()}
    added = 0
    for step in items.unlinked_steps(generation_id):
        timing = timing_of(step.due, "", step.said_ms, morning=morning)
        if timing.remind_at is None or timing.remind_at <= now_ms():
            continue
        who = None if step.owner == "You" else step.owner
        task = TaskStore(conn).add(
            text=step.text,
            timing=timing,
            chat_id=step.chat_id,
            message_id=step.answer_id,  # so the chat knows it: shown there, changed, not doubled
            who=who,
            person_id=people.get((who or "").casefold()),
        )
        items.link_task(step.id, task.id)
        added += 1
    return added
