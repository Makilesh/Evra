"""The people bridge (BUILD.md §6.5, D14): the calls the "with" control keeps. Everyone named is
listed with their last 1:1; a 1:1 is linked to a person by name; a person is renamed everywhere
they show, or removed from all meetings. A person's page and their brief are gone: catch-up is the
Assistant's. Beside test_bridge.py, whose helpers it shares."""

import json
import sqlite3
from pathlib import Path
from typing import Any

import structlog

from evra.store.db import connect
from evra.store.meetings import MeetingStore
from tests.unit.test_bridge import _api, _meeting


def _named(listed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The people as {"id", "name"}, without when each was last met."""
    return [{"id": p["id"], "name": p["name"]} for p in listed]


def _started(db: Path, meeting_id: str) -> int:
    conn: sqlite3.Connection = connect(db)
    try:
        return int(MeetingStore(conn).get_meeting(meeting_id)["started_at"])
    finally:
        conn.close()


def test_people_are_listed_with_their_last_1on1(tmp_path: Path) -> None:
    api, db = _api(tmp_path)
    first, second, third = _meeting(db, "Budget check"), _meeting(db, "Weekly 1:1"), _meeting(db)
    priya = api.set_meeting_person(first, "Priya")["with"]
    assert api.set_meeting_person(second, "priya")["with"] == priya
    sam = api.set_meeting_person(third, "Sam")["with"]
    assert api.list_people() == [  # by name, each with when their newest 1:1 started
        {**priya, "last_met": max(_started(db, first), _started(db, second))},
        {**sam, "last_met": _started(db, third)},
    ]
    assert api.set_meeting_person(first, None)["ok"] and api.set_meeting_person(second, None)["ok"]
    assert api.list_people()[0] == {**priya, "last_met": None}  # named, but no 1:1 linked now


def test_who_a_1on1_was_with_is_set_by_name(tmp_path: Path) -> None:
    api, db = _api(tmp_path)
    mid, other = _meeting(db), _meeting(db, "Design review")
    reply = api.set_meeting_person(mid, "  Priya ")
    priya = reply["with"]
    assert reply == {"ok": True, "with": {"id": priya["id"], "name": "Priya"}}
    assert api.set_meeting_person(other, "PRIYA") == {"ok": True, "with": priya}  # the same one
    assert _named(api.list_people()) == [priya]
    detail = api.get_meeting(mid)
    assert detail is not None and detail["with"] == priya
    assert [m["with_name"] for m in api.list_meetings()] == ["Priya", "Priya"]
    assert api.set_meeting_person(mid, "") == {"ok": True, "with": None}
    assert api.set_meeting_person(other, None) == {"ok": True, "with": None}
    assert [m["with_name"] for m in api.list_meetings()] == [None, None]
    assert _named(api.list_people()) == [priya]  # unlinked, not forgotten: removing is its own call


def test_set_meeting_person_refuses_you_and_bad_names(tmp_path: Path) -> None:
    api, db = _api(tmp_path)
    mid = _meeting(db)
    assert api.set_meeting_person(mid, " you ") == {"ok": False, "reason": "reserved"}
    for bad in ["   ", "x" * 81, 5, ["Priya"]]:
        assert api.set_meeting_person(mid, bad) == {"ok": False, "reason": "invalid"}  # type: ignore[arg-type]
    assert api.set_meeting_person(5, "Priya") == {"ok": False}  # type: ignore[arg-type]
    assert api.set_meeting_person("nope", "Priya") == {"ok": False}  # no such meeting
    assert api.list_people() == []  # a refused call leaves no one behind


def test_people_are_renamed_and_removed_from_all_meetings(tmp_path: Path) -> None:
    api, db = _api(tmp_path)
    mid = _meeting(db)
    priya = api.set_meeting_person(mid, "Priya")["with"]
    sam = api.set_meeting_person(_meeting(db), "Sam")["with"]
    for person_id, name, reason in [
        (sam["id"], " priya", "taken"),
        (priya["id"], "YOU", "reserved"),
        (priya["id"], "  ", "invalid"),
        (priya["id"], None, "invalid"),
        ("nope", "Dana", "unknown"),
        (5, "Dana", "unknown"),
    ]:
        assert api.rename_person(person_id, name) == {"ok": False, "reason": reason}  # type: ignore[arg-type]
    assert api.rename_person(priya["id"], "Priya  Shah") == {"ok": True}
    detail = api.get_meeting(mid)
    assert detail is not None and detail["with"] == {"id": priya["id"], "name": "Priya Shah"}
    assert api.remove_person(priya["id"]) == {"ok": True}
    assert api.remove_person(priya["id"]) == {"ok": False}
    assert api.remove_person(5) == {"ok": False}  # type: ignore[arg-type]
    assert _named(api.list_people()) == [sam]
    detail = api.get_meeting(mid)
    assert detail is not None and detail["with"] is None  # "Them" again


def test_names_never_reach_the_log(tmp_path: Path) -> None:
    """A person's name is content: the people calls log ids and counts only."""
    api, db = _api(tmp_path)
    mid = _meeting(db)
    with structlog.testing.capture_logs() as logs:
        person = api.set_meeting_person(mid, "Priya")["with"]
        api.set_meeting_person(mid, "You")
        api.list_people()
        api.rename_person(person["id"], "Priyanka")
        api.get_meeting(mid)
        api.list_meetings()
        api.remove_person(person["id"])
    assert [e["event"] for e in logs] == ["meeting_person_set"]
    assert "priya" not in json.dumps(logs).lower()
