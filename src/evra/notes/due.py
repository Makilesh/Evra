"""A promise's due date, read as a date by code from the owner's own words ("by Friday", "next
week") against the day of the meeting it came from. A phrase this module doesn't know gives None,
never a wrong date; it never raises. Weeks start on Monday."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

_WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
_MONTHS = {
    name: number
    for number, names in enumerate(
        (
            ("january", "jan"),
            ("february", "feb"),
            ("march", "mar"),
            ("april", "apr"),
            ("may",),
            ("june", "jun"),
            ("july", "jul"),
            ("august", "aug"),
            ("september", "sep", "sept"),
            ("october", "oct"),
            ("november", "nov"),
            ("december", "dec"),
        ),
        start=1,
    )
    for name in names
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_MONTH_DAY = re.compile(rf"^({_MONTH})\.? {_DAY}$")
_DAY_MONTH = re.compile(rf"^{_DAY}(?: of)? ({_MONTH})\.?$")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
# filler dropped before the phrase is read; longer phrases first so "end of day" goes whole
_FILLER = re.compile(
    r"\b(?:no later than|close of business|end of day|by|before|on|until|till|due|the|eod|cob"
    r"|morning|afternoon|evening|noon|night)\b"
)
_WEEKDAY_ALIASES = {name[:3]: name for name in _WEEKDAYS}
_WEEKDAY_ALIASES.update({name: name for name in _WEEKDAYS})
_NEXT_WEEKDAY = re.compile(r"^next (\w+)$")
_WEEKDAY_NEXT_WEEK = re.compile(r"^(\w+) next week$")
_THIS_WEEKDAY = re.compile(r"^this (\w+)$")


def _weekday(word: str) -> int | None:
    name = _WEEKDAY_ALIASES.get(word)
    return None if name is None else _WEEKDAYS.index(name)


def _month_day(month: int, day: int, today: date) -> date | None:
    """The first such date on or after today (this year, else the next)."""
    for year in (today.year, today.year + 1):
        try:
            found = date(year, month, day)
        except ValueError:
            continue
        if found >= today:
            return found
    return None


def _read(text: str, day: date) -> date | None:
    if text in ("today", "tonight"):
        return day
    if text == "tomorrow":
        return day + timedelta(days=1)
    monday = day - timedelta(days=day.weekday())
    if text == "next week":
        return monday + timedelta(days=7 + 4)
    if text in ("end of week", "this week"):
        return day + timedelta(days=(4 - day.weekday()) % 7)
    if text in ("end of month", "this month"):
        return day.replace(day=calendar.monthrange(day.year, day.month)[1])
    plain = _weekday(text)
    if plain is None and (m := _THIS_WEEKDAY.match(text)):
        plain = _weekday(m.group(1))
    if plain is not None:
        return day + timedelta(days=(plain - day.weekday()) % 7 or 7)
    for pattern in (_NEXT_WEEKDAY, _WEEKDAY_NEXT_WEEK):
        if (m := pattern.match(text)) and (named := _weekday(m.group(1))) is not None:
            return monday + timedelta(days=7 + named)
    if m := _MONTH_DAY.match(text):
        return _month_day(_MONTHS[m.group(1)], int(m.group(2)), day)
    if m := _DAY_MONTH.match(text):
        return _month_day(_MONTHS[m.group(2)], int(m.group(1)), day)
    if (m := _ISO.match(text)) and all(g.isdecimal() for g in m.groups()):
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    return None


def resolve_due(phrase: str | None, meeting_day: date) -> date | None:
    """The date a due phrase names, said on meeting_day; None when it names none."""
    if not phrase:
        return None
    text = " ".join(_FILLER.sub(" ", phrase.lower()).split())
    try:
        return _read(text, meeting_day)
    except (ValueError, OverflowError):
        return None
