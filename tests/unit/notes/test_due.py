import json
from datetime import date
from pathlib import Path

import pytest

from evra.notes.due import resolve_due
from evra.store.db import connect
from evra.store.migrate import migrate
from tools.assistant_fixture import FIXTURE, load_fixture


def _d(text: str) -> date:
    return date.fromisoformat(text)


FIXTURE_CASES = 19  # the first CASES are the fixture's, in its order

# (phrase, the meeting's local day, the date it names)
CASES: list[tuple[str | None, str, str | None]] = [
    # every due phrase of the assistant's test meetings, with the dates step 0 wrote by hand
    # (FIXTURE_CASES; test_the_fixture_saves_the_hand_checked_dates holds the fixture to them)
    ("by Friday", "2026-11-02", "2026-11-06"),
    ("next week", "2026-11-02", "2026-11-13"),
    ("tomorrow", "2026-11-05", "2026-11-06"),
    ("Monday", "2026-11-05", "2026-11-09"),
    ("next week", "2026-11-05", "2026-11-13"),
    ("by the end of the week", "2026-11-10", "2026-11-13"),
    ("soon", "2026-11-10", None),
    ("next Monday", "2026-11-10", "2026-11-16"),
    ("today", "2026-11-13", "2026-11-13"),
    ("2026-11-20", "2026-11-13", "2026-11-20"),
    ("by November 20", "2026-11-16", "2026-11-20"),
    ("tomorrow", "2026-11-16", "2026-11-17"),
    ("before the launch", "2026-11-16", None),
    ("by the end of the month", "2026-11-19", "2026-11-30"),
    ("today", "2026-11-19", "2026-11-19"),
    ("by the end of the month", "2026-11-23", "2026-11-30"),
    ("Thursday", "2026-11-23", "2026-11-26"),
    ("next week", "2026-11-25", "2026-12-04"),
    ("by December 4", "2026-11-25", "2026-12-04"),
    # edges
    ("Friday", "2026-11-13", "2026-11-20"),  # the same weekday means a week on
    ("next Monday", "2026-11-15", "2026-11-16"),  # said on a Sunday
    ("end of the month", "2026-10-31", "2026-10-31"),
    ("January 5", "2026-12-20", "2027-01-05"),  # next year
    ("2026-11-24", "2026-11-01", "2026-11-24"),
    ("after the launch", "2026-11-01", None),
    ("fri", "2026-11-02", "2026-11-06"),
    ("this Friday", "2026-11-02", "2026-11-06"),
    ("Tuesday next week", "2026-11-02", "2026-11-10"),
    ("by EOD tomorrow", "2026-11-02", "2026-11-03"),
    ("tomorrow morning", "2026-11-02", "2026-11-03"),
    ("by the 13th of Nov", "2026-11-02", "2026-11-13"),
    ("Nov 13th", "2026-11-02", "2026-11-13"),
    ("Nov 1", "2026-11-02", "2027-11-01"),
    ("this week", "2026-11-14", "2026-11-20"),  # a Saturday: the Friday after
    ("tonight", "2026-11-02", "2026-11-02"),
    ("February 30", "2026-11-02", None),
    ("2026-13-45", "2026-11-02", None),
    ("", "2026-11-02", None),
    (None, "2026-11-02", None),
]


@pytest.mark.parametrize(("phrase", "day", "expected"), CASES)
def test_resolve_due(phrase: str | None, day: str, expected: str | None) -> None:
    got = resolve_due(phrase, _d(day))
    assert (None if got is None else got.isoformat()) == expected


def test_the_fixture_saves_the_hand_checked_dates(tmp_path: Path) -> None:
    """Spec §9's step-1 acceptance: every due date the parser resolves matches a hand-checked
    list. Each due phrase of the assistant's test meetings, saved through the stores as a note's
    items are (`due_on`), is the hand-checked case for that phrase and meeting day."""
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))
    saved = conn.execute(
        "SELECT a.due, a.due_on FROM action_item a JOIN meeting m ON m.id = a.meeting_id"
        " WHERE a.due IS NOT NULL ORDER BY m.started_at, a.rowid"
    ).fetchall()
    conn.close()
    assert [tuple(row) for row in saved] == [(p, want) for p, _, want in CASES[:FIXTURE_CASES]]
