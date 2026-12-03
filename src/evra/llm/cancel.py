"""Stop for one reply (the Assistant). Its calls run one at a time on the reply thread, and any
other thread may stop them: the owner's Stop, a recording that starts, a question asked during
the title call. A set Cancel shuts down and closes the socket of the call in progress
(`evra.llm.stream`), so its blocked read returns at once (DECISIONS "The Assistant spike", Q3),
and every call after it raises LlmCancelled before it sends anything."""

from __future__ import annotations

import threading
from collections.abc import Callable


class Cancel:
    """Stop for one reply. set() from any thread ends the call in progress (its socket is shut) and
    every call after it, before it starts."""

    def __init__(self) -> None:
        # One lock holds the reason and the closer, so set() and attach() never miss each other,
        # and a closer never runs once detach() has returned: its call may then close its socket.
        self._lock = threading.Lock()
        self._reason: str | None = None
        self._closer: Callable[[], None] | None = None

    def set(self, reason: str = "stopped") -> None:
        """Stop for `reason`. The first reason stays; a second set() changes nothing."""
        with self._lock:
            if self._reason is not None:
                return
            self._reason = reason
            if self._closer is not None:
                self._closer()

    def is_set(self) -> bool:
        with self._lock:
            return self._reason is not None

    @property
    def reason(self) -> str | None:
        """None until set."""
        with self._lock:
            return self._reason

    def attach(self, closer: Callable[[], None]) -> None:
        """The call now in progress: set() runs `closer` to end it, and so does attach() at once
        when already set. A closer is quick, never raises and never calls back into this Cancel."""
        with self._lock:
            self._closer = closer
            if self._reason is not None:
                closer()

    def detach(self) -> None:
        """The call is over: set() no longer touches it."""
        with self._lock:
            self._closer = None
