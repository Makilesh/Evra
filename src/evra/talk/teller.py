"""Tells the window what happens in a talk, on a thread of its own: a window that takes its time, or
never answers, holds up neither what is stored nor the end of the talk.

Everything is told in order. While the window is behind, only what is newest is kept of what the
next one replaces: levels, views of an answer still being given, and "the chats changed"."""

from __future__ import annotations

import threading
from collections.abc import Callable, Mapping
from typing import Any, Final

import structlog

log = structlog.get_logger(__name__)

WAITING: Final = 200  # events at most; past that the oldest go, and the window reads the chat


class Teller:
    def __init__(self, emit: Callable[[str, Mapping[str, Any]], object]) -> None:
        self._emit = emit
        self._lock = threading.Lock()  # guards the two below, for moments
        self._waiting: list[tuple[str, Mapping[str, Any]]] = []
        self._telling = False  # its thread runs, while there is something to tell

    def __call__(self, name: str, payload: Mapping[str, Any]) -> None:
        replaced = _replaces(name, payload)
        with self._lock:
            if replaced is not None:
                self._waiting = [
                    event for event in self._waiting if _replaced_by(*event) != replaced
                ]
            self._waiting.append((name, payload))
            if len(self._waiting) > WAITING:
                del self._waiting[0]
            if self._telling:
                return
            self._telling = True
        threading.Thread(target=self._run, name="talk-teller", daemon=True).start()

    def _run(self) -> None:
        while True:
            with self._lock:
                if not self._waiting:
                    self._telling = False
                    return
                name, payload = self._waiting.pop(0)
            try:
                self._emit(name, payload)
            except Exception as exc:
                log.warning("talk_not_told", event_name=name, error=type(exc).__name__)


def _replaces(name: str, payload: Mapping[str, Any]) -> str | None:
    """What this one makes out of date among those that wait."""
    if name == "assistant.updated":
        return str(payload["message"]["id"])
    return name if name in ("talk.level", "chats.changed") else None


def _replaced_by(name: str, payload: Mapping[str, Any]) -> str | None:
    if name == "assistant.updated" and payload["message"]["state"] != "streaming":
        return None  # the answer as it stays
    return _replaces(name, payload)
