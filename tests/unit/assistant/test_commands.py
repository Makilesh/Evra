import json
import sqlite3
from datetime import date
from pathlib import Path

import pytest

from evra.assistant.commands import COMMANDS, parse_command, preset_plan, starters
from evra.assistant.dates import week_of
from evra.assistant.lookups import list_answer
from evra.store.db import connect
from evra.store.migrate import migrate
from evra.store.people import PersonStore
from tools.assistant_fixture import FIXTURE, NOW, load_fixture


@pytest.fixture
def loaded(tmp_path: Path) -> tuple[sqlite3.Connection, dict[str, str]]:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    ids = load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))
    return conn, ids


def test_parse_commands(loaded: tuple[sqlite3.Connection, dict[str, str]]) -> None:
    conn, ids = loaded
    assert COMMANDS == ("/promises", "/week", "/catchup", "/general")
    found = parse_command(conn, "/catchup pri", NOW)
    assert found is not None and found.plan is not None and not found.ask_who
    assert found.plan.kind == "catchup" and found.plan.person_ids == (ids["Priya Raman"],)
    exact = parse_command(conn, "/CATCHUP sam okafor", NOW)
    assert exact is not None and exact.plan is not None
    assert exact.plan.person_ids == (ids["Sam Okafor"],)
    unknown = parse_command(conn, "/catchup x", NOW)
    assert unknown is not None and unknown.ask_who and unknown.plan is None
    assert parse_command(conn, "/catchup", NOW) == unknown
    assert parse_command(conn, "/nope", NOW) is None
    assert parse_command(conn, "what is OKR", NOW) is None
    general = parse_command(conn, "/general what is OKR", NOW)
    assert general is not None and general.general == "what is OKR" and general.plan is None
    promises = parse_command(conn, "/promises", NOW)
    assert promises is not None and promises.plan is not None
    assert promises.plan.lookups == ("promises",) and promises.plan.dates is None
    week = parse_command(conn, "/week", NOW)
    assert week is not None and week.plan is not None
    assert week.plan.dates == week_of(NOW.date())
    assert week.plan.lookups == ("promises", "decisions", "open_questions")


def test_catchup_with_two_matches_asks_who(tmp_path: Path) -> None:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    PersonStore(conn).find_or_create("Sam Okafor")
    PersonStore(conn).find_or_create("Sam Lee")
    found = parse_command(conn, "/catchup sam", NOW)
    assert found is not None and found.ask_who


def test_presets_need_no_model(loaded: tuple[sqlite3.Connection, dict[str, str]]) -> None:
    conn, ids = loaded
    priya = ids["Priya Raman"]
    for preset in (
        "promised_this_week",
        "overdue",
        "decided_last_week",
        "catch_up",
        "open_from_last",
    ):
        made = preset_plan(conn, preset, priya, NOW)  # type: ignore[arg-type]
        assert (made.prompt_version, made.seconds, made.tokens_in, made.cached_tokens) == (
            "",
            0,
            0,
            0,
        )
        assert made.dropped_numbers == 0 and made.action == "none"
    this_week = preset_plan(conn, "promised_this_week", None, NOW)
    assert this_week.side == "you" and this_week.dates == week_of(date(2026, 11, 27))
    assert preset_plan(conn, "decided_last_week", None, NOW).dates == week_of(date(2026, 11, 20))
    overdue = preset_plan(conn, "overdue", None, NOW)
    assert overdue.overdue and overdue.side == "both"
    assert preset_plan(conn, "catch_up", priya, NOW).person_ids == (priya,)
    last = preset_plan(conn, "open_from_last", priya, NOW)
    assert last.meeting_ids == (ids["m8"],) and last.person_ids == () and last.dates is None
    assert last.lookups == ("promises", "open_questions")
    answers = list_answer(conn, last, NOW.date())
    assert [a.what for a in answers] == ["promises", "open_questions"]
    assert all(a.meetings <= 1 for a in answers) and answers[1].count == 1


def test_starters(loaded: tuple[sqlite3.Connection, dict[str, str]]) -> None:
    conn, ids = loaded
    shown = starters(conn, NOW)
    assert shown["promised_this_week"] is True
    assert shown["overdue"] is True and shown["decided_last_week"] is True
    assert shown["catch_up"] == {"id": ids["Priya Raman"], "name": "Priya Raman"}
    assert shown["open_from_last"] == shown["catch_up"]


def test_starters_hidden_without_data(tmp_path: Path) -> None:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    assert starters(conn, NOW) == {
        "promised_this_week": False,
        "overdue": False,
        "decided_last_week": False,
        "catch_up": None,
        "open_from_last": None,
    }
