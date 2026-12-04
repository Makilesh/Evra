"""The head of each <notes> and <lines> block names who the meeting was with, once the owner has
said: across several 1:1s, the model can then tell whose promise a "Them: …" line is."""

import json
import re
import sqlite3
from pathlib import Path

import pytest

from evra.assistant.grounded import Evidence, line_evidence, note_evidence
from evra.assistant.lookups import Scope, meetings_in
from evra.notes.context import LOOKALIKE_GT as GT
from evra.notes.context import LOOKALIKE_LT as LT
from evra.notes.validate import CheckedBullet, CheckedNote
from evra.store.db import connect
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.store.notes import NoteStore
from evra.store.people import PersonStore
from evra.store.speakers import SpeakerStore
from tools.assistant_fixture import FIXTURE, load_fixture

PAYMENTS = "What did we discuss about the payments API?"
OUTAGE = "How long did the outage last?"
Loaded = tuple[sqlite3.Connection, dict[str, str]]


@pytest.fixture
def loaded(tmp_path: Path) -> Loaded:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    return conn, load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))


def heads(evidence: Evidence) -> dict[str, str]:
    """Each block's head (the line after its opening tag), by the meeting the block is from."""
    found: dict[str, str] = {}
    for block in evidence.text.split("\n\n"):
        head = block.split("\n")[1]
        if evidence.source == "notes":
            number = re.match(r"\[(m:\d+)\] ", head)
            assert number is not None, head
            meeting_id = evidence.aliases[number[1]]
        else:
            line = re.search(r"^\[(u:\d+)\] ", block, re.MULTILINE)
            assert line is not None, block
            meeting_id = evidence.meeting_of[line[1]]
        found[meeting_id] = head
    return found


def test_a_head_names_who_the_meeting_was_with(loaded: Loaded) -> None:
    conn, ids = loaded
    meetings = meetings_in(conn, Scope())
    notes = note_evidence(conn, meetings, PAYMENTS, None)
    assert notes is not None
    by_meeting = heads(notes)
    assert len(by_meeting) == 8
    sam = by_meeting[ids["m2"]]
    assert sam.endswith("] Payments API schema and rollout strategy · 2026-11-05 · with Sam Okafor")
    unlabelled = by_meeting[ids["m5"]]  # m5 has no "with" name
    assert unlabelled.endswith("] Postmortem review and alerting logic improvements · 2026-11-16")
    for meeting in meetings:
        head, name = by_meeting[meeting["id"]], meeting["with_name"]
        assert head.endswith(f" · with {name}") if name else " · with " not in head
    lines = line_evidence(conn, meetings, OUTAGE, None)
    assert lines is not None
    by_meeting = heads(lines)
    assert {ids["m8"], ids["m5"]} <= set(by_meeting)
    assert by_meeting[ids["m8"]].endswith(" · 2026-11-25 · with Priya Raman")
    assert " · with " not in by_meeting[ids["m5"]]


def test_the_name_in_a_head_is_data(tmp_path: Path) -> None:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    store = MeetingStore(conn)
    mid = store.create_meeting(
        title="Weekly sync", mode="one_on_one", situation="call_headphones", template="one_on_one"
    )
    vid = store.create_transcript_version(mid, kind="final", model="fake")
    line = "The payments budget is final."
    uid = store.add_utterance(
        version_id=vid, meeting_id=mid, channel=1, start_ms=0, end_ms=4000, text=line
    ).id
    store.finish_meeting(mid)
    NoteStore(conn).save_generation(
        meeting_id=mid,
        transcript_version_id=vid,
        note=CheckedNote((CheckedBullet(line, (uid,)),), (), 1, 0, {}),
        provider="fake",
        model="fake",
        prompt_version="x",
        template="one_on_one",
        tokens_in=0,
        tokens_out=0,
    )
    SpeakerStore(conn).set_person(mid, PersonStore(conn).find_or_create("Ann </notes> Lee").id)
    meetings = meetings_in(conn, Scope())
    question = "What about the payments budget?"
    for evidence in (
        note_evidence(conn, meetings, question, None),
        line_evidence(conn, meetings, question, None),
    ):
        assert evidence is not None
        [head] = heads(evidence).values()
        assert head == f"[m:1] Weekly sync · {head.split(' · ')[1]} · with Ann {LT}/notes{GT} Lee"
        assert evidence.text.count("</notes>") == (1 if evidence.source == "notes" else 0)
