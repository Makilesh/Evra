"""Date words the owner uses ("last week", "since Monday", "Nov 13"), read by code into a range
of local days (spec §5.5). The plan call (A14) only copies the owner's words; a phrase this module
doesn't know gives no range, never a wrong one. Weeks start on Monday."""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta

_LEADING = re.compile(r"^(in|during|from|over|for|on)\s+")
_POSSESSIVE = re.compile(r"(\w)['\u2019]s\b")  # "last week's", also with a curly apostrophe
_TRAILING = re.compile(r"[?!.,;:]+$")
# Rolling spans ending today: "the past week" is the last seven days, "last week" the calendar week.
_ROLLING = {
    "past week": 7,
    "the past week": 7,
    "this past week": 7,
    "the last week": 7,
    "past month": 30,
    "the past month": 30,
    "the last month": 30,
}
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
_NUMBERS = {
    word: n
    for n, word in enumerate(
        ("one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"), start=1
    )
}
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_SPAN = re.compile(r"^(?:the )?(?:last|past) (\w+) (day|days|week|weeks)$")
_MONTH_DAY = re.compile(rf"^({_MONTH})\.? {_DAY}$")
_DAY_MONTH = re.compile(rf"^{_DAY} ({_MONTH})\.?$")
_ISO = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
MAX_SPAN = 90


@dataclass(frozen=True)
class DateRange:
    start: date  # inclusive
    end: date  # inclusive


def week_of(day: date) -> DateRange:
    monday = day - timedelta(days=day.weekday())
    return DateRange(monday, monday + timedelta(days=6))


def _month(year: int, month: int) -> DateRange:
    return DateRange(date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1]))


def _before_today(today: date, weekday: int) -> date:
    """The most recent such weekday before today, never today."""
    back = (today.weekday() - weekday) % 7 or 7
    return today - timedelta(days=back)


def _one_day(year: int, month: int, day: int, today: date) -> DateRange | None:
    try:
        found = date(year, month, day)
    except ValueError:
        return None
    if found > today:
        try:
            found = date(year - 1, month, day)
        except ValueError:
            return None
    return DateRange(found, found)


def _count(word: str) -> int | None:
    n = int(word) if word.isdecimal() else _NUMBERS.get(word)  # isdigit() takes "²", int() not
    return n if n is not None and 1 <= n <= MAX_SPAN else None


def resolve_range(phrase: str, now: datetime) -> DateRange | None:
    """The owner's date words as a range of days, or None for words this doesn't read. Case,
    spacing, a final "?" or ".", a possessive "'s" and a leading "in", "during", "from", "over",
    "for" or "on" don't matter."""
    text = " ".join(phrase.lower().split())
    text = _LEADING.sub("", _POSSESSIVE.sub(r"\1", _TRAILING.sub("", text)))
    today = now.date()
    if text in _ROLLING:
        return DateRange(today - timedelta(days=_ROLLING[text] - 1), today)
    if text == "earlier this week":
        monday = week_of(today).start
        return DateRange(monday, today - timedelta(days=1)) if today > monday else None
    if text in ("today", "yesterday"):
        day = today if text == "today" else today - timedelta(days=1)
        return DateRange(day, day)
    if text in ("this week", "last week"):
        week = week_of(today)
        if text == "this week":
            return week
        return DateRange(week.start - timedelta(days=7), week.start - timedelta(days=1))
    if text == "this month":
        return _month(today.year, today.month)
    if text == "last month":
        first = date(today.year, today.month, 1) - timedelta(days=1)
        return _month(first.year, first.month)
    month = _MONTHS.get(text.rstrip("."))
    if month is not None:
        return _month(today.year - (month > today.month), month)
    words = text.split(" ")
    if len(words) == 2 and words[0] == "this" and words[1] in _WEEKDAYS:
        day = week_of(today).start + timedelta(days=_WEEKDAYS.index(words[1]))
        return DateRange(day, day)
    if len(words) == 2 and words[0] == "since" and words[1] in _WEEKDAYS:
        return DateRange(_before_today(today, _WEEKDAYS.index(words[1])), today)
    if len(words) == 2 and words[0] in ("on", "last") and words[1] in _WEEKDAYS:
        day = _before_today(today, _WEEKDAYS.index(words[1]))
        return DateRange(day, day)
    if text in _WEEKDAYS:
        day = _before_today(today, _WEEKDAYS.index(text))
        return DateRange(day, day)
    span = _SPAN.match(text)
    if span:
        n = _count(span.group(1))
        if n is None:
            return None
        length = n * 7 if span.group(2).startswith("week") else n
        return DateRange(today - timedelta(days=length - 1), today)
    month_day = _MONTH_DAY.match(text)
    if month_day:
        return _one_day(today.year, _MONTHS[month_day.group(1)], int(month_day.group(2)), today)
    day_month = _DAY_MONTH.match(text)
    if day_month:
        return _one_day(today.year, _MONTHS[day_month.group(2)], int(day_month.group(1)), today)
    iso = _ISO.match(text)
    if iso:
        try:
            day = date(int(iso.group(1)), int(iso.group(2)), int(iso.group(3)))
        except ValueError:
            return None
        return DateRange(day, day)
    return None
