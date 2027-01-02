"""What A30 found, as records: times read by code, people linked by their whole name, a task said
twice kept once (chat tasks design §5 and §6)."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence
from dataclasses import replace
from datetime import date, time, tzinfo

from evra.store.people import PersonStore
from evra.store.tasks import Task, TaskStore, Timing
from evra.tasks.find import Found, names_reminder
from evra.tasks.when import MORNING, local, read_when, reminder_ms

_BY = re.compile(r"(?:by|before|until|till|due)\b", re.IGNORECASE)


_AROUND = re.compile(  # a time that only changes: "No, make that 4 instead."
    r"^(?:(?:no|actually|sorry|ok|okay|oh|make (?:that|it)|change (?:that|it) to)\b[\s,]*)+"
    r"|\s*\b(?:instead|is better|please)\b[\s.!]*$",
    re.IGNORECASE,
)


def _same_day(words: str, day: date | None, said_ms: int, tz: tzinfo | None) -> str:
    """A time with no day of its own ("make that 4") is on the day it had, when that is to come."""
    when = read_when(words, said_ms, remind=True, tz=tz) if words else None
    if when is None or not when.any_day or day is None or day <= local(said_ms, tz).date():
        return words
    full = f"{day.isoformat()} {'at ' if words[0].isdigit() else ''}{words}"
    return full if read_when(full, said_ms, remind=True, tz=tz) else words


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
    asked: bool = False,
    reminder: bool = False,
    said: str = "",
    morning: time = MORNING,
    tz: tzinfo | None = None,
) -> Timing:
    """A saved task's times after a change. What was not said anew stays. One new time is the
    reminder's when Evra asked for it, when the words name the `reminder`, or when the task has
    no other time ("make that 4"); "by Friday" is always when it is due. `asked`: "remind me".
    When the model marked the change but gave no time, `said` is read for one."""
    only_reminds = old.remind_at is not None and old.due is None
    if not due and not remind and (only_reminds or old.ask):
        alone = _AROUND.sub("", said).strip(" .,!")
        remind = alone if read_when(alone, said_ms, remind=True, tz=tz) else ""
    if old.due and remind and not (due or asked or reminder):
        due, remind = remind, ""
    elif due and not remind and (old.ask or ((reminder or only_reminds) and not _BY.match(due))):
        due, remind = "", due
    due_day = date.fromisoformat(old.due_on) if old.due_on else None
    remind_day = None  # "remind me at 3" is the next 3 o'clock; a reminder moved keeps its day
    if old.remind_at is not None and not asked:
        remind_day = local(old.remind_at, tz).date()
    new = timing_of(
        _same_day(due, due_day, said_ms, tz),
        _same_day(remind, remind_day, said_ms, tz),
        said_ms,
        morning=morning,
        tz=tz,
    )
    if due:
        return replace(new, due=due)
    at, ask = (new.remind_at, new.ask) if remind else (old.remind_at, old.ask)
    ask = ask or (asked and at is None)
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
            about = names_reminder(f.said)
            if f.action == "remove" and about and old.due:  # the promise itself stands
                timing = Timing(old.due, old.due_on, old.due_at)
                shown.append(
                    store.change(old.id, text=old.text, timing=timing, message_id=message_id)
                )
            elif f.action == "remove":
                shown.append(store.drop(old.id, message_id))
            else:
                timing = retimed(
                    old,
                    f.due,
                    f.remind,
                    said_ms,
                    asked=f.asked,
                    reminder=about,
                    said=f.said,
                    morning=morning,
                    tz=tz,
                )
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
