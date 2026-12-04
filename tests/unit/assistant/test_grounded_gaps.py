"""A name or number said up to NEARBY lines from a cited line counts (validate's nearby check, by
alias number), so the numbering of a detail answer's lines skips NEARBY at each ellipsis and each
new meeting's block: the check never reaches across left-out lines or into another meeting
(Task 14 measured 14% of neighbour pairs crossing on the fixture's detail questions)."""

import json
import re
import sqlite3
from itertools import pairwise
from pathlib import Path

import pytest

from evra.assistant.grounded import line_evidence
from evra.assistant.lookups import Scope, meetings_in
from evra.notes.context import ELLIPSIS
from evra.notes.validate import NEARBY
from evra.store.db import connect
from evra.store.migrate import migrate
from tools.assistant_fixture import FIXTURE, load_fixture

QUESTIONS = json.loads((FIXTURE.parent / "questions.json").read_text(encoding="utf-8"))


@pytest.fixture
def conn(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))
    return conn


def runs(text: str) -> list[list[int]]:
    """The line numbers of each run: lines with no ellipsis or block boundary between them."""
    found: list[list[int]] = []
    for row in text.split("\n"):
        if row == ELLIPSIS or row.startswith("<lines>"):
            found.append([])
        number = re.match(r"\[u:(\d+)\]", row)
        if number:
            found[-1].append(int(number.group(1)))
    return [run for run in found if run]


def test_nearby_never_crosses_a_gap(conn: sqlite3.Connection) -> None:
    crossed = 0
    for q in QUESTIONS:
        if q["expect"]["kind"] != "detail":
            continue
        evidence = line_evidence(conn, meetings_in(conn, Scope()), q["question"], None)
        assert evidence is not None, q["id"]
        found = runs(evidence.text)
        numbers = [n for run in found for n in run]
        assert [f"u:{n}" for n in numbers] == list(evidence.aliases), q["id"]
        for run in found:
            assert run == list(range(run[0], run[0] + len(run))), q["id"]  # a run counts by one
        for before, after in pairwise(found):
            crossed += 1
            assert after[0] - before[-1] > NEARBY, q["id"]
    assert crossed > 0
