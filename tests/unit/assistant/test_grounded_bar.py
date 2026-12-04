"""The bar a topic's notes must reach before an answer call (Task 14, calibrated on the fixture with
the embedder): a meaning near every note is not a topic, words alone keep their own bar when
embedding fails, and "the owner" (how the plan's standalone question says "I") frames a question
rather than naming its topic."""

import json
import sqlite3
from pathlib import Path

import pytest

from evra.assistant.grounded import TOPIC_MIN_SCORE, TOPIC_MIN_WORDS, note_evidence
from evra.assistant.lookups import Scope, meetings_in
from evra.notes.semantic import Embedder
from evra.store.db import connect
from evra.store.migrate import migrate
from tests.unit.assistant.test_grounded import PAYMENTS, Down, Meaning
from tools.assistant_fixture import FIXTURE, load_fixture

QUESTIONS = json.loads((FIXTURE.parent / "questions.json").read_text(encoding="utf-8"))
Loaded = tuple[sqlite3.Connection, dict[str, str]]


@pytest.fixture
def loaded(tmp_path: Path) -> Loaded:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    return conn, load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))


def test_the_bars() -> None:
    """With the embedder a score is the words' share plus the cosine, so its bar is higher."""
    assert (TOPIC_MIN_SCORE, TOPIC_MIN_WORDS) == (0.85, 0.5)


def test_a_meaning_near_every_note_is_not_a_topic(loaded: Loaded) -> None:
    """The measured absent topics scored up to 0.81 with qwen3-embedding (a word or two of the
    question in a note, and a cosine about 0.4 to every line): under the bar, so no call."""
    conn, ids = loaded
    near = Embedder(Meaning("", said=(0.4, 0.9165)), "fake-embed")  # cosine 0.4 to every line
    everything = meetings_in(conn, Scope())
    for q in QUESTIONS:
        if q["group"] == "absent":
            assert note_evidence(conn, everything, q["question"], near) is None, q["id"]
    found = note_evidence(conn, everything, PAYMENTS, near)
    assert found is not None and ids["m2"] in found.aliases.values()


def test_words_alone_keep_their_own_bar(loaded: Loaded) -> None:
    """When embedding fails the score is the words' share alone, read against its own bar: the
    plan's standalone q32 covers 0.78 of a line in Priya's notes."""
    conn, ids = loaded
    question = "What did Priya and the owner say about performance reviews?"
    priya = meetings_in(conn, Scope(person_ids=(ids["Priya Raman"],)))
    found = note_evidence(conn, priya, question, Embedder(Down([]), "fake-embed"))
    assert found is not None and ids["m8"] in found.aliases.values()


def test_the_owner_frames_a_question(loaded: Loaded) -> None:
    """A14 writes "I" as "the owner"; no note says "owner", so as a topic word it would count at
    the highest IDF and halve the question's coverage (0.44 here, 0.58 without it)."""
    conn, ids = loaded
    question = "What did the owner and Sam decide about the release day?"
    found = note_evidence(conn, meetings_in(conn, Scope()), question, None)
    assert found is not None and ids["m6"] in found.aliases.values()
