"""What A30 found, as records: times read by code, people linked by their whole name, a task said
twice kept once (chat tasks design §5 and §6)."""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from datetime import time, tzinfo

from evra.store.people import PersonStore
from evra.store.tasks import Task, TaskStore, Timing
from evra.tasks.find import Found
from evra.tasks.when import MORNING, read_when, reminder_ms


def timing_of(
    due: str,
    remind: str,
    said_ms: int,
    *,
    asked: bool = False,
    morning: time = MORNING,
    tz: tzinfo | None = None,
) -> Timing:
    """A reminder at the time asked for, else ahead of when it is due. Words that can't be read
    set nothing and ask: a due phrase only when it was to give the reminder."""
    due_when = read_when(due, said_ms, tz=tz) if due else None
    when = read_when(remind, said_ms, remind=True, tz=tz) if remind else due_when
    at = None
    if when is not None:
        at = reminder_ms(when, said_ms, remind=bool(remind), morning=morning, tz=tz)
    return Timing(
        due=due or None,
        due_on=None if due_when is None else due_when.day.isoformat(),
        due_at=None if due_when is None else due_when.at_ms,
        remind_at=at,
        ask=at is None and bool(due or remind or asked),
    )


def retimed(
    old: Task,
    due: str,
    remind: str,
    said_ms: int,
    *,
    morning: time = MORNING,
    tz: tzinfo | None = None,
) -> Timing:
    """A saved task's times after a change. A time it was asked for is its reminder's. What was
    not said anew stays."""
    if old.ask and not remind:
        due, remind = "", due
    new = timing_of(due, remind, said_ms, morning=morning, tz=tz)
    if due:
        return new
    at, ask = (new.remind_at, new.ask) if remind else (old.remind_at, old.ask)
    return Timing(old.due, old.due_on, old.due_at, at, ask)


def save_found(
    conn: sqlite3.Connection,
    found: Sequence[Found],
    *,
    saved: Sequence[Task],
    chat_id: str | None,
    message_id: str | None,
    said_ms: int,
    morning: time = MORNING,
    tz: tzinfo | None = None,
) -> list[Task]:
    """Each in order; `saved` are the tasks its numbers name. Returns those added, changed
    or dropped."""
    store = TaskStore(conn)
    people = {p.name.casefold(): p.id for p in PersonStore(conn).list_people()}
    shown: list[Task] = []
    for f in found:
        if f.of is not None:
            old = saved[f.of]
            if f.action == "remove":
                shown.append(store.drop(old.id, message_id))
            else:
                timing = retimed(old, f.due, f.remind, said_ms, morning=morning, tz=tz)
                text = f.task or old.text
                shown.append(store.change(old.id, text=text, timing=timing, message_id=message_id))
            continue
        timing = timing_of(f.due, f.remind, said_ms, asked=f.asked, morning=morning, tz=tz)
        other = f.who or f.for_whom
        shown.append(
            store.add(
                text=f.task,
                timing=timing,
                chat_id=chat_id,
                message_id=message_id,
                who=f.who,
                for_whom=f.for_whom,
                person_id=people.get(other.casefold()) if other else None,
            )
        )
    return shown
