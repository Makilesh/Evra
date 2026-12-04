"""One question or assistant reply at a time (BUILD.md §8.3): the slot asking and the Assistant
share, and the one a note job waits for before its first model call. Its own module, since all
three services use it and the meeting service can't import asking's."""

from __future__ import annotations

import threading
import time
from typing import Literal

import structlog

log = structlog.get_logger(__name__)

# Why a wait for the slot ended: no question or reply holds it, the app is closing (no job runs
# from then on), or one still held it when the time ran out.
WaitEnd = Literal["free", "closing", "timeout"]


class JobSlot:
    """One question or assistant reply at a time (BUILD.md §8.3). A job takes the slot before its
    thread starts and gives it back once its result is stored; while the slot is taken, or once
    the app is closing, the next job is refused as "busy". A note job takes nothing: it waits for
    the slot to be free (`wait_free`), and no question or reply starts while a note is written."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._free = threading.Condition(self._lock)
        self._taken = False
        self._closing = False

    def take(self) -> bool:
        with self._lock:
            if self._taken or self._closing:
                return False
            self._taken = True
            return True

    def release(self) -> None:
        with self._lock:
            self._taken = False
            self._free.notify_all()

    def busy(self) -> bool:
        with self._lock:
            return self._taken or self._closing

    def wait_free(self, timeout: float) -> WaitEnd:
        """Wait up to `timeout` seconds until no question or reply holds the slot, and say why the
        wait ended (`WaitEnd`). Waiting takes nothing; a wait that had to wait is logged."""
        started = time.monotonic()
        with self._lock:
            waited = self._taken and not self._closing
            self._free.wait_for(lambda: not self._taken or self._closing, timeout)
            end: WaitEnd = "closing" if self._closing else "timeout" if self._taken else "free"
        if waited:
            seconds = round(time.monotonic() - started, 1)
            if end == "timeout":
                log.warning("job_slot_wait_gave_up", seconds=seconds)
            else:
                log.info("job_slot_waited", end=end, seconds=seconds)
        return end

    def close(self) -> None:
        """The app is closing: no job starts from now on, and no one waits for one."""
        with self._lock:
            self._closing = True
            self._free.notify_all()
