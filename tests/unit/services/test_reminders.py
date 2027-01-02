"""The reminder clock, with a pretend clock: on time, asleep, closed, held, ticked and undone."""

import sqlite3
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from evra.services.reminders import ReminderService, notice
from evra.store.db import connect
from evra.store.migrate import migrate
from evra.store.tasks import Task, TaskStore, Timing
from evra.tasks.when import moment

START = 1_000_000


class Clock:
    def __init__(self, tmp_path: Path) -> None:
        self.db = tmp_path / "evra.db"
        self.conn: sqlite3.Connection = connect(self.db)
        migrate(self.conn)
        self.store = TaskStore(self.conn)
        self.now, self.held, self.works = START, False, True
        self.sent: list[tuple[str, str, list[str]]] = []
        self.service = self.started()

    def started(self) -> ReminderService:
        return ReminderService(
            connect=lambda: connect(self.db),
            notify=self._notify,
            held=lambda: self.held,
            now=lambda: self.now,
        )

    def _notify(self, title: str, text: str, ids: Sequence[str]) -> bool:
        if self.works:
            self.sent.append((title, text, list(ids)))
        return self.works

    def task(self, text: str, at: int, **more: str) -> Task:
        return self.store.add(text=text, timing=Timing(remind_at=at), **more)

    def at(self, now: int) -> list[str]:
        """What is sent when the clock is looked at then."""
        self.now, before = now, len(self.sent)
        self.service.tick()
        return [title for title, _, _ in self.sent[before:]]


def test_a_reminder_is_sent_once_and_not_before_its_time(tmp_path: Path) -> None:
    clock = Clock(tmp_path)
    task = clock.task("Call the bank", START + 10)
    assert clock.service.waiting() and clock.at(START + 9) == []
    assert clock.at(START + 10) == ["Call the bank"] and clock.sent[0][2] == [task.id]
    assert clock.at(START + 11) == [] and not clock.service.waiting()


def test_asleep_or_a_changed_clock_sends_what_was_missed_as_one(tmp_path: Path) -> None:
    clock = Clock(tmp_path)
    clock.task("Call the bank", START + 10)
    clock.task("Water the basil", START + 20)
    assert clock.at(START + 9_000_000) == ["2 reminders"]
    assert clock.sent[0][1] == "Call the bank\nWater the basil"
    assert clock.at(START) == []  # the clock set back sends nothing twice


def test_missed_while_closed_says_so(tmp_path: Path) -> None:
    clock = Clock(tmp_path)
    for n in range(3):
        clock.task(f"Task {n}", START + n)
    clock.now = START + 50
    clock.service = clock.started()
    assert clock.at(START + 55) == ["3 reminders while Evra was closed"]


def test_it_waits_while_recording_or_talking(tmp_path: Path) -> None:
    clock = Clock(tmp_path)
    clock.task("Call the bank", START + 10)
    clock.held = True
    assert clock.at(START + 10) == [] and clock.service.waiting()
    clock.held = False
    assert clock.at(START + 99) == ["Call the bank"]


def test_ticked_undone_and_set_aside_send_nothing(tmp_path: Path) -> None:
    clock = Clock(tmp_path)
    done, undone, aside = (clock.task(t, START + 10) for t in ("A", "B", "C"))
    clock.store.set_status(done.id, "done")
    clock.store.undo(undone.id)
    clock.store.set_status(aside.id, "dismissed")
    assert clock.at(START + 10) == [] and not clock.service.waiting()


def test_one_that_could_not_be_shown_is_tried_again(tmp_path: Path) -> None:
    clock = Clock(tmp_path)
    clock.task("Call the bank", START + 10)
    clock.works = False
    assert clock.at(START + 10) == []
    clock.works = True
    assert clock.at(START + 15) == ["Call the bank"]


def test_what_a_notification_says(tmp_path: Path) -> None:
    clock = Clock(tmp_path)
    mine = clock.task("Send the quote", 1, for_whom="Priya")
    assert notice([mine], closed=True, now=1) == ("Send the quote", "For Priya")
    theirs = clock.task("Send the numbers", 1, who="Arjun")
    assert notice([theirs], closed=False, now=1)[1] == "From Arjun"
    assert notice([clock.task("Rest", 1)], closed=False, now=1)[1] == "A reminder from Evra"


def test_a_notification_names_the_day_as_it_is_seen_then(tmp_path: Path) -> None:
    day = datetime(2026, 11, 19, 15)
    timing = Timing(due="tomorrow at 3", due_on="2026-11-19", due_at=moment(day), remind_at=1)
    task = Clock(tmp_path).store.add(text="Send the quote", timing=timing)
    said = notice([task], closed=False, now=moment(day.replace(hour=14)))
    assert said == ("Send the quote", "Due today at 15:00")
