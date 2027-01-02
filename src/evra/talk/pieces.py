"""A streamed reply, cut into the pieces that are spoken one after another (Talk design §5.2).

The first piece is a clause, so that sound starts early, and the rest are whole sentences. A cut
is made only once the next word has begun, so the pieces do not depend on how the reply was
streamed. The text is never changed: cleaning it for the voice comes after.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Final, Literal

FIRST_MIN: Final = 8  # characters in the first piece, before a mark may end it
LONGEST: Final = 200  # a longer sentence is cut at a comma, or at a space

_STOPS: Final = ".!?\u2026"
_CLAUSE: Final = ",;:"
_DASHES: Final = "-\u2013\u2014"
_EM_DASH: Final = "\u2014"
_CLOSERS: Final = "\"'\u201d\u2019\u00bb)]}*_`"
_OPENERS: Final = "\"'\u201c\u2018\u00ab([{*_`#"
_ABBREVIATIONS: Final = frozenset("dr mr mrs ms prof sr jr st vs cf approx".split())  # noqa: SIM905
_MONTHS: Final = frozenset(
    "jan feb mar apr jun jul aug sep sept oct nov dec".split()  # noqa: SIM905
)
_NUMBERED: Final = frozenset("no fig figs p pp vol".split())  # noqa: SIM905
_DAYS: Final = re.compile(
    r"(?:Mon|Tue|Tues|Wed|Wednes|Thu|Thur|Thurs|Fri|Sat|Satur|Sun)(?:day)?"
    r"|Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    r"|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?"
)
_MONEY: Final = "$\u20ac\u00a3"
_DOTTED: Final = re.compile(r"(?:[A-Za-z]\.)+[A-Za-z]")  # e.g, i.e, U.S
_INITIAL: Final = re.compile(r"[A-HJ-Z]")  # not "I", which ends many a sentence
_WORD_LOOKED_AT: Final = 12
# What may follow a mark and show that it ends nothing: "Jan. 5", "etc. and", "Mon - Fri"
Follows = Literal["", "digit", "digit or lower", "lower", "capital", "amount"]


def _goes_on(follows: Follows, char: str) -> bool:
    match follows:
        case "digit":
            return char.isdigit()
        case "digit or lower":
            return char.isdigit() or char.islower()
        case "lower":
            return char.islower()
        case "capital":
            return char.isupper()
        case "amount":
            return char.isdigit() or char in _MONEY
        case _:
            return False


@dataclass(frozen=True)
class Piece:
    text: str
    start: int  # where it begins and ends in the reply's full text
    end: int


class Pieces:
    """One reply. Positions below are in the full text; `_held` begins at `_start`."""

    def __init__(self) -> None:
        self._held: list[str] = []  # the characters not yet in a piece
        self._start = 0
        self._first = True
        self._begin: int | None = None  # the held text's first character that is not a space
        self._last = ""  # the character before this one
        self._end = 0  # just after the latest character that is not a space
        self._word = 0  # where the latest word begins
        self._line_word: int | None = None  # where the latest line's first word begins
        self._mark = ""  # a cut waiting for the next word: "stop", "clause", "dash" or "line"
        self._unless: Follows = ""  # no cut there when this follows
        self._ended = False  # the word before the latest ended a sentence, or with ":" or ";"
        self._ends = False  # the text so far does
        self._item = 0  # the latest number of a list within a line
        self._cut = 0  # where that cut would be
        self._dash = 0  # just after an em dash, which needs no space before the next word
        self._comma: int | None = None  # where a long sentence can be cut, best
        self._space: int | None = None  # and next best

    def feed(self, text: str) -> list[Piece]:
        out: list[Piece] = []
        for char in text:
            self._read(char, out)
        return out

    def end(self) -> list[Piece]:
        """What is left, once the reply has ended."""
        out: list[Piece] = []
        if self._begin is not None:  # not for spaces alone
            self._take(self._start + len(self._held), out)
        return out

    def flush(self) -> list[Piece]:
        """What is held, as the reply pauses after a whole sentence. What follows begins anew,
        with a clause, so that its sound starts early too."""
        out = self.end()
        self._mark, self._first = "", True
        return out

    def _read(self, char: str, out: list[Piece]) -> None:
        at = self._start + len(self._held)
        self._held.append(char)
        last, self._last = self._last, char
        if char.isspace():
            if char == "\n":
                if self._begin is not None:
                    self._mark, self._cut = "line", self._end
                self._line_word = None
            return
        gap = not last or last.isspace()
        if self._mark:
            self._settle(char, at, gap, out)
        if gap:
            # A long sentence may be cut after the word before.
            fits = self._space is None or self._end - self._begin_or(at) <= LONGEST
            if self._end > self._start and fits:
                self._space = self._end
            self._word, self._ended = at, self._ends
            if self._line_word is None:
                self._line_word = at
        if self._begin is None:
            self._begin = at
        self._end = at + 1
        while at + 1 - self._begin_or(at) > LONGEST:
            fallback = self._comma if self._comma is not None else self._space
            if fallback is None:
                break
            self._take(fallback, out)
        self._note_mark(char, at, last, gap)

    def _begin_or(self, at: int) -> int:
        return at if self._begin is None else self._begin

    def _settle(self, char: str, at: int, gap: bool, out: list[Piece]) -> None:
        """The waiting cut, now that `char` follows it."""
        if not gap:
            if char in _CLOSERS:
                self._cut = at + 1
                return
            if self._mark == "dash" and self._dash and char not in _DASHES:
                self._cut = self._dash
            else:
                if char not in _STOPS + _CLAUSE + _DASHES:
                    self._mark = ""  # 3.5, 10:30, v2.0
                return
        mark, self._mark = self._mark, ""
        if mark != "line" and _goes_on(self._unless, char):
            self._ends = False
            return
        long_enough = self._cut - self._begin_or(at) >= FIRST_MIN
        if mark == "line" or (long_enough if self._first else mark == "stop"):
            self._take(self._cut, out)
        elif not self._first and long_enough and self._cut - self._begin_or(at) <= LONGEST:
            self._comma = self._cut

    def _note_mark(self, char: str, at: int, last: str, gap: bool) -> None:
        """Whether a cut could follow `char`."""
        mark = ""
        unless: Follows = ""
        if char not in _CLOSERS:
            self._ends = False
        if char in _STOPS:
            if char == "\u2026" or (char == "." and last and last in ".\u2026"):
                self._mark = ""  # trailing off is not an end
                return
            if not (char == "." and self._abbreviation(at)):
                mark, self._ends = "stop", True
                unless = self._may_follow(at) if char == "." else ""
        elif char in _CLAUSE:
            mark, self._ends = "clause", char != ","
        elif char == _EM_DASH or (char in _DASHES and (gap or last == "-")):
            if at != self._line_word:  # at the start of a line it marks a list
                mark = "dash"
                unless = self._range(at) if gap and char != _EM_DASH else ""
        if mark:
            self._mark, self._cut, self._unless = mark, at + 1, unless
            self._dash = at + 1 if char == _EM_DASH else 0

    def _abbreviation(self, at: int) -> bool:
        """Whether the dot at `at` belongs to its word: "Dr.", "U.S.", "J.", or a list's "1."."""
        word = self._word_before(at)
        if word.lower() in _ABBREVIATIONS or _DOTTED.fullmatch(word) or _INITIAL.fullmatch(word):
            return True
        if not (word.isdecimal() and len(word) <= 3):
            return False
        if self._word == self._line_word or self._ended or int(word) == self._item + 1 > 1:
            self._item = int(word)
            return True
        return False

    def _word_before(self, at: int) -> str:
        """The word that ends at `at`; "" for a long one."""
        if at - self._word > _WORD_LOOKED_AT:
            return ""
        word = "".join(self._held[max(self._word - self._start, 0) : at - self._start])
        return word.lstrip(_OPENERS)

    def _may_follow(self, at: int) -> Follows:
        """What shows that the dot at `at` belongs to its word after all."""
        word = self._word_before(at).lower()
        if word in _NUMBERED:
            return "digit"
        if word in _MONTHS:
            return "digit or lower"
        return "lower" if word == "etc" else ""

    def _range(self, at: int) -> Follows:
        """What shows that the dash at `at`, a space before it, stands for "to"."""
        words = "".join(self._held[max(0, at - self._start - 2 * _WORD_LOOKED_AT) : -1]).split()
        word = words[-1].strip(_OPENERS + _CLOSERS) if words else ""
        if _DAYS.fullmatch(word):
            return "capital"
        return "amount" if word.lstrip(_MONEY)[:1].isdecimal() else ""

    def _take(self, cut: int, out: list[Piece]) -> None:
        size = cut - self._start
        out.append(Piece("".join(self._held[:size]), self._start, cut))
        del self._held[:size]
        self._start = cut
        self._first = False
        self._comma = None
        if self._space is not None and self._space <= cut:
            self._space = None
        self._begin = next((cut + i for i, c in enumerate(self._held) if not c.isspace()), None)
