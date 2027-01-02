"""The tasks of one typed turn: A30 on the owner's message, saved, and what Evra says of them
(chat tasks design §5). Logs carry counts, never a word."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from datetime import date, time, timedelta
from typing import Any, Final

from evra.assistant.compose import Turn, answer_text, answered_questions
from evra.assistant.lookup import CHOSEN
from evra.llm.cancel import Cancel
from evra.llm.provider import LlmProvider
from evra.store.chats import Chat, Message
from evra.store.tasks import Task, TaskStore
from evra.talk.partner import asks_for_an_answer
from evra.tasks.find import Found, asks_to_be_reminded, find_tasks
from evra.tasks.save import save_found
from evra.tasks.when import MORNING, local

LAST: Final = 5  # of the chat's saved tasks, as A30 reads them
NO_TIME: Final = (
    "It's on Promises, but I couldn't tell when to remind you."
    " Tell me a day or a time, such as “tomorrow at 9”."
)

WHEN: Final = "Okay. When should I remind you?"


@dataclass(frozen=True)
class TurnTasks:
    found: tuple[Found, ...] = ()
    shown: tuple[Task, ...] = ()  # added, changed or dropped
    moved_from: tuple[str, ...] = ()  # the messages a changed or removed task was shown under


def task_view(task: Task) -> dict[str, Any]:
    """A task as the window shows it."""
    return asdict(task)


def tasks_of_turn(
    conn: sqlite3.Connection,
    provider: LlmProvider,
    *,
    model: str,
    chat: Chat,
    messages: Sequence[Message],
    answer_id: str,
    cancel: Cancel,
    morning: time = MORNING,
) -> TurnTasks:
    """Find and save the tasks in the question that `answer_id` answers. A chat that is not saved
    keeps a task only when the owner asked to be reminded, and can then change
    it. May raise an LlmError; nothing is saved then."""
    pairs = answered_questions(messages, -1)
    at = next((i for i, (_, final) in enumerate(pairs) if final.id == answer_id), None)
    if at is None or pairs[at][0].kind == CHOSEN:
        return TurnTasks()
    question = pairs[at][0]
    store = TaskStore(conn)
    saved = store.of_messages([m.id for m in messages], LAST)
    keeps = chat.saved or asks_to_be_reminded(question.text)
    if not keeps and not saved:
        return TurnTasks()
    before = None
    if at > 0:
        asked, answered = pairs[at - 1]
        before = Turn(asked.text, answer_text(answered))
    found, _ = find_tasks(
        provider,
        model=model,
        message=question.text,
        before=before,
        saved=[t.text for t in saved],
        cancel=cancel,
    )
    found = tuple(f for f in found if keeps or f.of is not None)
    shown = save_found(
        conn,
        found,
        saved=saved,
        chat_id=chat.id if chat.saved else None,
        message_id=answer_id,
        said_ms=question.created_at,
        morning=morning,
    )
    moved = {saved[f.of].message_id for f in found if f.of is not None} - {answer_id, None}
    return TurnTasks(found, tuple(shown), tuple(sorted(str(m) for m in moved)))


def day_words(day: date, today: date) -> str:
    near = {today: "today", today + timedelta(days=1): "tomorrow"}.get(day)
    year = "" if day.year == today.year else f" {day.year}"
    return near or f"on {day:%A} {day.day} {day:%B}{year}"


def reminder_words(tasks: Sequence[Task], now_ms: int) -> str:
    """What Evra says of the reminders just asked for, from the times code set."""
    lines: list[str] = []
    for task in tasks:
        if task.status != "open" or (task.remind_at is None and not task.ask):
            continue
        if task.remind_at is None:
            lines.append(NO_TIME)
            continue
        at = local(task.remind_at)
        day = day_words(at.date(), local(now_ms).date())
        lines.append(f"I'll remind you {day} at {at:%H:%M}: {task.text}.")
    return "\n\n".join(dict.fromkeys(lines))


def spoken_reminder(tasks: Sequence[Task], now_ms: int) -> str:
    """The same said aloud, in few words: "Okay, today at 3"."""
    open_ = [t for t in tasks if t.status == "open"]
    times: list[str] = []
    for moment in dict.fromkeys(t.remind_at for t in open_ if t.remind_at is not None):
        at = local(moment)
        minutes = f":{at:%M}" if at.minute else ""
        part = " in the morning" if at.hour < 12 else " in the evening" if at.hour >= 18 else ""
        today = local(now_ms).date()
        day = day_words(at.date(), today)
        if day.startswith("on"):  # the thread shows the full date
            near = (at.date() - today).days < 7
            day = f"on {at:%A}" if near else f"on {at:%B} {at.day}"
        times.append(f"{day} at {at.hour % 12 or 12}{minutes}{part}")
    if times:
        return f"Okay, {' and '.join(times)}."
    return WHEN if any(t.ask for t in open_) else ""


def asked_when(answer: str) -> bool:
    """Whether Evra's answer asked for a reminder's time."""
    return WHEN in answer or NO_TIME in answer


def besides(message: str, found: Sequence[Found]) -> str:
    """What the message says apart from the reminder."""
    return " ".join(
        s
        for s in re.split(r"(?<=[.?!])\s+", message.strip())
        if not asks_to_be_reminded(s) and not any(f.said in s or s in f.said for f in found)
    )


def asks_more(message: str, found: Sequence[Found]) -> bool:
    """Whether the message asks for something besides the reminder: the model answers that."""
    rest = re.split(r"(?<=[.?!])\s+", besides(message, found))
    return any(asks_for_an_answer(s) for s in rest)
