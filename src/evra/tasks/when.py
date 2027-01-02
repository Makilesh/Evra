"""When something must be done, or reminded of, worked out by code from the owner's own words and
the moment they said them (chat tasks design §6). A phrase it can't read whole gives None, and the
owner is asked: never a guess. Days are read by `notes.due`; this adds clock times, parts of the
day and "in two hours". Moments are epoch milliseconds, so a clock change moves none of them."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Final, Literal

from evra.notes.due import resolve_due

MORNING: Final = time(9)  # a reminder's time of day when none was said (a setting)
LATER_TODAY: Final = time(16)  # for today, once MORNING has passed
HOUR: Final = timedelta(hours=1)
_PARTS = {"morning": None, "afternoon": time(14), "evening": time(18)}  # morning: the setting
_PART_ENDS = {"morning": MORNING, "afternoon": time(17), "evening": time(22)}
_WAKING = (time(7), time(22))  # "at 3" is an hour between these, "at 8" the next of the two

Part = Literal["morning", "afternoon", "evening"]

_COUNTED = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty"
)
_NUMBERS = {word: n for n, word in enumerate(_COUNTED.split(), start=1)}
_NUMBERS |= {"thirty": 30, "forty": 40, "fifty": 50}
_TENS = re.compile(r"\b(20|30|40|50)[ -]([1-9])\b(?! ?(?:am|pm|:))")
_WORDS = re.compile(rf"\b(?:{'|'.join(_NUMBERS)})\b")
_COUNT = r"(\d+|an?|a couple of|half an?)"
_SPAN = re.compile(
    rf"^(?:in |within )?{_COUNT}( and a half)? (minute|min|hour|hr|day|week)s?( and a half)?"
    r"(?: from now| time)?$"
)
_MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
_NOT_A_DATE = rf"(?![\d/.-])(?! ?(?:st|nd|rd|th)\b)(?! (?:of )?(?:{_MONTHS}))"
_TO_PAST = re.compile(  # "3 to 4" is a stretch of time, "20 to 4" a clock time
    r"\b(half|quarter|5|10|20|25|\d{1,2}(?= minutes))(?: minutes)? (past|to) (\d{1,2})"
    r"(?: ?(am|pm))?\b"
)
_AT = "(?:at|around|about|roughly|by|before|until|till)"
_CLOCKS = (
    re.compile(r"\b(\d{1,2})(?:[:. ](\d{2}))? ?(am|pm)\b"),
    re.compile(r"\b(\d{1,2}):(\d{2})\b()"),
    re.compile(r"\b(\d{1,2})() oclock\b()"),
    re.compile(r"\bat (\d{1,2})\.(\d{2})\b(?![\d/.-])()"),
    re.compile(rf"(?:^|\b{_AT} )(\d{{1,2}})(?: (\d{{2}}))?\b{_NOT_A_DATE}()"),
)
_LOOSE = re.compile(r"\b(?:at|around|about|roughly|exactly|sharp|please|again|sometime|later)\b")
_LATEST = re.compile(r"\b(?:by|before|on|until|till|due|the|no than|in|for)\b")
_PART = re.compile(r"\b(?:in the |this )?(morning|afternoon|evening|night)\b")
_DAY_END = re.compile(r"\b(?:end of (?:day|play|business)|close of business|eod|cob)\b")
_LEFT_OPEN = re.compile(r"\b(?:before|after)$")  # "the night before": before what?
_DAY_OF_MONTH = re.compile(r"^(\d{1,2})(?:st|nd|rd|th)$")


@dataclass(frozen=True)
class When:
    day: date
    at_ms: int | None = None  # the moment, when a clock time or "in two hours" was said
    part: Part | None = None
    repeats: bool = False  # "every Monday": only the next one is read
    any_day: bool = False  # no day was named: the next one that fits


def local(ms: int, tz: tzinfo | None = None) -> datetime:
    """The wall clock at a moment (the PC's own zone by default)."""
    return datetime.fromtimestamp(ms / 1000, tz).replace(tzinfo=None)


def moment(wall: datetime, tz: tzinfo | None = None) -> int:
    return round(wall.replace(tzinfo=tz).timestamp() * 1000)


def read_iso(text: str) -> date | None:
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def _plain(phrase: str) -> str:
    text = phrase.lower().replace("\u2019", "'").replace("o'clock", " oclock").strip(" .,!?")
    text = re.sub(r"\b([ap])\.? ?m\b\.?", r"\1m", text)
    text = re.sub(r"\bmid-?day\b|\bnoon\b|\blunch ?time\b", "12:00", text)
    text = re.sub(r"\btonight\b", "today evening", text)
    text = re.sub(r"\bthis (morning|afternoon|evening)\b", r"today \1", text)
    text = re.sub(r"\bfirst thing\b(?: in the morning)?", "morning", text)
    text = _WORDS.sub(lambda m: str(_NUMBERS[m.group()]), text)
    text = _TENS.sub(lambda m: str(int(m.group(1)) + int(m.group(2))), text)
    text = re.sub(r"\b(?:the )?day after tomorrow\b", "in 2 days", text)
    return " ".join(text.replace(",", " ").split())


def _span(text: str) -> timedelta | None:
    """ "in two hours", "in an hour and a half", "half an hour", "in 3 days"."""
    found = _SPAN.match(text)
    if found is None:
        return None
    count, before, unit, after = found.groups()
    number = {"a": 1.0, "an": 1.0, "a couple of": 2.0, "half a": 0.5, "half an": 0.5}.get(count)
    number = float(count) if number is None else number
    if before or after:
        number += 0.5
    step = {"min": "minutes", "hou": "hours", "hr": "hours", "day": "days", "wee": "weeks"}
    return timedelta(**{step[unit[:3]]: number})


def _clock(text: str) -> tuple[int, int, str, str] | None:
    """(hour, minute, "am"/"pm"/"24"/"", the text without it) of the one clock time in it."""
    if m := _TO_PAST.search(text):
        minutes = {"half": 30, "quarter": 15}.get(m.group(1)) or int(m.group(1))
        hour = int(m.group(3))
        if m.group(2) == "to":
            hour, minutes = (hour - 1) or 12, 60 - minutes
        found = (hour, minutes, m.group(4) or "")
    else:
        m = next((hit for pattern in _CLOCKS if (hit := pattern.search(text))), None)
        if m is None:
            return None
        found = (int(m.group(1)), int(m.group(2) or 0), m.group(3) or "")
        if not found[2] and (m.group(1).startswith("0") or not 1 <= found[0] <= 12):
            found = (*found[:2], "24")
    hour, minutes, half = found
    if not (0 <= minutes < 60 and hour < 24) or (half in ("am", "pm") and not 1 <= hour <= 12):
        return None
    return hour, minutes, half, f"{text[: m.start()]} {text[m.end() :]}"


def _hours(hour: int, minute: int, half: str, part: Part | None) -> list[time]:
    """The times of day a clock time can mean, the first first."""
    if half == "24":
        return [time(hour, minute)]
    early, late = time(hour % 12, minute), time(hour % 12 + 12, minute)
    if half == "am" or (not half and part == "morning"):
        return [early]
    if half == "pm" or part in ("afternoon", "evening"):
        return [late]
    return [t for t in (early, late) if _WAKING[0] <= t < _WAKING[1]]


def _day(text: str, today: date, *, remind: bool) -> date | None:
    if m := _DAY_OF_MONTH.match(text):
        for ahead in range(32 * 3):  # the next month that has such a day
            day = today + timedelta(days=ahead)
            if day.day == int(m.group(1)):
                return day
        return None
    if remind and text == "next week":  # due by its Friday, but reminded as it begins
        return today + timedelta(days=7 - today.weekday())
    span = _span(text if text.startswith("in ") else f"in {text}")
    if span is not None and span.days >= 1 and not span.seconds:
        return today + span
    return resolve_due(text, today)


def read_when(
    phrase: str, said_ms: int, *, remind: bool = False, tz: tzinfo | None = None
) -> When | None:
    """What `phrase` names, said at `said_ms`; None when it names nothing this can read, or a
    time already gone. `remind`: it says when to be reminded, not when it is due."""
    said = local(said_ms, tz)
    text = _plain(phrase)
    if _LEFT_OPEN.search(text):
        return None
    repeats = bool(re.search(r"\b(?:every|each)\b", text))
    text = re.sub(r"\b(?:every|each)\b ?", "", text)
    span = _span(text)
    if span is not None and span < timedelta(days=1):
        at = said_ms + round(span.total_seconds() * 1000)
        return When(local(at, tz).date(), at)
    found = _clock(text)
    if found is not None:
        text = found[3]
    text = _LOOSE.sub(" ", text)
    part: Part | None = None
    if m := _PART.search(text):
        part = "evening" if m.group(1) == "night" else m.group(1)  # type: ignore[assignment]
        text = f"{text[: m.start()]} {text[m.end() :]}"
    text = " ".join(text.split())
    bare = " ".join(_LATEST.sub(" ", text).split())
    if _DAY_END.search(bare):  # "by the end of the day": today, unless it names another
        bare = " ".join(_DAY_END.sub(" ", bare).split()) or "today"
    named = None
    if bare:
        named = _day(bare, said.date(), remind=remind)
        if named is None or named < said.date():
            return None
    if found is None:
        if named is None and part is None:
            return None
        day = named or said.date()
        if named is None and part and said.time() >= _PART_ENDS[part]:
            day += timedelta(days=1)  # "in the morning", said in the evening
        return When(day, None, part, repeats, named is None)
    times = _hours(*found[:3], part)
    days = [named] if named else [said.date(), said.date() + timedelta(days=1)]
    for day in days:
        for clock in times:
            if (at := moment(datetime.combine(day, clock), tz)) > said_ms:
                return When(day, at, part, repeats, named is None)
    return None


def reminder_ms(
    when: When,
    said_ms: int,
    *,
    remind: bool,
    morning: time = MORNING,
    tz: tzinfo | None = None,
) -> int:
    """When to remind of it: at the time said (`remind`), or ahead of when it is due."""
    hour = round(HOUR.total_seconds() * 1000)
    if when.at_ms is not None:
        ahead = when.at_ms if remind else when.at_ms - hour
        return ahead if ahead > said_ms else when.at_ms
    clock = (_PARTS[when.part] if when.part else None) or morning
    times = [clock] if when.part else [clock, LATER_TODAY]
    for wall in times:
        if (at := moment(datetime.combine(when.day, wall), tz)) > said_ms:
            return at
    return said_ms + hour
