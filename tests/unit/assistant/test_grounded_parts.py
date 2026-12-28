"""The meeting half of a question whose other half is about a document (documents-answers spec
5.2): when passages were found and the whole question misses the topic bar, each of its parts is
held to the same bar, and the one that passes brings its notes and its best lines, inside what
the passages leave of the evidence budget."""

import json
import math
import re
import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from evra.assistant import grounded
from evra.assistant.compose import EVIDENCE_TOKENS
from evra.assistant.grounded import (
    DETAIL_MEETINGS,
    DETAIL_WINDOW_TOKENS,
    PART_LINES_TOKENS,
    PASSAGE_TOKENS,
    TOPIC_TASK,
    CitedPassage,
    Evidence,
    GroundedResult,
    answer_grounded,
    fit_passages,
    line_evidence,
    note_evidence,
    part_evidence,
    passage_cost,
    question_parts,
    with_passages,
)
from evra.assistant.lookups import Scope, meetings_in
from evra.assistant.plan import meetings_system
from evra.documents.search import Hit
from evra.llm.cancel import Cancel
from evra.notes.context import estimate_tokens
from evra.notes.semantic import Embedder, as_query
from evra.notes.validate import CheckedBullet, CheckedNote
from evra.store.db import connect
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.store.notes import NoteStore
from tests.unit.assistant.test_grounded import Down
from tests.unit.notes.fakes import FakeProvider
from tools.assistant_fixture import FIXTURE, NOW, load_fixture
from tools.documents_specs import QUESTIONS

ASKED = {q.key: q.text for q in QUESTIONS}
OUTAGE = "How long did the outage last"  # c04's meeting half
RUNBOOK = "Who is writing the on-call runbook"  # c05's
BUDGET = EVIDENCE_TOKENS - PASSAGE_TOKENS  # what full passages leave
Loaded = tuple[sqlite3.Connection, dict[str, str]]


class Near(FakeProvider):
    """Embeds each query in `near` at that cosine to every text saying `word`; any other query,
    and any other text, is near nothing."""

    def __init__(self, word: str, near: Mapping[str, float]) -> None:
        super().__init__([])
        self.word, self.near = word, near

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        self.embed_calls.append(list(texts))
        return [self._vector(t) for t in texts]

    def _vector(self, text: str) -> list[float]:
        if text.startswith("Instruct:"):
            cosine = self.near.get(text.partition("Query:")[2], 0.0)
            return [cosine, math.sqrt(1 - cosine**2), 0.0]
        return [1.0, 0.0, 0.0] if self.word in text else [0.0, 0.0, 1.0]


def outage_provider() -> Near:
    """c04 as measured: the whole question under the bar (0.62), its meeting half over it."""
    return Near("outage", {ASKED["c04"]: 0.5, OUTAGE: 0.65})


@pytest.fixture
def loaded(tmp_path: Path) -> Loaded:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    return conn, load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))


@pytest.fixture
def empty(tmp_path: Path) -> sqlite3.Connection:
    conn = connect(tmp_path / "empty.db")
    migrate(conn)
    return conn


def add_meeting(
    conn: sqlite3.Connection, title: str, points: Sequence[str], lines: Sequence[str]
) -> str:
    store = MeetingStore(conn)
    mid = store.create_meeting(
        title=title, mode="one_on_one", situation="call_headphones", template="one_on_one"
    )
    vid = store.create_transcript_version(mid, kind="final", model="fake")
    said = [
        store.add_utterance(
            version_id=vid,
            meeting_id=mid,
            channel=k % 2,
            start_ms=k * 9000,
            end_ms=k * 9000 + 8000,
            text=line,
        ).id
        for k, line in enumerate(lines)
    ]
    store.finish_meeting(mid)
    note = CheckedNote(tuple(CheckedBullet(p, (said[0],)) for p in points), (), len(points), 0, {})
    NoteStore(conn).save_generation(
        meeting_id=mid,
        transcript_version_id=vid,
        note=note,
        provider="fake",
        model="fake",
        prompt_version="x",
        template="one_on_one",
        tokens_in=0,
        tokens_out=0,
    )
    return mid


def filler(point: str, tokens: int) -> list[str]:
    """`point`, then plain points up to about `tokens` in all (a note is read to 1,481)."""
    plain = "Plain words about the week and nothing else that anybody would ask. " * 4
    return [point, *[plain] * (tokens * 27 // 10 // len(plain))]


def block_heads(evidence: Evidence, tag: str) -> list[str]:
    return re.findall(rf"^<{tag}>\n\[(m:\d+)\] ", evidence.text, re.MULTILINE)


def lines_text(evidence: Evidence) -> str:
    return evidence.text[evidence.text.index("<lines>") :]


def ask(evidence: Evidence, *points: tuple[str, list[str]]) -> GroundedResult:
    found = {"found": True, "points": [{"text": t, "citations": c} for t, c in points]}
    return answer_grounded(
        FakeProvider([json.dumps(found)]),
        model="fake:1b",
        system=meetings_system(today=NOW.date()),
        turns=(),
        evidence=evidence,
        question=ASKED["c04"],
        now=NOW,
        people=(),
        cancel=Cancel(),
    )


# --- the parts of a question


@pytest.mark.parametrize(
    ("question", "parts"),
    [
        (
            ASKED["c01"],
            [
                "We said we'd take the cheaper monitoring vendor if the quotes match.",
                "What monthly fee does the agreement set?",
            ],
        ),
        (
            ASKED["c03"],
            [
                "Which day did we decide the December release goes out",
                "does it fall in the release freeze?",
            ],
        ),
        (
            ASKED["c04"],
            [
                OUTAGE,
                "what credit does the monitoring agreement give when availability is below 99.5"
                " percent?",
            ],
        ),
        (
            ASKED["c05"],
            [RUNBOOK, "how soon does the handbook say a page must be acknowledged?"],
        ),
        (
            "We froze the schema but is the rate limit written down?",
            ["We froze the schema", "is the rate limit written down?"],
        ),
        # one part: not split
        (ASKED["c02"], []),
        (ASKED["c07"], []),
        ("Do we keep salt and pepper in the kitchen?", []),
        ("What did Sam and Will agree on the budget?", []),  # a name, not a helper verb
        ("", []),
        # a part under three words is left out, and one part left is not a split
        ("Hello there. How long did the outage last?", []),
        ("Who leads and why? How long did the outage last? What did it cost us?",
         ["How long did the outage last?", "What did it cost us?"]),
    ],
)  # fmt: skip
def test_question_parts(question: str, parts: list[str]) -> None:
    assert question_parts(question) == parts


# --- the part that passes


def test_the_meeting_half_brings_its_notes_and_its_lines(loaded: Loaded) -> None:
    """c04: half the question is about a document, so the whole misses the bar; the half about
    the outage passes, and the 47 minutes only the transcript holds come with its notes."""
    conn, ids = loaded
    meetings = meetings_in(conn, Scope())
    provider = outage_provider()
    embedder = Embedder(provider, "fake-embed")
    assert note_evidence(conn, meetings, ASKED["c04"], embedder, BUDGET) is None
    evidence = part_evidence(conn, meetings, ASKED["c04"], embedder, BUDGET)
    assert evidence is not None
    assert (evidence.source, evidence.read, evidence.searched) == ("notes", 8, 8)
    assert ids["m5"] in evidence.aliases.values()
    assert any("47 minutes" in evidence.texts[a] for a in evidence.texts if a.startswith("u:"))
    assert evidence.text.index("<notes>") < evidence.text.index("<lines>")
    assert estimate_tokens(lines_text(evidence)) <= PART_LINES_TOKENS


def test_every_part_is_embedded_in_one_request(loaded: Loaded) -> None:
    conn, _ = loaded
    meetings = meetings_in(conn, Scope())
    provider = outage_provider()
    embedder = Embedder(provider, "fake-embed")
    note_evidence(conn, meetings, ASKED["c04"], embedder, BUDGET)
    before = len(provider.embed_calls)
    part_evidence(conn, meetings, ASKED["c04"], embedder, BUDGET)
    parts, *windows = provider.embed_calls[before:]
    assert parts == [as_query(p, TOPIC_TASK) for p in question_parts(ASKED["c04"])]
    assert 1 <= len(windows) <= DETAIL_MEETINGS  # then the windows of each meeting read
    assert not any(TOPIC_TASK in text for call in windows for text in call)


def test_no_part_passing_gives_none(loaded: Loaded) -> None:
    conn, _ = loaded
    meetings = meetings_in(conn, Scope())
    question = "How many days is a refund open, and what espresso machine does the office have?"
    assert len(question_parts(question)) == 2
    assert part_evidence(conn, meetings, question, None, BUDGET, wider=meetings) is None
    assert part_evidence(conn, [], ASKED["c05"], None, BUDGET) is None  # no meeting in scope


def test_a_scope_that_may_widen_is_read_again_over_every_meeting(loaded: Loaded) -> None:
    """c05: the plan named the wrong meeting, so every meeting is looked at, and only when the
    caller gives them."""
    conn, ids = loaded
    wrong = meetings_in(conn, Scope(meeting_ids=(ids["m7"],)))
    every = meetings_in(conn, Scope())
    assert part_evidence(conn, wrong, ASKED["c05"], None, BUDGET) is None
    evidence = part_evidence(conn, wrong, ASKED["c05"], None, BUDGET, wider=every)
    assert evidence is not None
    assert evidence.searched == 8 and ids["m3"] in evidence.aliases.values()
    # the whole question is held to the bar there too, when it has only one part
    whole = f"{RUNBOOK}?"
    assert question_parts(whole) == []
    assert part_evidence(conn, wrong, whole, None, BUDGET) is None
    assert part_evidence(conn, wrong, whole, None, BUDGET, wider=every) is not None


def test_the_plans_scope_comes_first(loaded: Loaded) -> None:
    conn, ids = loaded
    right = meetings_in(conn, Scope(meeting_ids=(ids["m3"],)))
    every = meetings_in(conn, Scope())
    embedder = Embedder(Near("runbook", {RUNBOOK: 0.9}), "fake-embed")
    evidence = part_evidence(conn, right, ASKED["c05"], embedder, BUDGET, wider=every)
    assert evidence is not None
    assert (evidence.searched, evidence.read) == (1, 1)
    assert set(evidence.meeting_of.values()) == {ids["m3"]}


CREDIT = "what credit does the monitoring agreement give when availability is below 99.5 percent"


@pytest.fixture
def read_for(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """What the lines were looked for with: the part that gave the evidence, once a meeting."""
    found: list[str] = []
    real = grounded.excerpt_ids

    def spy(utterances: Any, question: str, *args: Any, **kwargs: Any) -> set[str]:
        found.append(question)
        return real(utterances, question, *args, **kwargs)

    monkeypatch.setattr(grounded, "excerpt_ids", spy)
    return found


@pytest.mark.parametrize(
    ("question", "outage", "credit"),
    [
        (f"{OUTAGE}, and {CREDIT}?", OUTAGE, f"{CREDIT}?"),
        (f"{CREDIT}, and how long did the outage last?", "how long did the outage last?", CREDIT),
    ],
)
def test_the_best_part_gives_the_evidence_whatever_the_order(
    loaded: Loaded, read_for: list[str], question: str, outage: str, credit: str
) -> None:
    """Both halves of c04 pass here: the one about the meeting scores best."""
    conn, _ = loaded
    assert set(question_parts(question)) == {outage, credit}
    embedder = Embedder(Near("outage", {outage: 0.9, credit: 0.88}), "fake-embed")
    meetings = meetings_in(conn, Scope())
    assert part_evidence(conn, meetings, credit, embedder, BUDGET, wider=meetings) is not None
    read_for.clear()
    assert part_evidence(conn, meetings, question, embedder, BUDGET) is not None
    assert set(read_for) == {outage}


def test_the_first_of_two_equal_parts_wins(loaded: Loaded, read_for: list[str]) -> None:
    conn, _ = loaded
    question = f"{RUNBOOK}, and who is writing the on-call runbook?"
    assert part_evidence(conn, meetings_in(conn, Scope()), question, None, BUDGET) is not None
    assert set(read_for) == {RUNBOOK}


def test_the_whole_question_comes_first_over_the_wider_meetings(
    loaded: Loaded, read_for: list[str]
) -> None:
    conn, ids = loaded
    wrong = meetings_in(conn, Scope(meeting_ids=(ids["m7"],)))
    every = meetings_in(conn, Scope())
    for whole, expected in ((0.9, ASKED["c04"]), (0.5, OUTAGE)):
        read_for.clear()
        embedder = Embedder(Near("outage", {ASKED["c04"]: whole, OUTAGE: 0.95}), "fake-embed")
        found = part_evidence(conn, wrong, ASKED["c04"], embedder, BUDGET, wider=every)
        assert found is not None and found.searched == 8
        assert set(read_for) == {expected}


def test_a_failed_embedding_uses_the_word_bar(loaded: Loaded) -> None:
    conn, _ = loaded
    meetings = meetings_in(conn, Scope())
    down = Embedder(Down([]), "fake-embed")
    assert note_evidence(conn, meetings, ASKED["c05"], down, BUDGET) is None
    by_words = part_evidence(conn, meetings, ASKED["c05"], None, BUDGET)
    assert by_words is not None
    assert part_evidence(conn, meetings, ASKED["c05"], down, BUDGET) == by_words


# --- one number for one meeting


def test_a_meetings_notes_and_lines_share_its_number(loaded: Loaded) -> None:
    conn, _ = loaded
    evidence = part_evidence(conn, meetings_in(conn, Scope()), ASKED["c05"], None, BUDGET)
    assert evidence is not None
    assert block_heads(evidence, "notes") == [f"m:{k}" for k in range(1, 9)]
    heads = block_heads(evidence, "lines")
    assert 1 <= len(heads) == len(set(heads)) <= DETAIL_MEETINGS
    for block in lines_text(evidence).split("\n\n"):
        head = block.split("\n")[1]
        [alias] = re.findall(r"^\[(m:\d+)\]", head)
        assert f"<notes>\n{head}\n" in evidence.text  # word for word the notes' own head
        for line in re.findall(r"^\[(u:\d+)\]", block, re.MULTILINE):
            assert evidence.meeting_of[line] == evidence.aliases[alias]


def test_lines_of_a_meeting_whose_note_did_not_fit_take_the_next_number(
    empty: sqlite3.Connection,
) -> None:
    said = ["The runbook is being written by Ravi."] * 8
    long = add_meeting(empty, "Long", filler("Ravi is writing the on-call runbook.", 1400), said)
    short = add_meeting(empty, "Short", ["Ravi started writing the on-call runbook."], said)
    meetings = meetings_in(empty, Scope())
    evidence = part_evidence(empty, meetings, ASKED["c05"], None, 1400)
    assert evidence is not None
    assert (evidence.read, evidence.searched) == (1, 2)
    assert block_heads(evidence, "notes") == ["m:1"] and evidence.aliases["m:1"] == short
    assert "m:2" not in evidence.aliases  # it has no note here to cite
    by_head = {
        re.findall(r"\[(m:\d+)\]", block)[0]: re.findall(r"\[(u:\d+)\]", block)
        for block in lines_text(evidence).split("\n\n")
    }
    assert {evidence.meeting_of[u] for u in by_head["m:1"]} == {short}
    assert {evidence.meeting_of[u] for u in by_head["m:2"]} == {long}


def test_notes_win_when_none_fits_beside_the_lines(empty: sqlite3.Connection) -> None:
    said = ["The runbook is being written by Ravi, who asked for two more days."] * 60
    add_meeting(empty, "Long", filler("Ravi is writing the on-call runbook.", 1400), said)
    meetings = meetings_in(empty, Scope())
    evidence = part_evidence(empty, meetings, ASKED["c05"], None, PART_LINES_TOKENS)
    assert evidence is not None and evidence.read == 1
    assert "<lines>" not in evidence.text and list(evidence.aliases) == ["m:1"]
    # a note too long for the whole budget leaves the lines alone
    alone = part_evidence(empty, meetings, ASKED["c05"], None, 1000)
    assert alone is not None
    assert (alone.source, alone.read, alone.searched) == ("lines", 1, 1)
    assert "<notes>" not in alone.text and alone.text.startswith("<lines>\n[m:1] Long")


# --- the budget


def full_passages() -> list[Hit]:
    text = "word " * 320
    return [Hit(f"c{k}", f"d{k}", "A.pdf", "pdf", k, "", 1, f"{k} {text}", 0.5) for k in range(6)]


def test_the_whole_evidence_fits_its_budget(empty: sqlite3.Connection) -> None:
    """Long notes, long transcripts, long titles and full passages: never past EVIDENCE_TOKENS,
    and the lines never past theirs."""
    said = ["The runbook is being written by Ravi, who asked for two more days."] * 80
    for k in range(6):
        points = filler("Ravi is writing the on-call runbook.", 900 + 100 * k)
        add_meeting(empty, f"Meeting {k} " + "about a great many things " * 8, points, said)
    hits = full_passages()
    budget = EVIDENCE_TOKENS - passage_cost(hits)
    meetings = meetings_in(empty, Scope())
    found = part_evidence(empty, meetings, ASKED["c05"], None, budget)
    assert found is not None and 0 < found.read < 6
    assert len(block_heads(found, "lines")) == DETAIL_MEETINGS
    assert PART_LINES_TOKENS * 0.7 < estimate_tokens(lines_text(found)) <= PART_LINES_TOKENS
    evidence = with_passages(found, hits, searched=6, documents=1)
    assert evidence is not None and len(evidence.passages) == len(fit_passages(hits))
    assert EVIDENCE_TOKENS * 0.7 < estimate_tokens(evidence.text) <= EVIDENCE_TOKENS


@pytest.mark.parametrize("count", [1, 2, 3, 5])
def test_a_details_lines_share_their_own_budget(empty: sqlite3.Connection, count: int) -> None:
    """Beside passages, and with no note reaching the topic bar, 2,400 tokens for one meeting,
    800 each for three (the most it reads)."""
    said = ["The runbook is being written by Ravi, who asked for two more days."] * 120
    for k in range(count):
        add_meeting(empty, f"Meeting {k}", ["The week was a quiet one."], said)
    meetings = meetings_in(empty, Scope())
    evidence = line_evidence(empty, meetings, RUNBOOK, None, BUDGET, within=PART_LINES_TOKENS)
    assert evidence is not None
    read = min(count, DETAIL_MEETINGS)
    assert (evidence.source, evidence.read, evidence.searched) == ("lines", read, count)
    share = PART_LINES_TOKENS // read
    for block in evidence.text.split("\n\n"):
        assert share * 0.6 < estimate_tokens(block) <= share
    small = line_evidence(empty, meetings, RUNBOOK, None, 900, within=PART_LINES_TOKENS)
    assert small is not None and estimate_tokens(small.text) <= 900  # never more than is left


@pytest.mark.parametrize("count", [1, 2, 3, 5])
def test_a_detail_whose_note_reaches_the_bar_gets_what_the_passages_leave(
    empty: sqlite3.Connection, count: int
) -> None:
    """One note about the runbook is enough, by the bar a topic has; the blocks, heads and all,
    still fit what full passages leave."""
    said = ["The runbook is being written by Ravi, who asked for two more days."] * 300
    title = "Meeting " + "about a great many things " * 8
    for k in range(count):
        point = "Ravi is writing the on-call runbook." if k == 0 else "The week was a quiet one."
        add_meeting(empty, title, [point], said)
    meetings = meetings_in(empty, Scope())
    evidence = line_evidence(empty, meetings, RUNBOOK, None, BUDGET, within=PART_LINES_TOKENS)
    assert evidence is not None and evidence.read == min(count, DETAIL_MEETINGS)
    share = min(DETAIL_WINDOW_TOKENS, BUDGET // evidence.read)
    for block in evidence.text.split("\n\n"):
        assert max(PART_LINES_TOKENS // evidence.read, share * 0.6) < estimate_tokens(block)
    assert estimate_tokens(evidence.text) <= BUDGET


def test_a_detail_with_no_meeting_in_scope_is_none(empty: sqlite3.Connection) -> None:
    assert line_evidence(empty, [], RUNBOOK, None, BUDGET, within=PART_LINES_TOKENS) is None


# --- the check


def test_points_cite_notes_lines_and_passages_together(loaded: Loaded) -> None:
    """A line's neighbours count beside notes and passages; a note's or a passage's never do."""
    conn, ids = loaded
    embedder = Embedder(outage_provider(), "fake-embed")
    found = part_evidence(conn, meetings_in(conn, Scope()), ASKED["c04"], embedder, BUDGET)
    credit = Hit("c-1", "doc-1", "Agreement.pdf", "pdf", 3, "", 1, "The credit is 25 percent.", 0.5)
    evidence = with_passages(found, [credit], searched=8, documents=1)
    assert evidence is not None
    fact = next(a for a, t in evidence.texts.items() if a.startswith("u:") and "47 minutes" in t)
    beside = f"u:{int(fact[2:]) - 2}"
    assert "roadmap" in evidence.texts[beside] and "47" not in evidence.texts[beside]
    note = next(a for a, mid in evidence.aliases.items() if mid == ids["m5"])
    both = "The outage lasted 47 minutes, and the credit is 25 percent."
    near = "The roadmap for the next few weeks follows an outage of 47 minutes."
    result = ask(
        evidence,
        (both, [fact, "d:1"]),
        (near, [beside]),
        ("The recent outage lasted 47 minutes.", [note]),  # its note does not say so
        ("The credit is 47 percent.", ["d:1"]),
    )
    assert [p.text for p in result.points] == [both, near]
    joint, neighbour = result.points
    assert (joint.meeting_ids, joint.utterance_ids) == ((ids["m5"],), (evidence.aliases[fact],))
    assert joint.passages == (CitedPassage("doc-1", "c-1", "Agreement.pdf", "pdf", 3, "", 1),)
    assert evidence.aliases[fact] in neighbour.utterance_ids
    assert (result.source, result.dropped) == ("notes", 2)


def test_logs_carry_counts_never_text(loaded: Loaded) -> None:
    conn, _ = loaded
    with capture_logs() as logs:
        part_evidence(conn, meetings_in(conn, Scope()), ASKED["c05"], None, BUDGET)
    [read] = [e for e in logs if e["event"] == "evidence_read"]
    assert (read["source"], read["read"], read["searched"]) == ("notes", 8, 8)
    assert 1 <= read["lines"] <= DETAIL_MEETINGS  # the meetings whose lines were read
    dumped = json.dumps(logs).lower()
    for word in ("runbook", "handbook", "ravi", "lee", "onboarding"):
        assert word not in dumped, word
