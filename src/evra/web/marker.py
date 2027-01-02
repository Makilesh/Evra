"""`[web]` alone: how the model asks for a search in place of an answer. In a talk in My meetings,
`[look]` and the question in full, for a lookup there. Logs nothing."""

from __future__ import annotations

import re
from typing import Final

MARK: Final = "[web]"
LOOK: Final = "[look]"
_WRAPPED: Final = " \t\r\n`*"


class Opening:
    """A streamed answer with the mark taken out. Its start is held back until it is known not to
    be the mark, which asks for a search (`asked`); further on, the mark is dropped
    (`marked`). With `question` the mark asks wherever it comes, and `rest` is what follows it."""

    def __init__(self, mark: str = MARK, *, question: bool = False) -> None:
        self._mark, self._longest = mark, len(mark) + 1  # with the character after it
        # not a link, "[web](https://...)"
        self._pattern = re.compile(rf"\s*{re.escape(mark)}(?!\()", re.IGNORECASE)
        if question:  # also "[look: the question]"
            self._pattern = re.compile(rf"\s*{re.escape(mark[:-1])}(?:\]|[:\s])", re.IGNORECASE)
        self._question = question
        self.rest = ""
        self.asked = self.marked = False
        self._held = ""
        self._open = False  # some of the answer was let through

    def feed(self, text: str) -> str:
        """What of it can be shown. Nothing once a search was asked for."""
        if self.asked:
            self.rest += text
            return ""
        self._held += text
        if self._question and (found := self._pattern.search(self._held)):
            self.asked = self.marked = True
            shown, self.rest = self._held[: found.start()], self._held[found.end() :]
            return shown if self._open or shown.strip(_WRAPPED) else ""
        if not self._open:
            start = self._held.lstrip(_WRAPPED).lower()
            if len(start) < self._longest and self._mark.startswith(start):
                return ""  # it may still become the mark, or a link
            if self._pattern.match(start):
                self.asked = self.marked = True
                return ""
        tail = self._held.rfind("[")
        held = self._held[tail:].lower()
        waits = tail >= 0 and len(held) < self._longest and self._mark.startswith(held)
        keep = tail if waits else len(self._held)
        shown, self._held = self._held[:keep], self._held[keep:]
        self._open = self._open or bool(shown)
        return self._without(shown)

    def end(self) -> str:
        """What was still held when the answer ended."""
        if not self._open and self._held.strip(_WRAPPED).lower() == self._mark:
            self.asked = self.marked = True
        if self.asked:
            return ""
        return self._without(self._held)

    def _without(self, text: str) -> str:
        kept, dropped = self._pattern.subn("", text)
        self.marked = self.marked or dropped > 0
        return kept
