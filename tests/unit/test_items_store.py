import sqlite3
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import pytest
from structlog.testing import capture_logs

from evra.notes.extract import CheckedItem
from evra.notes.validate import CheckedBullet, CheckedNote
from evra.store.db import connect
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.store.notes import NoteStore
from evra.store.people import PersonStore
from evra.store.speakers import SpeakerStore

NOTE = CheckedNote(
    summary=(CheckedBullet("The quote goes out this week.", ("u1",)),),
    sections=(),
    kept=1,
    dropped=0,
    drop_reasons={},
)


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    c = connect(tmp_path / "evra.db")
    migrate(c)
    return c


def _meeting(conn: sqlite3.Connection) -> tuple[str, str]:
    store = MeetingStore(conn)
    mid = store.create_meeting(
        title="t", mode="one_on_one", situation="call_headphones", template="one_on_one"
    )
    return mid, store.create_transcript_version(mid, kind="live", model="fake")


def action(text: str, cites: Sequence[str], owner: str | None = "You") -> CheckedItem:
    return CheckedItem("action_item", text, tuple(cites), owner, None, 0.9)


def _save(conn: sqlite3.Connection, mid: str, vid: str, items: Sequence[CheckedItem]) -> str:
    return NoteStore(conn).save_generation(
        meeting_id=mid,
        transcript_version_id=vid,
        note=NOTE,
        provider="fake",
        model="fake:1b",
        prompt_version="a0-v1+a1-v4+a4-v1+a5-v1+a6-v1",
        template="one_on_one",
        tokens_in=1,
        tokens_out=1,
        items=items,
    )


def test_items_saved_with_the_generation(conn: sqlite3.Connection) -> None:
    mid, vid = _meeting(conn)
    generation = _save(
        conn,
        mid,
        vid,
        [
            CheckedItem(
                "action_item", "Send the vendor quote", ("u1", "u2"), "You", "by Friday", 0.9
            ),
            CheckedItem("decision", "Go with the annual plan.", ("u3",), None, None, None),
            CheckedItem(
                "open_question", "Who owns the review?", ("u4", "user"), "Them", None, None
            ),
        ],
    )
    stored = ItemStore(conn).for_generation(generation)
    assert [(s.kind, s.text, s.owner, s.due, s.citations, s.status) for s in stored] == [
        ("action_item", "Send the vendor quote", "You", "by Friday", ("u1", "u2"), "open"),
        ("decision", "Go with the annual plan.", None, None, ("u3",), "open"),
        ("open_question", "Who owns the review?", "Them", None, ("u4", "user"), "open"),
    ]
    pair = SpeakerStore(conn).one_on_one(mid)
    row = conn.execute("SELECT * FROM action_item").fetchone()
    assert (row["owner_speaker_id"], row["generation_id"], row["meeting_id"]) == (
        pair.you,
        generation,
        mid,
    )
    assert row["confidence"] == 0.9 and row["status_changed_at"] is None
    assert conn.execute("SELECT raised_by_speaker_id FROM open_question").fetchone()[0] == pair.them
    assert conn.execute("SELECT made_by_speaker_id FROM decision").fetchone()[0] is None


def _set_day(conn: sqlite3.Connection, mid: str, day: datetime) -> None:
    conn.execute(
        "UPDATE meeting SET started_at = ? WHERE id = ?", (int(day.timestamp() * 1000), mid)
    )


def _due_item(due: str | None) -> CheckedItem:
    return CheckedItem("action_item", "Send the vendor quote", ("u1",), "You", due, 0.9)


def test_save_sets_due_on(conn: sqlite3.Connection) -> None:
    mid, vid = _meeting(conn)
    _set_day(conn, mid, datetime(2026, 11, 2, 23, 30))  # Monday, late: the local day counts
    _save(conn, mid, vid, [_due_item("by Friday"), _due_item("soon"), _due_item(None)])
    rows = conn.execute("SELECT due, due_on FROM action_item ORDER BY rowid").fetchall()
    assert [(r["due"], r["due_on"]) for r in rows] == [
        ("by Friday", "2026-11-06"),
        ("soon", None),
        (None, None),
    ]


def test_fill_due_dates_reads_older_rows(conn: sqlite3.Connection) -> None:
    mid, vid = _meeting(conn)
    _set_day(conn, mid, datetime(2026, 11, 2, 9, 0))
    _save(conn, mid, vid, [_due_item(None)])
    conn.execute("UPDATE action_item SET due = 'next week', due_on = NULL")
    items = ItemStore(conn)
    assert items.fill_due_dates() == 1
    assert conn.execute("SELECT due_on FROM action_item").fetchone()[0] == "2026-11-13"
    assert items.fill_due_dates() == 0


def test_a_meeting_whose_start_cannot_be_read_is_skipped(conn: sqlite3.Connection) -> None:
    """fill_due_dates runs at every start (app.py): a start time no date can be made of skips its
    rows and is logged without content, and the app still opens (final review W5)."""
    good, good_v = _meeting(conn)
    _set_day(conn, good, datetime(2026, 11, 2, 9, 0))
    _save(conn, good, good_v, [_due_item(None)])
    bad, bad_v = _meeting(conn)
    _save(conn, bad, bad_v, [_due_item(None)])
    conn.execute("UPDATE meeting SET started_at = ? WHERE id = ?", (10**18, bad))  # far past 9999
    conn.execute("UPDATE action_item SET due = 'next week', due_on = NULL")
    with capture_logs() as logs:
        assert ItemStore(conn).fill_due_dates() == 1
    dates = conn.execute(
        "SELECT meeting_id, due_on FROM action_item ORDER BY meeting_id = ?", (bad,)
    ).fetchall()
    assert [(r[0], r[1]) for r in dates] == [(good, "2026-11-13"), (bad, None)]
    assert [(e["event"], e["count"]) for e in logs] == [("due_dates_skipped", 1)]
    # a note saved for that meeting keeps its items, with no date
    _save(conn, bad, bad_v, [_due_item("by Friday")])


def _one_due(conn: sqlite3.Connection, started_at: object) -> str:
    mid, vid = _meeting(conn)
    _save(conn, mid, vid, [_due_item(None)])
    conn.execute("UPDATE meeting SET started_at = ? WHERE id = ?", (started_at, mid))
    conn.execute(
        "UPDATE action_item SET due = 'next week', due_on = NULL WHERE meeting_id = ?", (mid,)
    )
    return mid


def test_a_start_stored_as_text_is_skipped(conn: sqlite3.Connection) -> None:
    """re-review R2: a start time stored as text (TypeError) skips its rows, at every start."""
    _one_due(conn, "2026-11-02")
    with capture_logs() as logs:
        assert ItemStore(conn).fill_due_dates() == 0
    assert conn.execute("SELECT due_on FROM action_item").fetchone()[0] is None
    assert [(e["event"], e["count"]) for e in logs] == [("due_dates_skipped", 1)]


def test_a_date_that_overflows_is_skipped(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """re-review R2: a start near the year 9999 can overflow while its due date is read (resolve_due
    guards its own sums, so the overflow is made here); the row is skipped, not the start."""

    def overflows(_phrase: str | None, _day: object) -> None:
        raise OverflowError("date value out of range")

    _one_due(conn, int(datetime(2999, 12, 30, 9, 0).timestamp() * 1000))
    monkeypatch.setattr("evra.store.items.resolve_due", overflows)
    with capture_logs() as logs:
        assert ItemStore(conn).fill_due_dates() == 0
    assert [(e["event"], e["count"]) for e in logs] == [("due_dates_skipped", 1)]


def test_promise_carries_due_on(conn: sqlite3.Connection) -> None:
    mid, vid = _meeting(conn)
    _set_day(conn, mid, datetime(2026, 11, 2, 9, 0))
    _save(conn, mid, vid, [_due_item("tomorrow")])
    (promise,) = ItemStore(conn).open_promises()
    assert (promise.due, promise.due_on) == ("tomorrow", "2026-11-03")


def test_a_note_whose_items_cannot_be_saved_is_not_saved(conn: sqlite3.Connection) -> None:
    mid, vid = _meeting(conn)
    unknown = CheckedItem("topic", "Pricing", ("u1",), None, None, None)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        _save(conn, mid, vid, [action("Send the vendor quote", ["u1"]), unknown])
    assert NoteStore(conn).current_note(mid) is None  # one transaction: nothing was kept
    assert conn.execute("SELECT COUNT(*) FROM action_item").fetchone()[0] == 0


def test_status_survives_a_rewrite(conn: sqlite3.Connection) -> None:
    mid, vid = _meeting(conn)
    items = ItemStore(conn)
    first = _save(
        conn,
        mid,
        vid,
        [
            action("Send the vendor quote", ["u1"]),
            action("Book the offsite venue", ["u2"]),
            action("Update the deck", ["u5"]),
            action("Send the deck to Priya", ["u5"]),
        ],
    )
    quote, venue, deck, _ = items.for_generation(first)
    assert items.set_status(quote.id, "done")
    assert items.set_status(venue.id, "dismissed")
    assert items.set_status(deck.id, "done")
    second = _save(
        conn,
        mid,
        vid,
        [
            action("Send the vendor quote", ["u9"]),  # the same words, cited elsewhere
            action("Book the venue for the offsite", ["u2"]),  # reworded, on the same line
            action("Send the deck to Priya", ["u5"]),  # shares only a line with the done deck
            action("Write the postmortem", ["u7"]),  # new
        ],
    )
    assert [(s.text, s.status) for s in items.for_generation(second)] == [
        ("Send the vendor quote", "done"),
        ("Book the venue for the offsite", "dismissed"),
        ("Send the deck to Priya", "open"),
        ("Write the postmortem", "open"),
    ]
    third = _save(conn, mid, vid, [action("Send the vendor quote", ["u1"])])
    assert [s.status for s in items.for_generation(third)] == [
        "done"
    ]  # and on, rewrite after rewrite


def test_set_status_only_known_values(conn: sqlite3.Connection) -> None:
    mid, vid = _meeting(conn)
    decided = CheckedItem("decision", "Go with the annual plan.", ("u3",), None, None, None)
    generation = _save(conn, mid, vid, [action("Send the vendor quote", ["u1"]), decided])
    items = ItemStore(conn)
    quote, decision = items.for_generation(generation)
    for status in ("done", "dismissed", "open"):
        assert items.set_status(quote.id, status) is True
        assert items.for_generation(generation)[0].status == status
    stamped = conn.execute(
        "SELECT status_changed_at FROM action_item WHERE id = ?", (quote.id,)
    ).fetchone()[0]
    assert stamped is not None and stamped > 0
    for bad in ("finished", "", "DONE", "open "):
        assert items.set_status(quote.id, bad) is False
    assert items.for_generation(generation)[0].status == "open"
    assert items.set_status("nope", "done") is False
    assert items.set_status(decision.id, "done") is False  # only action items are ticked


def _call(
    conn: sqlite3.Connection, title: str, started_at: int, starts: Sequence[int]
) -> tuple[str, str, list[str]]:
    """A 1:1 whose transcript has a line starting at each of `starts` (ms into the call)."""
    store = MeetingStore(conn)
    mid = store.create_meeting(
        title=title,
        mode="one_on_one",
        situation="call_headphones",
        template="one_on_one",
        started_at_ms=started_at,
    )
    vid = store.create_transcript_version(mid, kind="live", model="fake")
    lines = [
        store.add_utterance(
            version_id=vid, meeting_id=mid, channel=1, start_ms=s, end_ms=s + 1_000, text="words"
        ).id
        for s in starts
    ]
    return mid, vid, lines


def test_open_promises_by_direction(conn: sqlite3.Connection) -> None:
    """Every open task the owner or the other person took on, newest meeting first, in the order
    found, with the first transcript line it cites. A task with no owner is no one's promise, and
    a decision is not a task."""
    older, older_version, (a1, a2) = _call(conn, "Weekly 1:1", 1_000_000, [5_000, 9_000])
    newer, newer_version, (b1,) = _call(conn, "Design sync", 2_000_000, [3_000])
    first = _save(
        conn,
        older,
        older_version,
        [
            action("Send the vendor quote", ["user", a2, a1]),  # the owner's notes are no line
            CheckedItem("action_item", "Check the travel policy", (a1,), "Them", "next week", 0.9),
            action("Book a room", [a1], owner=None),
            CheckedItem("decision", "Go with the annual plan.", (a1,), "You", None, None),
        ],
    )
    second = _save(
        conn,
        newer,
        newer_version,
        [
            action("Tell marketing about October 14", ["gone"], owner="Them"),
            action("Send it", [b1]),
        ],
    )
    priya = PersonStore(conn).find_or_create("Priya")
    SpeakerStore(conn).set_person(newer, priya.id)
    items = ItemStore(conn)
    marketing, deck = items.for_generation(second)
    quote, travel, _, _ = items.for_generation(first)
    promised = items.open_promises()
    assert [(p.id, p.text, p.owner, p.due) for p in promised] == [
        (marketing.id, "Tell marketing about October 14", "Them", None),
        (deck.id, "Send it", "You", None),
        (quote.id, "Send the vendor quote", "You", None),
        (travel.id, "Check the travel policy", "Them", "next week"),
    ]
    assert [(p.meeting_id, p.meeting_title, p.started_at, p.person) for p in promised] == [
        (newer, "Design sync", 2_000_000, priya),
        (newer, "Design sync", 2_000_000, priya),
        (older, "Weekly 1:1", 1_000_000, None),
        (older, "Weekly 1:1", 1_000_000, None),
    ]
    assert [(p.utterance_id, p.start_ms) for p in promised] == [
        (None, None),  # it cites no line the transcript has
        (b1, 3_000),
        (a2, 9_000),
        (a1, 5_000),
    ]


def test_only_current_generation_items(conn: sqlite3.Connection) -> None:
    """A rewritten note replaces its meeting's promises: none come twice from the older note."""
    mid, vid, (u1, u2) = _call(conn, "Weekly 1:1", 1_000_000, [5_000, 9_000])
    _save(conn, mid, vid, [action("Send the vendor quote", [u1]), action("Book the venue", [u2])])
    rewrite = [action("Send the vendor quote", [u1]), action("Write the postmortem", [u2], "Them")]
    second = _save(conn, mid, vid, rewrite)
    current = ItemStore(conn).for_generation(second)
    assert [(p.id, p.text) for p in ItemStore(conn).open_promises()] == [
        (i.id, i.text) for i in current
    ]


def test_done_and_dismissed_are_left_out(conn: sqlite3.Connection) -> None:
    """A promise ticked done, or found not to be one, leaves the list; opened again, it is back."""
    mid, vid, (u1,) = _call(conn, "Weekly 1:1", 1_000_000, [5_000])
    tasks = [
        action("Send the quote", [u1]),
        action("Book it", [u1]),
        action("Fix it", [u1], "Them"),
    ]
    generation = _save(conn, mid, vid, tasks)
    items = ItemStore(conn)
    quote, venue, _ = items.for_generation(generation)
    assert items.set_status(quote.id, "done") and items.set_status(venue.id, "dismissed")
    assert [p.text for p in items.open_promises()] == ["Fix it"]
    assert items.set_status(quote.id, "open")
    assert [p.text for p in items.open_promises()] == ["Send the quote", "Fix it"]


def test_set_aside_promises_are_listed_apart(
    conn: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A promise found not to be one leaves the lists for one of its own, the most recently set
    aside first, so the window can put it back; opened again, it leaves that one. A task with no
    owner, a done one and an older note's copy are not listed."""
    mid, vid, (u1,) = _call(conn, "Weekly 1:1", 1_000_000, [5_000])
    tasks = [
        action("Send the quote", [u1]),
        action("Fix it", [u1], "Them"),
        action("Book a room", [u1], owner=None),
        action("Write it up", [u1]),
    ]
    items = ItemStore(conn)
    quote, fix, room, write = items.for_generation(_save(conn, mid, vid, tasks))
    clock = iter(range(100, 10_000, 100))
    monkeypatch.setattr("evra.store.items.now_ms", lambda: next(clock))
    for item, status in [(quote, "dismissed"), (fix, "dismissed"), (room, "dismissed")]:
        assert items.set_status(item.id, status)
    assert items.set_status(write.id, "done")
    aside = items.set_aside_promises()
    assert [(p.id, p.text, p.owner) for p in aside] == [
        (fix.id, "Fix it", "Them"),
        (quote.id, "Send the quote", "You"),
    ]
    assert (aside[1].meeting_title, aside[1].utterance_id, aside[1].start_ms) == (
        "Weekly 1:1",
        u1,
        5_000,
    )
    assert items.open_promises() == []
    # a rewrite that repeats them keeps them set aside, listed once, from the current note
    quote2, fix2, _, _ = items.for_generation(_save(conn, mid, vid, tasks))
    assert [p.id for p in items.set_aside_promises()] == [fix2.id, quote2.id]
    assert items.set_status(quote2.id, "open")
    assert [p.id for p in items.set_aside_promises()] == [fix2.id]
    assert [p.id for p in items.open_promises()] == [quote2.id]


def test_not_a_promise_carries_only_to_a_promise(conn: sqlite3.Connection) -> None:
    """A rewrite that repeats a task set aside as not a promise, but names no owner, doesn't set
    it aside again: with no owner it is no promise, so Set aside would never list it, and its note
    leaves set-aside tasks out. It stays open, in its note. A Done tick still carries."""
    mid, vid, (u1,) = _call(conn, "Weekly 1:1", 1_000_000, [5_000])
    items = ItemStore(conn)
    quote, deck = items.for_generation(
        _save(conn, mid, vid, [action("Send the quote", [u1]), action("Update the deck", [u1])])
    )
    assert items.set_status(quote.id, "dismissed")
    assert items.set_status(deck.id, "done")
    rewrite = [action("Send the quote", [u1], owner=None), action("Update the deck", [u1], None)]
    assert [(i.text, i.status) for i in items.for_generation(_save(conn, mid, vid, rewrite))] == [
        ("Send the quote", "open"),
        ("Update the deck", "done"),
    ]


def test_current_records(conn: sqlite3.Connection) -> None:
    first, vid1 = _meeting(conn)
    second, vid2 = _meeting(conn)
    _set_day(conn, first, datetime(2026, 11, 2, 10))
    _set_day(conn, second, datetime(2026, 11, 9, 10))
    decision = CheckedItem("decision", "Go with the annual plan.", ("u1",), None, None, None)
    asked = CheckedItem("open_question", "Who owns the review?", ("u2",), "Them", None, None)
    _save(conn, first, vid1, [decision, asked])
    _save(conn, second, vid2, [action("Send the quote", ["u1"])])
    _save(
        conn,
        second,
        vid2,
        [
            CheckedItem("decision", "Keep the old vendor.", ("u1",), None, None, None),
            CheckedItem("decision", "Pay monthly.", ("u2",), None, None, None),
        ],
    )
    store = ItemStore(conn)
    assert [r.text for r in store.current_records("decision")] == [
        "Keep the old vendor.",
        "Pay monthly.",
        "Go with the annual plan.",
    ]
    assert [(r.kind, r.text, r.meeting_id) for r in store.current_records("open_question")] == [
        ("open_question", "Who owns the review?", first)
    ]
    assert store.current_records("decision")[0].person is None
