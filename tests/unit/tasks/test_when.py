"""The owner's words for a time, against the moment they said them (chat tasks design §9)."""

from datetime import date, datetime, timedelta, tzinfo

import pytest

from evra.tasks.when import local, moment, read_when, reminder_ms


class London(tzinfo):
    """Summer time from 29 March 01:00 to 25 October 01:00 UTC, 2026 (no tzdata on Windows)."""

    def utcoffset(self, wall: datetime | None) -> timedelta:
        assert wall is not None
        summer = datetime(2026, 3, 29, 1) <= wall.replace(tzinfo=None) < datetime(2026, 10, 25, 2)
        return timedelta(hours=summer)

    def dst(self, wall: datetime | None) -> timedelta:
        return self.utcoffset(wall)

    def tzname(self, wall: datetime | None) -> str:
        return "London"

    def fromutc(self, utc: datetime) -> datetime:
        plain = utc.replace(tzinfo=None)
        summer = datetime(2026, 3, 29, 1) <= plain < datetime(2026, 10, 25, 1)
        return (plain + timedelta(hours=summer)).replace(tzinfo=self)


TZ = London()
WED = "2026-11-18 10:00"  # a Wednesday

# (what was said, when, the reminder it sets, or None: the owner is asked)
REMIND: list[tuple[str, str, str | None]] = [
    ("at 3", WED, "2026-11-18 15:00"),
    ("at three", WED, "2026-11-18 15:00"),
    ("at three o'clock", WED, "2026-11-18 15:00"),
    ("at 3", "2026-11-18 16:00", "2026-11-19 15:00"),
    ("at 8", WED, "2026-11-18 20:00"),
    ("at 8", "2026-11-18 21:00", "2026-11-19 08:00"),
    ("at 3pm", WED, "2026-11-18 15:00"),
    ("at 3 p.m.", WED, "2026-11-18 15:00"),
    ("at 6 am", WED, "2026-11-19 06:00"),
    ("at 15:30", WED, "2026-11-18 15:30"),
    ("at 3:30", WED, "2026-11-18 15:30"),
    ("at three thirty", WED, "2026-11-18 15:30"),
    ("at half past three", WED, "2026-11-18 15:30"),
    ("at quarter to four", WED, "2026-11-18 15:45"),
    ("at ten past eleven", WED, "2026-11-18 11:10"),
    ("at four forty five", WED, "2026-11-18 16:45"),
    ("at noon", WED, "2026-11-18 12:00"),
    ("at 12", WED, "2026-11-18 12:00"),
    ("at 08:15", WED, "2026-11-19 08:15"),
    ("tomorrow at 3", WED, "2026-11-19 15:00"),
    ("at 8 tomorrow", WED, "2026-11-19 08:00"),
    ("at 8 tomorrow evening", WED, "2026-11-19 20:00"),
    ("tonight at 9", WED, "2026-11-18 21:00"),
    ("at 6 in the morning", WED, "2026-11-19 06:00"),
    ("on Friday at 5", WED, "2026-11-20 17:00"),
    ("Monday at 9:30 am", WED, "2026-11-23 09:30"),
    ("today at 3", "2026-11-18 16:00", None),
    ("in two hours", WED, "2026-11-18 12:00"),
    ("in half an hour", WED, "2026-11-18 10:30"),
    ("in an hour and a half", WED, "2026-11-18 11:30"),
    ("in 20 minutes", WED, "2026-11-18 10:20"),
    ("in twenty five minutes", WED, "2026-11-18 10:25"),
    ("in two hours", "2026-12-31 23:00", "2027-01-01 01:00"),
    ("in three days", WED, "2026-11-21 09:00"),
    ("in a week", WED, "2026-11-25 09:00"),
    ("on Friday", WED, "2026-11-20 09:00"),
    ("tomorrow", WED, "2026-11-19 09:00"),
    ("tomorrow morning", WED, "2026-11-19 09:00"),
    ("tomorrow afternoon", WED, "2026-11-19 14:00"),
    ("tomorrow evening", WED, "2026-11-19 18:00"),
    ("first thing tomorrow", WED, "2026-11-19 09:00"),
    ("this afternoon", WED, "2026-11-18 14:00"),
    ("this afternoon", "2026-11-18 14:30", "2026-11-18 15:30"),
    ("tonight", WED, "2026-11-18 18:00"),
    ("in the morning", WED, "2026-11-19 09:00"),
    ("in the morning", "2026-11-18 20:30", "2026-11-19 09:00"),
    ("in the morning", "2026-11-18 00:30", "2026-11-18 09:00"),
    ("in the evening", "2026-11-18 19:00", "2026-11-18 20:00"),
    ("around 3", WED, "2026-11-18 15:00"),
    ("at 9.30", WED, "2026-11-18 21:30"),
    ("the day after tomorrow", WED, "2026-11-20 09:00"),
    ("at 20 to 4", WED, "2026-11-18 15:40"),
    ("next week", WED, "2026-11-23 09:00"),
    ("next Tuesday", WED, "2026-11-24 09:00"),
    ("on the 5th", WED, "2026-12-05 09:00"),
    ("on January 2 at noon", "2026-12-20 10:00", "2027-01-02 12:00"),
    ("tomorrow", "2026-12-31 23:30", "2027-01-01 09:00"),
    ("every Monday", WED, "2026-11-23 09:00"),
    # a clock change: the hour that passes, and the wall clock the next day
    ("in two hours", "2026-03-28 23:30", "2026-03-29 02:30"),
    ("in two hours", "2026-10-25 00:30", "2026-10-25 01:30"),
    ("tomorrow at 3", "2026-03-28 12:00", "2026-03-29 15:00"),
    ("tomorrow at 3", "2026-10-24 12:00", "2026-10-25 15:00"),
    # not readable: asked about
    ("later", WED, None),
    ("soon", WED, None),
    ("when Priya calls", WED, None),
    ("after lunch", WED, None),
    ("at half three", WED, None),
    ("at 25", WED, None),
    ("the night before", WED, None),
    ("3 to 4", WED, None),
    ("yesterday", WED, None),
    ("before the launch at 3", WED, None),
    ("", WED, None),
]

# (due, said at, its day, the reminder)
DUE: list[tuple[str, str, str | None, str | None]] = [
    ("by Friday", WED, "2026-11-20", "2026-11-20 09:00"),
    ("by 5 pm on Friday", WED, "2026-11-20", "2026-11-20 16:00"),
    ("by five", WED, "2026-11-18", "2026-11-18 16:00"),
    ("in half an hour", WED, "2026-11-18", "2026-11-18 10:30"),
    ("today", "2026-11-18 08:00", "2026-11-18", "2026-11-18 09:00"),
    ("today", WED, "2026-11-18", "2026-11-18 16:00"),
    ("by the end of the day", WED, "2026-11-18", "2026-11-18 16:00"),
    ("by EOD tomorrow", WED, "2026-11-19", "2026-11-19 09:00"),
    ("today", "2026-11-18 17:00", "2026-11-18", "2026-11-18 18:00"),
    ("next week", WED, "2026-11-27", "2026-11-27 09:00"),
    ("by the end of the month", WED, "2026-11-30", "2026-11-30 09:00"),
    ("by November 20", WED, "2026-11-20", "2026-11-20 09:00"),
    ("by 20 November", WED, "2026-11-20", "2026-11-20 09:00"),
    ("2026-11-24", WED, "2026-11-24", "2026-11-24 09:00"),
    ("before the launch", WED, None, None),
]


def ms(wall: str) -> int:
    return moment(datetime.fromisoformat(wall), TZ)


@pytest.mark.parametrize(("phrase", "said", "expected"), REMIND)
def test_when_to_be_reminded(phrase: str, said: str, expected: str | None) -> None:
    when = read_when(phrase, ms(said), remind=True, tz=TZ)
    got = None if when is None else local(reminder_ms(when, ms(said), remind=True, tz=TZ), TZ)
    assert got == (None if expected is None else datetime.fromisoformat(expected))


@pytest.mark.parametrize(("phrase", "said", "day", "expected"), DUE)
def test_when_it_is_due(phrase: str, said: str, day: str | None, expected: str | None) -> None:
    when = read_when(phrase, ms(said), tz=TZ)
    assert (when and when.day) == (day and date.fromisoformat(day))
    if when is not None and expected is not None:
        got = local(reminder_ms(when, ms(said), remind=False, tz=TZ), TZ)
        assert got == datetime.fromisoformat(expected)


def test_two_hours_are_two_hours_when_the_clocks_change() -> None:
    for said in ("2026-03-28 23:30", "2026-10-25 00:30"):
        when = read_when("in two hours", ms(said), remind=True, tz=TZ)
        assert when is not None and when.at_ms == ms(said) + 2 * 3600 * 1000


def test_every_monday_says_that_it_repeats() -> None:
    when = read_when("every Monday", ms(WED), remind=True, tz=TZ)
    assert when is not None and when.repeats
