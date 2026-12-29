"""Documents and their passages: stored in SQLite, searchable by words (FTS5) and by vector."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from evra.store.db import connect
from evra.store.documents import ChunkIn, DocumentStore
from evra.store.migrate import migrate


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = connect(tmp_path / "evra.db")
    migrate(c)
    yield c
    c.close()


@pytest.fixture
def store(conn: sqlite3.Connection) -> DocumentStore:
    return DocumentStore(conn)


def _add(store: DocumentStore, name: str = "a.pdf", sha: str = "s1", now: int = 1000):  # type: ignore[no-untyped-def]
    return store.add(name=name, ext="pdf", sha256=sha, size=10, pages=3, now=now)


def _ready_with(store: DocumentStore, texts: list[str], name: str = "a.pdf", sha: str = "s1"):  # type: ignore[no-untyped-def]
    doc = _add(store, name, sha)
    ids = store.replace_chunks(
        doc.id, [ChunkIn(ordinal=i, page=i + 1, heading="H", text=t) for i, t in enumerate(texts)]
    )
    store.set_state(doc.id, "ready", read_at=2000)
    return doc, ids


def test_add_then_list_newest_first(store: DocumentStore) -> None:
    first = _add(store, "a.pdf", "s1", now=1000)
    second = _add(store, "b.pdf", "s2", now=2000)
    assert first.state == "waiting" and first.reason is None and first.read_at is None
    assert (first.bytes, first.pages, first.skipped_pages) == (10, 3, 0)
    assert [d.id for d in store.list()] == [second.id, first.id]
    assert store.get(first.id) == first
    assert store.get("nope") is None
    assert store.count() == 2 and store.ready_count() == 0
    assert store.next_waiting() == first


def test_by_sha_finds_a_duplicate(store: DocumentStore) -> None:
    doc = _add(store, sha="abc")
    assert store.by_sha("abc") == doc
    assert store.by_sha("other") is None


def test_replace_chunks_feeds_fts(store: DocumentStore) -> None:
    doc, ids = _ready_with(
        store, ["The notice period is thirty days.", "Several notices were sent.", "Unrelated."]
    )
    hits = store.match('"notice"', 30)
    assert {cid for cid, _ in hits} == {ids[0], ids[1]}
    chunk = store.chunks([ids[0]])[0]
    assert chunk.document_id == doc.id and chunk.page == 1 and chunk.heading == "H"
    # replacing drops the old passages from the index
    new_ids = store.replace_chunks(doc.id, [ChunkIn(0, None, "", "fresh start")])
    assert store.match('"notice"', 30) == []
    assert [cid for cid, _ in store.match('"fresh"', 30)] == new_ids


def test_fts_folds_diacritics(store: DocumentStore) -> None:
    _, ids = _ready_with(store, ["We met at the café."])
    assert [cid for cid, _ in store.match('"cafe"', 30)] == ids


def test_match_skips_documents_not_ready(store: DocumentStore) -> None:
    doc = _add(store)
    store.replace_chunks(doc.id, [ChunkIn(0, 1, "", "notice period")])
    assert store.match('"notice"', 30) == []
    store.set_state(doc.id, "ready")
    assert len(store.match('"notice"', 30)) == 1
    store.set_state(doc.id, "failed", reason="damaged")
    assert store.match('"notice"', 30) == []
    assert store.get(doc.id).reason == "damaged"  # type: ignore[union-attr]


def test_vectors_round_trip(store: DocumentStore) -> None:
    _, ids = _ready_with(store, ["one", "two"])
    dim = 4
    rows = [
        (ids[0], np.array([1, 0, 0, 0], dtype="<f4").tobytes()),
        (ids[1], np.array([0, 1, 0, 0], dtype="<f4").tobytes()),
    ]
    store.set_vectors("m1", rows)
    got_ids, blob = store.vectors("m1")
    assert got_ids == ids
    assert np.frombuffer(blob, dtype="<f4").reshape(2, dim).shape == (2, dim)
    assert store.vectors("other") == ([], b"")


def test_stale_chunks_after_model_change(store: DocumentStore) -> None:
    doc, ids = _ready_with(store, ["one", "two"])
    assert [(c.id, n) for c, n in store.stale_chunks("m1", 10)] == [
        (ids[0], "a.pdf"),
        (ids[1], "a.pdf"),
    ]
    vec = np.zeros(4, dtype="<f4").tobytes()
    store.set_vectors("m1", [(ids[0], vec), (ids[1], vec)])
    assert store.stale_chunks("m1", 10) == []
    assert len(store.stale_chunks("m2", 10)) == 2
    assert len(store.stale_chunks("m2", 1)) == 1
    # a document that is not ready has no stale chunks to embed
    store.set_state(doc.id, "reading")
    assert store.stale_chunks("m2", 10) == []
    store.set_embed_model(doc.id, "m1")
    assert store.get(doc.id).embed_model == "m1"  # type: ignore[union-attr]


def test_remove_deletes_chunks_and_fts_rows(store: DocumentStore, conn: sqlite3.Connection) -> None:
    doc, ids = _ready_with(store, ["notice period"])
    store.remove(doc.id)
    assert store.get(doc.id) is None
    assert store.chunks(ids) == []
    assert store.match('"notice"', 30) == []
    assert conn.execute("SELECT count(*) FROM chunk").fetchone()[0] == 0
    assert (
        conn.execute("SELECT count(*) FROM chunk_fts WHERE chunk_fts MATCH 'notice'").fetchone()[0]
        == 0
    )


def test_requeue_reading_on_restart(store: DocumentStore) -> None:
    a = _add(store, "a.pdf", "s1")
    b = _add(store, "b.pdf", "s2")
    store.set_state(a.id, "reading")
    assert store.requeue_reading() == (1, 0)
    assert store.get(a.id).state == "waiting"  # type: ignore[union-attr]
    assert store.get(b.id).state == "waiting"  # type: ignore[union-attr]
    assert store.next_waiting().id == a.id  # type: ignore[union-attr]


def test_a_document_interrupted_twice_mid_read_fails_damaged(store: DocumentStore) -> None:
    """The first start that finds a document left Reading puts it back marked; the second one
    fails it as damaged, so one file that never finishes (or crashes the app) cannot come back
    at every start."""
    doc = _add(store)
    store.set_state(doc.id, "reading")
    assert store.requeue_reading() == (1, 0)
    got = store.get(doc.id)
    assert got is not None and (got.state, got.reason) == ("waiting", "interrupted")
    store.set_state(doc.id, "reading", reason=got.reason)  # the reader keeps the mark
    assert store.requeue_reading() == (0, 1)
    got = store.get(doc.id)
    assert got is not None and (got.state, got.reason) == ("failed", "damaged")
    assert store.next_waiting() is None


def test_a_read_that_finishes_clears_the_interrupted_mark(store: DocumentStore) -> None:
    doc = _add(store)
    store.set_state(doc.id, "reading")
    store.requeue_reading()
    store.set_state(doc.id, "reading", reason="interrupted")
    store.set_state(doc.id, "ready", read_at=2000)
    got = store.get(doc.id)
    assert got is not None and (got.state, got.reason) == ("ready", None)


def test_put_back_waiting_keeps_the_mark(store: DocumentStore) -> None:
    """A read that let go cleanly (Evra closing) goes back to Waiting as it was: neither marked
    nor cleared."""
    doc = _add(store)
    other = _add(store, "b.pdf", "s2")
    store.set_state(doc.id, "reading", reason="interrupted")
    store.put_back_waiting(doc.id)
    store.put_back_waiting(other.id)  # not Reading: left as it is
    store.put_back_waiting("gone")  # removed: touches nothing
    got = store.get(doc.id)
    assert got is not None and (got.state, got.reason) == ("waiting", "interrupted")
    assert store.get(other.id).state == "waiting"  # type: ignore[union-attr]


def test_writes_for_a_removed_document_touch_nothing(
    store: DocumentStore, conn: sqlite3.Connection
) -> None:
    """Remove no longer waits out a stuck read, so a reader may write after the delete: the
    foreign key refuses passages, and every other write is an UPDATE by id that finds no row."""
    doc, ids = _ready_with(store, ["Notice period is thirty days."])
    store.remove(doc.id)
    with pytest.raises(sqlite3.IntegrityError):
        store.replace_chunks(doc.id, [ChunkIn(ordinal=0, page=1, heading="", text="late")])
    store.set_state(doc.id, "ready", read_at=3000)
    store.set_vectors("m", [(ids[0], b"\0" * 32)])
    store.set_embed_model(doc.id, "m")
    store.put_back_waiting(doc.id)
    assert store.get(doc.id) is None
    assert conn.execute("SELECT count(*) FROM document").fetchone()[0] == 0
    assert conn.execute("SELECT count(*) FROM chunk").fetchone()[0] == 0


def test_document_chunks_in_order(store: DocumentStore) -> None:
    doc, ids = _ready_with(store, ["one", "two", "three"])
    _ready_with(store, ["other"], name="b.pdf", sha="s2")
    assert [c.id for c in store.document_chunks(doc.id)] == ids
    assert store.document_chunks("nope") == []


def test_finish_embedding_sets_only_documents_with_nothing_stale(store: DocumentStore) -> None:
    done, done_ids = _ready_with(store, ["one", "two"])
    half, half_ids = _ready_with(store, ["three", "four"], name="b.pdf", sha="s2")
    waiting = _add(store, "c.pdf", "s3")
    vec = np.zeros(4, dtype="<f4").tobytes()
    store.set_vectors("m1", [(done_ids[0], vec), (done_ids[1], vec), (half_ids[0], vec)])
    assert store.finish_embedding("m1") == 1
    assert store.get(done.id).embed_model == "m1"  # type: ignore[union-attr]
    assert store.get(half.id).embed_model is None  # type: ignore[union-attr]
    assert store.get(waiting.id).embed_model is None  # type: ignore[union-attr]
    assert store.finish_embedding("m1") == 0  # already set


def test_ready_names_are_the_ready_documents_newest_first(store: DocumentStore) -> None:
    for n, (name, state) in enumerate(
        [("old.pdf", "ready"), ("mid.pdf", "reading"), ("new.pdf", "ready"), ("bad.pdf", "failed")]
    ):
        doc = _add(store, name=name, sha=name, now=1000 + n)
        store.set_state(doc.id, state)  # type: ignore[arg-type]
    assert store.ready_names() == ["new.pdf", "old.pdf"]
