"""One question or brief at a time (BUILD.md §8.3): the slot asking and the prep brief share, and
the one a note job waits for before its first model call. Its own module, since all three
services use it and the meeting service can't import asking's."""

from __future__ import annotations

import threading


class JobSlot:
    """One question or brief at a time (BUILD.md §8.3). A job takes the slot before its thread
    starts and gives it back once its result is stored; while the slot is taken, or once the app
    is closing, the next job is refused as "busy". A note job takes nothing: it waits for the slot
    to be free (`wait_free`), and no question or brief starts while a note is being written."""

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

    def wait_free(self, timeout: float) -> bool:
        """Wait up to `timeout` seconds until no question or brief holds the slot, or the app is
        closing: True then, False when the time ran out. Waiting takes nothing."""
        with self._lock:
            return self._free.wait_for(lambda: not self._taken or self._closing, timeout)

    def close(self) -> None:
        """The app is closing: no job starts from now on, and no one waits for one."""
        with self._lock:
            self._closing = True
            self._free.notify_all()
