"""Tasks as records (chat tasks design §5 to §7)."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from evra.store.chats import ChatStore
from evra.store.db import connect
from evra.store.migrate import migrate
from evra.store.people import PersonStore
from evra.store.tasks import Task, TaskStore, Timing
from evra.tasks.find import Found
from evra.tasks.save import save_found, timing_of
from tests.unit.tasks.test_when import TZ, WED, ms


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    made = connect(tmp_path / "evra.db")
    migrate(made)
    yield made
    made.close()


def found(task: str = "Send the quote", **fields: object) -> Found:
    values: dict[str, object] = {
        "action": "add", "of": None, "who": None, "for_whom": None, "task": task,
        "said": task, "due": "", "remind": "", **fields,
    }  # fmt: skip
    return Found(**values)  # type: ignore[arg-type]


def save(conn: sqlite3.Connection, *what: Found, saved: tuple[Task, ...] = ()) -> list[Task]:
    return save_found(
        conn, what, saved=saved, chat_id=None, message_id="a1", said_ms=ms(WED), tz=TZ
    )


def test_a_task_with_a_due_day_gets_a_reminder(conn: sqlite3.Connection) -> None:
    priya = PersonStore(conn).find_or_create("Priya")
    [task] = save(conn, found(for_whom="priya", due="by Friday"))
    assert (task.due, task.due_on, task.ask) == ("by Friday", "2026-11-20", False)
    assert task.remind_at == ms("2026-11-20 09:00")
    assert (task.person_id, task.person, task.who) == (priya.id, "Priya", None)
    assert TaskStore(conn).of_message("a1") == [task]


def test_the_reminder_asked_for_wins_over_the_due_day() -> None:
    timing = timing_of("by Friday", "tomorrow", ms(WED), tz=TZ)
    assert (timing.due_on, timing.remind_at) == ("2026-11-20", ms("2026-11-19 09:00"))
    # not readable: asked about, though the due day could be read
    timing = timing_of("by Friday", "when she calls", ms(WED), tz=TZ)
    assert (timing.due_on, timing.remind_at, timing.ask) == ("2026-11-20", None, True)
    assert timing_of("before the launch", "", ms(WED), tz=TZ).ask
    assert timing_of("", "", ms(WED), tz=TZ) == Timing()


def test_a_change_moves_the_reminder_and_undo_takes_it_away(conn: sqlite3.Connection) -> None:
    store = TaskStore(conn)
    [task] = save(conn, found(due="by Friday"))
    store.mark_sent([task.id], ms("2026-11-20 09:00"))
    [moved] = save(conn, found("", action="change", of=0, due="Thursday"), saved=(task,))
    assert (moved.id, moved.text) == (task.id, "Send the quote")
    assert (moved.remind_at, moved.sent_at) == (ms("2026-11-19 09:00"), None)
    [dropped] = save(conn, found("", action="remove", of=0), saved=(moved,))
    assert (dropped.status, store.open(), store.next_reminder()) == ("dismissed", [], None)


def test_undo_puts_a_changed_or_dropped_task_back_and_takes_an_added_one_away(
    conn: sqlite3.Connection,
) -> None:
    store = TaskStore(conn)
    [task] = save(conn, found(due="by Friday"))
    for said in (found("Send it all", action="change", of=0, due="Thursday"),
                 found("", action="remove", of=0)):  # fmt: skip
        [after] = save(conn, said, saved=(task,))
        assert after.changed and after != task
        assert store.undo(task.id) and store.get(task.id).due_on == task.due_on
        assert (store.open()[0].text, store.open()[0].remind_at) == (task.text, task.remind_at)
    assert store.undo(task.id) and store.open() == [] and store.next_reminder() is None
    assert not store.undo(task.id)


def test_only_open_tasks_remind_and_only_once(conn: sqlite3.Connection) -> None:
    store = TaskStore(conn)
    first, second, third = save(conn, *(found(f"Task {n}", remind="at 3") for n in "ABC"))
    at = ms("2026-11-18 15:00")
    assert store.due_reminders(at - 1) == [] and store.next_reminder() == at
    store.set_status(first.id, "done")
    store.mark_sent([second.id], at)
    assert [t.id for t in store.due_reminders(at)] == [third.id]
    assert store.remind_again(second.id, at + 1) and store.next_reminder() == at
    assert not store.set_status(first.id, "lost") and not store.undo("nobody")


def test_deleting_the_chat_keeps_its_tasks(conn: sqlite3.Connection) -> None:
    chats = ChatStore(conn)
    chat = chats.create(mode="general", title="Quotes")
    store = TaskStore(conn)
    task = store.add(text="Send it", timing=Timing(remind_at=5), chat_id=chat.id, message_id="a1")
    assert (task.chat_title, store.of_messages(["a1"], 5)) == ("Quotes", [task])
    chats.delete(chat.id)
    [kept] = store.open()
    assert (kept.chat_id, kept.chat_title, kept.remind_at) == (None, None, 5)


@pytest.mark.parametrize(
    ("first", "then", "due_on", "remind"),
    [  # "make that 4", wherever the model put the 4, moves the reminder that was asked for
        ({"remind": "at 3"}, {"due": "4"}, None, "2026-11-18 16:00"),
        ({"remind": "at 3"}, {"remind": "4"}, None, "2026-11-18 16:00"),
        ({"remind": "at 3"}, {"due": "by Friday"}, "2026-11-20", "2026-11-20 09:00"),
        ({"remind": "at 3"}, {"said": "No, make that 4."}, None, "2026-11-18 16:00"),
        ({"remind": "at 3"}, {"said": "Actually 5 is better."}, None, "2026-11-18 17:00"),
        ({"remind": "at 3"}, {"said": "Make it a short call"}, None, "2026-11-18 15:00"),
        # with no day named, it stays on the day it had
        ({"remind": "tomorrow at 9"}, {"remind": "8"}, None, "2026-11-19 08:00"),
        ({"remind": "tomorrow at 9"}, {"remind": "in two hours"}, None, "2026-11-18 12:00"),
        ({"due": "by 5 pm on Friday"}, {"due": "4 pm"}, "2026-11-20", "2026-11-20 15:00"),
        ({"due": "by Friday"}, {"remind": "Thursday"}, "2026-11-19", "2026-11-19 09:00"),
        ({"due": "by Friday"}, {"due": "4", "said": "Move the reminder to 4"}, "2026-11-20",
         "2026-11-20 16:00"),
        ({"due": "by Friday"}, {"remind": "at 3", "asked": True}, "2026-11-20", "2026-11-18 15:00"),
    ],
)  # fmt: skip
def test_which_time_a_change_moves(
    conn: sqlite3.Connection,
    first: dict[str, Any],
    then: dict[str, Any],
    due_on: str | None,
    remind: str,
) -> None:
    [task] = save(conn, found(**first))
    [moved] = save(conn, found("", **{"action": "change", "of": 0, **then}), saved=(task,))
    assert (moved.due_on, moved.remind_at, moved.ask) == (due_on, ms(remind), False)


def test_each_undo_takes_back_one_change(conn: sqlite3.Connection) -> None:
    store = TaskStore(conn)
    [task] = save(conn, found(due="by Friday"))
    [second] = save(conn, found("", action="change", of=0, due="Thursday"), saved=(task,))
    [third] = save(conn, found("", action="change", of=0, due="Monday"), saved=(second,))
    assert store.undo(task.id) and store.get(task.id) == second and third != second
    assert store.undo(task.id) and store.get(task.id) == task
    assert store.undo(task.id) and store.open() == []


def test_a_reminder_that_was_sent_is_not_sent_again(conn: sqlite3.Connection) -> None:
    store = TaskStore(conn)
    [task] = save(conn, found(due="by Friday"))
    store.mark_sent([task.id], 5)
    save(conn, found("Post the quote", action="change", of=0), saved=(task,))
    assert store.next_reminder() is None  # new words only
    save(conn, found("", action="change", of=0, due="Monday"), saved=(store.get(task.id),))
    assert store.next_reminder() is not None  # a new time
    store.undo(task.id)
    assert store.next_reminder() is None


def test_forgetting_the_reminder_keeps_a_promise_with_a_day(conn: sqlite3.Connection) -> None:
    [promise] = save(conn, found(due="by Friday"))
    [alarm] = save(conn, found("Call the bank", remind="at 3"))
    gone = {"action": "remove", "said": "Forget that reminder"}
    [kept] = save(conn, found("", of=0, **gone), saved=(promise,))
    assert (kept.status, kept.due_on, kept.remind_at) == ("open", "2026-11-20", None)
    [dropped] = save(conn, found("", of=0, **gone), saved=(alarm,))
    assert dropped.status == "dismissed"
