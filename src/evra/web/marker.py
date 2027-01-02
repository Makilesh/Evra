"""`[web]` alone: how the model asks for a search in place of an answer. Logs nothing."""

from __future__ import annotations

import re
from typing import Final

MARK: Final = "[web]"
_MARK = re.compile(r"\s*\[web\](?!\()", re.IGNORECASE)  # not a link, "[web](https://...)"
_WRAPPED: Final = " \t\r\n`*"
_LONGEST: Final = len(MARK) + 1  # with the character after it


class Opening:
    """A streamed answer with the mark taken out. Its start is held back until it is known not to
    be the mark, which asks for a search (`asked`); further on, the mark is dropped (`marked`)."""

    def __init__(self) -> None:
        self.asked = self.marked = False
        self._held = ""
        self._open = False  # some of the answer was let through

    def feed(self, text: str) -> str:
        """What of it can be shown. Nothing once a search was asked for."""
        if self.asked:
            return ""
        self._held += text
        if not self._open:
            start = self._held.lstrip(_WRAPPED).lower()
            if len(start) < _LONGEST and MARK.startswith(start):
                return ""  # it may still become the mark, or a link
            if _MARK.match(start):
                self.asked = self.marked = True
                return ""
        tail = self._held.rfind("[")
        held = self._held[tail:].lower()
        waits = tail >= 0 and len(held) < _LONGEST and MARK.startswith(held)
        keep = tail if waits else len(self._held)
        shown, self._held = self._held[:keep], self._held[keep:]
        self._open = self._open or bool(shown)
        return self._without(shown)

    def end(self) -> str:
        """What was still held when the answer ended."""
        if not self._open and self._held.strip(_WRAPPED).lower() == MARK:
            self.asked = self.marked = True
        if self.asked:
            return ""
        return self._without(self._held)

    def _without(self, text: str) -> str:
        kept, dropped = _MARK.subn("", text)
        self.marked = self.marked or dropped > 0
        return kept
