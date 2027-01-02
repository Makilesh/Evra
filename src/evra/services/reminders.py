"""Reminders, sent once each as a Windows notification (chat tasks design §6). One thread looks at
the clock every few seconds, so a PC that slept or whose time was changed needs nothing special.
Nothing is sent during a recording or a talk: it comes when that ends. Logs carry counts only."""

from __future__ import annotations

import contextlib
import sqlite3
import threading
from collections.abc import Callable, Sequence

import structlog

from evra.constants import APP_NAME
from evra.store.meetings import now_ms
from evra.store.tasks import Task, TaskStore

log = structlog.get_logger(__name__)

EVERY_S = 5.0
Notify = Callable[[str, str, Sequence[str]], bool]


def notice(tasks: Sequence[Task], *, closed: bool) -> tuple[str, str]:
    """A notification's title and text. `closed`: they came due before Evra was started."""
    if len(tasks) > 1:
        title = f"{len(tasks)} reminders" + (f" while {APP_NAME} was closed" if closed else "")
        return title, "\n".join(t.text for t in tasks)
    [task] = tasks
    facts = [
        f"From {task.who}" if task.who else "",
        f"For {task.for_whom}" if task.for_whom else "",
        f"Due {task.due}" if task.due else "",
    ]
    return task.text, " · ".join(f for f in facts if f) or f"A reminder from {APP_NAME}"


class ReminderService:
    def __init__(
        self,
        *,
        connect: Callable[[], sqlite3.Connection],
        notify: Notify,
        held: Callable[[], bool],
        now: Callable[[], int] = now_ms,
    ) -> None:
        self._connect = connect
        self._notify = notify
        self._held = held
        self._now = now
        self._started = now()
        self._over = threading.Event()
        self._thread: threading.Thread | None = None

    def waiting(self) -> bool:
        """A reminder is still to be sent."""
        with contextlib.closing(self._connect()) as conn:
            return TaskStore(conn).next_reminder() is not None

    def tick(self) -> None:
        """Send what is due, as one notification. One that could not be shown is tried again."""
        if self._held():
            return
        with contextlib.closing(self._connect()) as conn:
            store = TaskStore(conn)
            now = self._now()
            due = store.due_reminders(now)
            if not due:
                return
            closed = all((t.remind_at or 0) < self._started for t in due)
            title, text = notice(due, closed=closed)
            ids = [t.id for t in due]
            if self._notify(title, text, ids):
                store.mark_sent(ids, now)
                log.info("reminders_sent", count=len(ids), closed=closed)

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="reminders", daemon=True)
        self._thread.start()

    def shutdown(self) -> None:
        self._over.set()
        if self._thread is not None:
            self._thread.join(2.0)

    def _run(self) -> None:
        while not self._over.wait(EVERY_S):
            try:
                self.tick()
            except Exception as exc:  # the next look may do better
                log.warning("reminders_not_checked", error=type(exc).__name__)
