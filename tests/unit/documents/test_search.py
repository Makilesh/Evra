"""Finding the passages that answer a question, by words and meaning (made-up passages, a fake
embedding model chosen per text, no Ollama)."""

from __future__ import annotations

from collections.abc import Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from structlog.testing import capture_logs

from evra.documents import search as sr
from evra.documents.search import PASSAGE_TASK, DocumentIndex, Hit
from evra.llm.provider import LlmError
from evra.notes.semantic import Embedder, as_query
from evra.store.db import connect
from evra.store.documents import ChunkIn, DocumentStore
from evra.store.migrate import migrate

MODEL = "fake-embed"
DIM = 4
AXIS = {"a": 0, "b": 1, "c": 2, "d": 3}


def vec(axis: str, tilt: float = 0.0) -> list[float]:
    v = np.zeros(DIM, dtype=np.float32)
    v[AXIS[axis]] = 1.0
    v[(AXIS[axis] + 1) % DIM] = tilt
    return [float(x) for x in v / np.linalg.norm(v)]


class FakeProvider:
    """Embeds a question (by its text after "Query:") from `questions`, anything else from
    `texts`; `down` raises LlmError."""

    def __init__(self) -> None:
        self.questions: dict[str, list[float]] = {}
        self.down = False

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        if self.down:
            raise LlmError("engine down")
        return [self.questions[t.split("Query:", 1)[1]] for t in texts]


class Rig:
    def __init__(self, root: Path) -> None:
        self.db = root / "evra.db"
        with closing(connect(self.db)) as conn:
            migrate(conn)
        self.provider = FakeProvider()
        self.embedder = Embedder(self.provider, MODEL)  # type: ignore[arg-type]
        self.index = DocumentIndex(lambda: connect(self.db), lambda: MODEL)

    def document(
        self,
        name: str,
        passages: Sequence[tuple[int | None, str, str, str | None]],
        *,
        state: str = "ready",
    ) -> tuple[str, list[str]]:
        """(page, heading, text, vector axis or None) per passage; returns the document and
        passage ids."""
        with closing(connect(self.db)) as conn:
            store = DocumentStore(conn)
            doc = store.add(name=name, ext="pdf", sha256=name, size=1, pages=3, now=1)
            ids = store.replace_chunks(
                doc.id, [ChunkIn(i, p, h, t) for i, (p, h, t, _) in enumerate(passages)]
            )
            rows = [
                (cid, np.asarray(vec(a), dtype="<f4").tobytes())
                for cid, (_, _, _, a) in zip(ids, passages, strict=True)
                if a is not None
            ]
            store.set_vectors(MODEL, rows)
            store.set_state(doc.id, state)  # type: ignore[arg-type]
        self.index.invalidate()
        return doc.id, ids

    def ask(self, question: str, axis: str | None = None) -> list[Hit]:
        if axis is not None:
            self.provider.questions[question] = vec(axis)
        return self.index.search(question, self.embedder)


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def test_no_ready_document_returns_nothing(rig: Rig) -> None:
    rig.document("w", [(1, "", "The notice period is thirty days.", "a")], state="waiting")
    assert rig.index.ready() == 0
    assert rig.ask("notice period", "a") == []


def test_finds_by_words_when_no_vectors(rig: Rig) -> None:
    _, ids = rig.document(
        "c",
        [
            (1, "Term", "The notice period is thirty days.", None),
            (2, "Fees", "Payment is due within forty five days.", None),
        ],
    )
    hits = rig.index.search("notice period", None)
    assert [h.chunk_id for h in hits] == [ids[0]]
    assert hits[0].cosine is None and hits[0].page == 1 and hits[0].heading == "Term"
    assert hits[0].name == "c" and hits[0].ext == "pdf"


def test_words_only_needs_half_the_content_words(rig: Rig) -> None:
    rig.document("c", [(1, "", "The office is on the fourth floor.", None)])
    assert rig.index.search("notice period office", None) == []
    assert len(rig.index.search("notice office", None)) == 1


def test_finds_by_meaning_above_the_floor(rig: Rig) -> None:
    _, ids = rig.document(
        "c",
        [
            (1, "", "Staff may leave with a month of warning.", "a"),
            (2, "", "The cafeteria opens at nine.", "b"),
        ],
    )
    hits = rig.ask("how long to resign", "a")
    assert [h.chunk_id for h in hits] == [ids[0]]
    assert hits[0].cosine is not None and hits[0].cosine > 0.99


def test_below_the_floor_is_dropped(rig: Rig) -> None:
    rig.document("c", [(1, "", "Staff may leave with a month of warning.", "a")])
    assert rig.ask("parking permits", "c") == []


def test_at_most_two_per_page(rig: Rig) -> None:
    rig.document(
        "c",
        [(1, "", f"Notice period clause {w} applies here.", "a") for w in ("one", "two", "three")],
    )
    assert len(rig.ask("notice period", "a")) == 2


def test_near_duplicates_dropped(rig: Rig) -> None:
    rig.document(
        "c",
        [
            (1, "", "The notice period is thirty days.", "a"),
            (2, "", "The notice period is thirty days.", "a"),
            (3, "", "Holiday booking needs a manager to sign it off.", "a"),
        ],
    )
    hits = rig.ask("notice period", "a")
    assert [h.page for h in hits] == [1, 3]


def test_at_most_six(rig: Rig) -> None:
    words = [
        *("alpha", "bravo", "charlie", "delta", "echo"),
        *("foxtrot", "golf", "hotel", "india", "juliet"),
    ]
    rig.document("c", [(p, "", f"Topic {w} {w}s {w}ly.", "a") for p, w in enumerate(words, 1)])
    assert len(rig.ask("topic", "a")) == sr.MAX_PASSAGES == 6


def test_mid_read_chunks_without_vectors_still_found_by_words(rig: Rig) -> None:
    _, with_vectors = rig.document(
        "one", [(1, "", "Staff may leave with a month of warning.", "a")]
    )
    _, bare = rig.document("two", [(1, "", "The notice period for contractors is ten days.", None)])
    hits = rig.ask("notice period", "a")
    assert {h.chunk_id for h in hits} == {with_vectors[0], bare[0]}
    assert [h.cosine is None for h in hits if h.chunk_id == bare[0]] == [True]


def test_invalidate_rebuilds_the_matrix_after_remove(rig: Rig) -> None:
    doc, _ = rig.document("c", [(1, "", "Staff may leave with a month of warning.", "a")])
    assert len(rig.ask("how long to resign", "a")) == 1
    with closing(connect(rig.db)) as conn:
        DocumentStore(conn).remove(doc)
    rig.index.invalidate()
    assert rig.ask("how long to resign", "a") == []
    assert rig.index.ready() == 0


def test_embedding_failure_falls_back_to_words(rig: Rig) -> None:
    _, ids = rig.document(
        "c",
        [
            (1, "", "The notice period is thirty days.", "a"),
            (2, "", "Staff may leave with a month of warning.", "a"),
        ],
    )
    rig.provider.down = True
    with capture_logs() as logs:
        hits = rig.ask("notice period")
    assert [h.chunk_id for h in hits] == [ids[0]]
    assert hits[0].cosine is None
    assert any(e["event"] == "document_search_words_only" for e in logs)


def test_fts_query_survives_quotes_and_symbols(rig: Rig) -> None:
    rig.document("c", [(1, "", "Either party may end it, near the AND clause.", None)])
    assert isinstance(rig.index.search('what about "AND" OR NEAR( * ?', None), list)
    assert isinstance(rig.index.search('"notice" ^ - (', None), list)


def test_part_counts_passages_with_no_page_and_the_same_heading(rig: Rig) -> None:
    _, ids = rig.document(
        "t",
        [
            (None, "Pay", "Salary is paid monthly.", None),
            (None, "Leave", "Holiday booking needs approval.", None),
            (None, "Pay", "Bonus is paid yearly in March.", None),
        ],
    )
    hits = rig.index.search("bonus paid yearly", None)
    assert hits[0].chunk_id == ids[2] and hits[0].part == 2


def test_the_log_never_carries_the_question(rig: Rig) -> None:
    rig.document("c", [(1, "", "The notice period is thirty days.", "a")])
    with capture_logs() as logs:
        rig.ask("secretive notice period", "a")
    searched = [e for e in logs if e["event"] == "documents_searched"]
    assert len(searched) == 1 and {"fts", "vectors", "kept", "seconds"} <= searched[0].keys()
    assert "secretive" not in str(logs)
    assert as_query("x", PASSAGE_TASK).startswith("Instruct:")


@pytest.mark.parametrize(
    ("question", "passage"),
    [
        ("what was said about the meeting", "The meeting moved to Friday morning."),
        ("what was said about the meetings", "The meeting moved to Friday morning."),
        ("booked", "Her booking was confirmed on Monday."),
        ("when did we meet", "The meeting moved to Friday morning."),
        ("where do I park", "Parking is free after six in the evening."),
    ],
)
def test_words_with_short_stems_are_found(rig: Rig, question: str, passage: str) -> None:
    _, ids = rig.document("c", [(1, "", passage, None)])
    assert [h.chunk_id for h in rig.index.search(question, None)] == ids


def test_a_document_removed_mid_search_is_left_out(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Remove lands between reading the passages and reading their documents: the passages of
    the removed document are skipped, the rest are found, and nothing raises."""
    gone, _ = rig.document("gone", [(1, "", "The notice period is thirty days.", None)])
    _, kept = rig.document("kept", [(2, "", "The notice period is sixty days here.", None)])
    real = DocumentStore.chunks

    def chunks_then_remove(self: DocumentStore, ids: Sequence[str]) -> list[Any]:
        got = real(self, ids)
        with closing(connect(rig.db)) as conn:
            DocumentStore(conn).remove(gone)
        return got

    monkeypatch.setattr(DocumentStore, "chunks", chunks_then_remove)
    hits = rig.index.search("notice period", None)
    assert [h.chunk_id for h in hits] == kept


def test_names_are_the_ready_documents_newest_first(rig: Rig) -> None:
    assert rig.index.names() == []
    rig.document("Old.pdf", [(1, "", "Alpha.", None)])
    rig.document("Unread.pdf", [(1, "", "Beta.", None)], state="waiting")
    rig.document("New.pdf", [(1, "", "Gamma.", None)])
    assert rig.index.names() == ["New.pdf", "Old.pdf"]
