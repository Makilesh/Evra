"""Date words read by code (evra.assistant.dates): the plan call copies the owner's own words
and code turns them into a range, so a date is never the model's guess."""

from datetime import date, datetime

import pytest

from evra.assistant.dates import DateRange, resolve_range, week_of

NOW = datetime(2026, 11, 27, 17, 0)  # a Friday


def days(start: date, end: date) -> DateRange:
    return DateRange(start, end)


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("last week", days(date(2026, 11, 16), date(2026, 11, 22))),
        ("this week", days(date(2026, 11, 23), date(2026, 11, 29))),
        ("in November", days(date(2026, 11, 1), date(2026, 11, 30))),
        ("yesterday", days(date(2026, 11, 26), date(2026, 11, 26))),
        ("on Tuesday", days(date(2026, 11, 24), date(2026, 11, 24))),
        ("since Monday", days(date(2026, 11, 23), date(2026, 11, 27))),
        ("past 3 days", days(date(2026, 11, 25), date(2026, 11, 27))),
        ("last two weeks", days(date(2026, 11, 14), date(2026, 11, 27))),
        ("Nov 13", days(date(2026, 11, 13), date(2026, 11, 13))),
        ("2026-11-02", days(date(2026, 11, 2), date(2026, 11, 2))),
    ],
)
def test_the_plans_phrases(phrase: str, expected: DateRange) -> None:
    assert resolve_range(phrase, NOW) == expected


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("today", days(date(2026, 11, 27), date(2026, 11, 27))),
        ("  THIS   week ", days(date(2026, 11, 23), date(2026, 11, 29))),
        ("during this month", days(date(2026, 11, 1), date(2026, 11, 30))),
        ("last month", days(date(2026, 10, 1), date(2026, 10, 31))),
        ("nov", days(date(2026, 11, 1), date(2026, 11, 30))),
        ("Nov.", days(date(2026, 11, 1), date(2026, 11, 30))),
        ("for October", days(date(2026, 10, 1), date(2026, 10, 31))),
        ("December", days(date(2025, 12, 1), date(2025, 12, 31))),
        ("Friday", days(date(2026, 11, 20), date(2026, 11, 20))),
        ("last Thursday", days(date(2026, 11, 26), date(2026, 11, 26))),
        ("since Friday", days(date(2026, 11, 20), date(2026, 11, 27))),
        ("the last 10 days", days(date(2026, 11, 18), date(2026, 11, 27))),
        ("over the past ten days", days(date(2026, 11, 18), date(2026, 11, 27))),
        ("last 1 week", days(date(2026, 11, 21), date(2026, 11, 27))),
        ("13 November", days(date(2026, 11, 13), date(2026, 11, 13))),
        ("from November 3", days(date(2026, 11, 3), date(2026, 11, 3))),
        ("Dec 4", days(date(2025, 12, 4), date(2025, 12, 4))),
    ],
)
def test_the_other_forms(phrase: str, expected: DateRange) -> None:
    assert resolve_range(phrase, NOW) == expected


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("the past week", days(date(2026, 11, 21), date(2026, 11, 27))),
        ("past week", days(date(2026, 11, 21), date(2026, 11, 27))),
        ("in the last week", days(date(2026, 11, 21), date(2026, 11, 27))),
        ("this past week", days(date(2026, 11, 21), date(2026, 11, 27))),
        ("over the past month", days(date(2026, 10, 29), date(2026, 11, 27))),
        ("last week's", days(date(2026, 11, 16), date(2026, 11, 22))),
        ("Tuesday\u2019s", days(date(2026, 11, 24), date(2026, 11, 24))),
        ("on Nov 16", days(date(2026, 11, 16), date(2026, 11, 16))),
        ("on November 13", days(date(2026, 11, 13), date(2026, 11, 13))),
        ("this Monday", days(date(2026, 11, 23), date(2026, 11, 23))),
        ("earlier this week", days(date(2026, 11, 23), date(2026, 11, 26))),
        ("last week?", days(date(2026, 11, 16), date(2026, 11, 22))),
    ],
)
def test_the_owners_everyday_words(phrase: str, expected: DateRange) -> None:
    """Words the plan call copies as the owner typed them (step 0's review): read, not dropped,
    since a phrase read as no range means every date downstream."""
    assert resolve_range(phrase, NOW) == expected


@pytest.mark.parametrize(
    "phrase",
    [
        "the week before last",
        "Q3",
        "",
        "soonish",
        "the last 91 days",
        "last eleven days",
        "Nov 31",
        "last ² days",
    ],
)
def test_unknown_phrases_resolve_to_none(phrase: str) -> None:
    assert resolve_range(phrase, NOW) is None


def test_earlier_this_week_on_a_monday_is_no_range() -> None:
    assert resolve_range("earlier this week", datetime(2026, 11, 23, 9, 0)) is None


def test_week_and_year_edges() -> None:
    sunday, monday, january = (
        datetime(2026, 11, 29, 9, 0),
        datetime(2026, 11, 30, 9, 0),
        datetime(2027, 1, 5, 9, 0),
    )
    assert resolve_range("this week", sunday) == days(date(2026, 11, 23), date(2026, 11, 29))
    assert resolve_range("last week", monday) == days(date(2026, 11, 23), date(2026, 11, 29))
    assert resolve_range("last month", january) == days(date(2026, 12, 1), date(2026, 12, 31))
    assert resolve_range("December", january) == days(date(2026, 12, 1), date(2026, 12, 31))


def test_a_week_runs_monday_to_sunday() -> None:
    assert week_of(date(2026, 11, 27)) == days(date(2026, 11, 23), date(2026, 11, 29))
    assert week_of(date(2026, 11, 23)) == days(date(2026, 11, 23), date(2026, 11, 29))
    assert week_of(date(2026, 11, 29)) == days(date(2026, 11, 23), date(2026, 11, 29))
