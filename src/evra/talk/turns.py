"""Whose turn it is: when the owner has finished speaking (Talk design §5.2).

Pure code with no clock. Times are seconds on one clock the caller owns, and `at` is when the
speech itself started or ended. A transcript comes later than its speech, in the same order.
"""

from __future__ import annotations

import re
from collections import deque
from typing import Final

FINISHED_S: Final = 0.7
UNFINISHED_S: Final = 1.6

_TRAILING_OFF: Final = (",", "-", "\u2013", "\u2014", "...", "\u2026")
_JOINING: Final = frozenset(
    "and but or so because if when that which with to of for the a an my your in on at is are am "  # noqa: SIM905
    "was like then um umm uh uhm er erm hmm well".split()
)
_FILLER_PHRASES: Final = (["you", "know"], ["i", "mean"])
# Whole sentences that end in one of those all the same. Only what is clearly finished is here: to
# answer 0.9 s late is better than to cut the owner off.
_LEAD: Final = r"(?:(?:yes|yeah|yep|no|okay|ok|right|sure|oh),?\ )?"
_WHOLE: Final = re.compile(
    _LEAD
    + r"""(?:
      i\ (?:don't\ )?(?:think|hope|guess|believe|suppose)\ so[.!]
    | (?:please\ |just\ |let's\ )?do\ that[.!]
    | i(?:'d)?\ (?:really\ )?(?:like|love)\ that[.!]
    | what(?:'s|\ is|\ are|\ was|\ were)\ (?:it|this|that|these|those|they)\ (?:for|like)\?
    | (?:can|could|will|would|did)\ you\ (?:please\ )?(?:turn|switch)\ (?:it|this|that|them)\ on\?
    | (?:yes|yeah|yep),\ i\ am[.!]
    | (?:i'll|we'll|let's)\ do\ (?:it|this|that)\ then[.!]
    | do\ you\ know(?:\ what\ i\ mean)?\?
    )""",
    re.VERBOSE,
)
_SENTENCE_END: Final = re.compile(r"[.!?]\s+")
_MARKS: Final = ".,;:!?\"'\u201d\u2019)]"
_TAIL: Final = 80  # characters: more than the last two words, or a sentence in _WHOLE, need


def sounds_unfinished(text: str) -> bool:
    """Whether `text` stops as if more is coming. The recogniser often ends a stretch with a full
    stop at a mere pause, so the last words count with or without one, but for a few short
    sentences that are whole."""
    tail = text.rstrip()[-_TAIL:]
    if tail.rstrip("\"'\u201d\u2019)] ").endswith(_TRAILING_OFF):
        return True
    sentence = _SENTENCE_END.split(tail.lower().replace("\u2019", "'"))[-1]
    if _WHOLE.fullmatch(sentence):
        return False
    words = [word.strip(_MARKS) for word in tail.lower().split()[-2:]]
    return bool(words) and (words[-1] in _JOINING or words in _FILLER_PHRASES)


class TurnTaker:
    """The owner's turn as it is said: its words, and when it is over."""

    def __init__(self, limit: int = 8000) -> None:
        self._limit = limit
        self._parts: list[str] = []
        self._speaking = False
        self._due: deque[float] = deque()  # when each stretch still without words ended
        self._ended_at = 0.0  # when the latest speech that had words ended

    @property
    def text(self) -> str:
        return " ".join(self._parts)

    def speech_started(self, at: float) -> None:
        self._speaking = True

    def speech_ended(self, at: float) -> None:
        self._speaking = False
        self._due.append(at)

    def words(self, text: str) -> None:
        """The transcript of the oldest ended stretch; "" when it had no words."""
        at = self._due.popleft()
        if text := text.strip():
            self._parts.append(text)
            self._ended_at = at

    def ready_at(self) -> float | None:
        """When the turn is over if nothing more happens; None while that cannot be told. A full
        turn is over at once, even if the owner is still talking."""
        text = self.text
        if not text:
            return None
        if len(text) >= self._limit:
            return self._ended_at
        if self._speaking or self._due:
            return None
        return self._ended_at + (UNFINISHED_S if sounds_unfinished(text) else FINISHED_S)

    def take(self) -> str:
        """The turn's words, and a new turn. Stretches still without words belong to the new one."""
        text = self.text
        self._parts = []
        return text

    def put_back(self, text: str) -> None:
        """The words of a dropped answer lead the turn."""
        if text := text.strip():
            self._parts.insert(0, text)
