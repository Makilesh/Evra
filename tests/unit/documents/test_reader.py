"""The reading job: one document at a time, giving way while Evra is busy (made-up files, fake
embedding model, no Ollama)."""

from __future__ import annotations

import hashlib
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from structlog.testing import capture_logs

from evra.config import LlmSettings
from evra.documents import reader as rd
from evra.documents.reader import Reader
from evra.llm.provider import LlmError
from evra.paths import AppPaths
from evra.services import documents as docsvc
from evra.services.documents import DocumentService
from evra.store.db import connect
from evra.store.documents import ChunkIn, Document, DocumentStore
from evra.store.migrate import migrate
from tools.document_files import make_pdf

PAGE = "Notice period is {n} days for either party, and payment is due within 45 days."
WAIT_S = 10.0


def unit_vector(text: str) -> list[float]:
    raw = np.frombuffer(hashlib.sha256(text.encode("utf-8")).digest(), dtype=np.uint8)
    v = raw[:8].astype(np.float32) + 1.0
    return [float(x) for x in v / np.linalg.norm(v)]


class FakeEmbed:
    """Returns unit vectors from a hash; `down` makes it raise LlmError, `fail_after` lets that
    many calls through first."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.down = False
        self.fail_after: int | None = None

    def __call__(self, texts: Sequence[str]) -> list[list[float]]:
        if self.down or (self.fail_after is not None and len(self.calls) >= self.fail_after):
            raise LlmError("engine down")
        self.calls.append(list(texts))
        return [unit_vector(t) for t in texts]


class Harness:
    def __init__(self, root: Path) -> None:
        self.db = root / "evra.db"
        with closing(connect(self.db)) as conn:
            migrate(conn)
        self.docs_dir = root / "documents"
        self.docs_dir.mkdir()
        self.embed = FakeEmbed()
        self.model = "fake-embed"
        self.busy_flag = False
        self.busy_calls = 0
        self.busy_hook: Callable[[], bool] | None = None
        self.progress: list[tuple[str, str, int, int]] = []
        self.progress_hook: Callable[[str, str, int, int], None] | None = None
        self.changes = 0
        self.cond = threading.Condition()
        self.reader = Reader(
            connect=lambda: connect(self.db),
            copy_path=self.copy_path,
            embed=self.embed,
            embed_model=lambda: self.model,
            busy=self.busy,
            on_change=self.on_change,
            on_progress=self.on_progress,
            now=lambda: 5000,
        )

    def copy_path(self, doc: Document) -> Path:
        return self.docs_dir / f"{doc.id}.{doc.ext}"

    def busy(self) -> bool:
        self.busy_calls += 1
        if self.busy_hook is not None:
            return self.busy_hook()
        return self.busy_flag

    def on_change(self) -> None:
        with self.cond:
            self.changes += 1
            self.cond.notify_all()

    def on_progress(self, doc_id: str, stage: str, done: int, total: int) -> None:
        with self.cond:
            self.progress.append((doc_id, stage, done, total))
            self.cond.notify_all()
        if self.progress_hook is not None:
            self.progress_hook(doc_id, stage, done, total)

    def wait_until(self, check: Callable[[], bool]) -> None:
        with self.cond:
            assert self.cond.wait_for(check, timeout=WAIT_S), "timed out"

    def add_pdf(self, pages: Sequence[str | None], name: str = "Contract.pdf") -> Document:
        with closing(connect(self.db)) as conn:
            store = DocumentStore(conn)
            doc = store.add(
                name=name,
                ext="pdf",
                sha256=f"sha-{store.count()}",
                size=1,
                pages=len(pages),
                now=1000 + store.count(),
            )
        make_pdf(self.copy_path(doc), pages)
        return doc

    def get(self, doc_id: str) -> Document | None:
        with closing(connect(self.db)) as conn:
            return DocumentStore(conn).get(doc_id)

    def chunk_rows(self, doc_id: str) -> list[sqlite3.Row]:
        with closing(connect(self.db)) as conn:
            return list(
                conn.execute(
                    "SELECT id, vector, embed_model FROM chunk WHERE document_id = ?"
                    " ORDER BY ordinal",
                    (doc_id,),
                )
            )

    def state(self, doc_id: str) -> str | None:
        doc = self.get(doc_id)
        return None if doc is None else doc.state


def pages(n: int) -> list[str | None]:
    return [PAGE.format(n=i) for i in range(1, n + 1)]


@pytest.fixture
def h(tmp_path: Path) -> Iterator[Harness]:
    harness = Harness(tmp_path)
    yield harness
    harness.reader.stop()
    assert not harness.reader.is_alive()


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rd, "BUSY_POLL_S", 0.01)
    monkeypatch.setattr(rd, "YIELD_S", 0.0)


def test_constants() -> None:
    assert rd.EMBED_BATCH == 32
    assert rd.FILL_EVERY_S == 300.0


def test_reads_a_pdf_to_ready_with_vectors(h: Harness) -> None:
    doc = h.add_pdf(pages(2))
    h.reader.read_one(doc)
    got = h.get(doc.id)
    assert got is not None
    assert (got.state, got.reason, got.read_at, got.skipped_pages) == ("ready", None, 5000, 0)
    assert got.embed_model == "fake-embed"
    rows = h.chunk_rows(doc.id)
    assert len(rows) == 2
    for row in rows:
        assert row["embed_model"] == "fake-embed"
        vec = np.frombuffer(row["vector"], dtype="<f4")
        assert vec.shape == (8,)
        assert abs(float(np.linalg.norm(vec)) - 1.0) < 1e-5
    (batch,) = h.embed.calls
    assert batch[0].startswith("Contract.pdf · p. 1\n")
    assert batch[1].startswith("Contract.pdf · p. 2\n")


def test_skipped_pages_are_counted(h: Harness) -> None:
    doc = h.add_pdf([PAGE.format(n=1), None, PAGE.format(n=3)])
    h.reader.read_one(doc)
    got = h.get(doc.id)
    assert got is not None
    assert (got.state, got.skipped_pages) == ("ready", 1)
    assert len(h.chunk_rows(doc.id)) == 2


def test_a_file_with_no_text_fails_no_text(h: Harness) -> None:
    doc = h.add_pdf([None, None])
    h.reader.read_one(doc)
    got = h.get(doc.id)
    assert got is not None
    assert (got.state, got.reason) == ("failed", "no_text")
    assert h.chunk_rows(doc.id) == []
    assert h.embed.calls == []


def test_damaged_copy_fails_damaged(h: Harness) -> None:
    doc = h.add_pdf(pages(1))
    h.copy_path(doc).write_bytes(b"this is not a pdf at all")
    h.reader.read_one(doc)
    got = h.get(doc.id)
    assert got is not None
    assert (got.state, got.reason) == ("failed", "damaged")


def test_an_unexpected_error_fails_damaged_logged_by_type(h: Harness) -> None:
    doc = h.add_pdf(pages(1), name="Secret plans.pdf")

    def broken(texts: Sequence[str]) -> list[list[float]]:
        raise RuntimeError("Secret plans.pdf has a passage")

    h.reader._embed = broken
    with capture_logs() as logs:
        h.reader.read_one(doc)
    got = h.get(doc.id)
    assert got is not None
    assert (got.state, got.reason) == ("failed", "damaged")
    failed = [e for e in logs if e["event"] == "document_failed"]
    assert failed == [
        {
            "event": "document_failed",
            "id": doc.id,
            "reason": "damaged",
            "kind": "RuntimeError",
            "log_level": "warning",
        }
    ]
    assert "Secret" not in repr(logs)


def test_logs_carry_counts_never_the_name(h: Harness) -> None:
    doc = h.add_pdf(pages(3), name="Secret plans.pdf")
    with capture_logs() as logs:
        h.reader.read_one(doc)
    (read,) = [e for e in logs if e["event"] == "document_read"]
    assert (read["id"], read["pages"], read["skipped"], read["passages"]) == (doc.id, 3, 0, 3)
    assert isinstance(read["seconds"], float)
    assert "Secret" not in repr(logs)
    assert "Notice" not in repr(logs)


def test_waits_while_busy_then_goes_on(h: Harness) -> None:
    answers = iter([True, True])
    h.busy_hook = lambda: next(answers, False)
    doc = h.add_pdf(pages(2))
    h.reader.read_one(doc)
    assert h.state(doc.id) == "ready"
    assert h.busy_calls >= 3


def test_embedding_down_leaves_it_ready_words_only(h: Harness) -> None:
    h.embed.down = True
    doc = h.add_pdf(pages(2))
    with capture_logs() as logs:
        h.reader.read_one(doc)
    got = h.get(doc.id)
    assert got is not None
    assert (got.state, got.embed_model) == ("ready", None)
    assert all(r["vector"] is None for r in h.chunk_rows(doc.id))
    words_only = [e for e in logs if e["event"] == "document_words_only"]
    assert words_only == [{"event": "document_words_only", "id": doc.id, "log_level": "info"}]
    # understanding ends, with nothing understood: the window stops showing it
    assert h.progress[-2:] == [(doc.id, "understanding", 0, 2), (doc.id, "done", 0, 2)]


def test_embedding_failing_part_way_keeps_what_was_stored(h: Harness) -> None:
    h.embed.fail_after = 1
    doc = h.add_pdf(pages(rd.EMBED_BATCH + 3))
    h.reader.read_one(doc)
    got = h.get(doc.id)
    assert got is not None
    assert (got.state, got.embed_model) == ("ready", None)
    rows = h.chunk_rows(doc.id)
    assert len(rows) == rd.EMBED_BATCH + 3
    assert sum(r["vector"] is not None for r in rows) == rd.EMBED_BATCH
    total = rd.EMBED_BATCH + 3
    assert h.progress[-1] == (doc.id, "done", rd.EMBED_BATCH, total)


def test_fill_after_engine_returns(h: Harness) -> None:
    h.embed.down = True
    doc = h.add_pdf(pages(3))
    h.reader.read_one(doc)
    h.embed.down = False
    with capture_logs() as logs:
        h.reader.fill()
    got = h.get(doc.id)
    assert got is not None
    assert got.embed_model == "fake-embed"
    assert all(r["embed_model"] == "fake-embed" for r in h.chunk_rows(doc.id))
    assert [e["count"] for e in logs if e["event"] == "documents_filled"] == [1]
    # The texts sent are the same as a first read sends.
    (batch,) = h.embed.calls
    assert batch[2].startswith("Contract.pdf · p. 3\n")


def test_fill_stops_when_embedding_fails_and_sets_only_finished_documents(h: Harness) -> None:
    h.embed.down = True
    first = h.add_pdf(pages(2), name="a.pdf")
    second = h.add_pdf(pages(rd.EMBED_BATCH + 2), name="b.pdf")
    h.reader.read_one(first)
    h.reader.read_one(second)
    h.embed.down = False
    h.embed.fail_after = 1  # one batch of 32: all of a.pdf and 30 of b.pdf
    h.reader.fill()
    a, b = h.get(first.id), h.get(second.id)
    assert a is not None and b is not None
    assert (a.embed_model, b.embed_model) == ("fake-embed", None)
    assert sum(r["vector"] is not None for r in h.chunk_rows(second.id)) == rd.EMBED_BATCH - 2


def test_new_embedding_model_reembeds(h: Harness) -> None:
    doc = h.add_pdf(pages(3))
    h.reader.read_one(doc)
    h.model = "other-embed"
    h.embed.calls.clear()
    h.reader.fill()
    got = h.get(doc.id)
    assert got is not None
    assert got.embed_model == "other-embed"
    assert [r["embed_model"] for r in h.chunk_rows(doc.id)] == ["other-embed"] * 3
    assert sum(len(c) for c in h.embed.calls) == 3


def test_part_counts_passages_under_the_same_heading(h: Harness) -> None:
    with closing(connect(h.db)) as conn:
        store = DocumentStore(conn)
        doc = store.add(name="notes.txt", ext="txt", sha256="t", size=1, pages=0, now=1)
        store.replace_chunks(
            doc.id,
            [
                ChunkIn(ordinal=0, page=None, heading="", text="one"),
                ChunkIn(ordinal=1, page=None, heading="", text="two"),
            ],
        )
        store.set_state(doc.id, "ready")
    h.reader.fill()
    (batch,) = h.embed.calls
    assert batch == ["notes.txt · Part 1\none", "notes.txt · Part 2\ntwo"]


def test_progress_reports_pages_then_understanding(h: Harness) -> None:
    doc = h.add_pdf(pages(3))
    h.reader.read_one(doc)
    assert h.progress == [
        (doc.id, "reading", 1, 3),
        (doc.id, "reading", 2, 3),
        (doc.id, "reading", 3, 3),
        (doc.id, "understanding", 0, 3),
        (doc.id, "understanding", 3, 3),
        (doc.id, "done", 3, 3),
    ]


def test_cancel_from_progress_on_the_reading_thread_stops_at_once(h: Harness) -> None:
    doc = h.add_pdf(pages(6))

    def hook(doc_id: str, stage: str, done: int, total: int) -> None:
        if stage == "reading" and done == 2:
            h.reader.cancel(doc_id)  # same thread: marks it and returns

    h.progress_hook = hook
    h.reader.read_one(doc)
    assert [p[2] for p in h.progress] == [1, 2]
    assert h.state(doc.id) == "reading"
    assert h.chunk_rows(doc.id) == []
    assert h.embed.calls == []


def test_cancel_mid_read_writes_nothing_after_remove(h: Harness) -> None:
    first = h.add_pdf(pages(6), name="a.pdf")
    second = h.add_pdf(pages(2), name="b.pdf")
    at_page_2 = threading.Event()

    def hook(doc_id: str, stage: str, done: int, total: int) -> None:
        if doc_id == first.id and stage == "reading" and done == 2:
            h.busy_flag = True  # hold the reader at its next page until it is cancelled
            at_page_2.set()

    h.progress_hook = hook
    h.reader.start()
    assert at_page_2.wait(WAIT_S)
    h.reader.cancel(first.id)  # returns once the reader has let go
    assert h.chunk_rows(first.id) == []
    with closing(connect(h.db)) as conn:
        DocumentStore(conn).remove(first.id)
    h.busy_flag = False
    h.reader.wake()
    h.wait_until(lambda: (second.id, "understanding", 2, 2) in h.progress)
    h.reader.stop()
    assert not h.reader.is_alive()
    assert h.get(first.id) is None
    with closing(connect(h.db)) as conn:
        left = conn.execute(
            "SELECT count(*) FROM chunk WHERE document_id = ?", (first.id,)
        ).fetchone()[0]
    assert left == 0
    assert h.state(second.id) == "ready"
    assert [p[2] for p in h.progress if p[0] == first.id] == [1, 2]
    assert all(not any(t.startswith("a.pdf") for t in c) for c in h.embed.calls)


def test_cancel_waits_for_the_reader_to_let_go(h: Harness) -> None:
    doc = h.add_pdf(pages(4))
    at_page_2 = threading.Event()
    go = threading.Event()

    def hook(doc_id: str, stage: str, done: int, total: int) -> None:
        if stage == "reading" and done == 2:
            at_page_2.set()
            assert go.wait(WAIT_S)  # the reader is inside a callback, not at a check

    h.progress_hook = hook
    h.reader.start()
    assert at_page_2.wait(WAIT_S)
    canceller = threading.Thread(target=h.reader.cancel, args=(doc.id,), daemon=True)
    canceller.start()
    canceller.join(0.2)
    assert canceller.is_alive()  # still waiting: the reader has not let go yet
    go.set()
    canceller.join(WAIT_S)
    assert not canceller.is_alive()
    assert [p[2] for p in h.progress if p[0] == doc.id] == [1, 2]
    assert h.chunk_rows(doc.id) == []
    h.reader.stop()
    assert not h.reader.is_alive()


def test_cancel_with_a_limit_returns_while_the_reader_is_stuck(h: Harness) -> None:
    """A page or an engine call that never ends: cancel gives up after its limit and says so,
    and the reader still lets go (writing nothing) once it gets past it."""
    doc = h.add_pdf(pages(4))
    at_page_2 = threading.Event()
    go = threading.Event()

    def hook(doc_id: str, stage: str, done: int, total: int) -> None:
        if stage == "reading" and done == 2:
            at_page_2.set()
            assert go.wait(WAIT_S)  # stuck inside the page, not at a check

    h.progress_hook = hook
    h.reader.start()
    assert at_page_2.wait(WAIT_S)
    started = time.monotonic()
    assert h.reader.cancel(doc.id, timeout=0.2) is False
    assert 0.2 <= time.monotonic() - started < 0.2 + 2.0
    go.set()
    assert h.reader.cancel(doc.id, timeout=WAIT_S) is True
    assert h.chunk_rows(doc.id) == []
    assert h.embed.calls == []
    assert h.reader.cancel("not-read", timeout=0.0) is True


def test_a_read_let_go_for_closing_goes_back_to_waiting(h: Harness) -> None:
    """Closing Evra mid-read is not an interruption: the reader lets go, and the document goes
    back to Waiting so the next start reads it as new, without the twice-interrupted mark."""
    doc = h.add_pdf(pages(4))
    at_page_2 = threading.Event()

    def hook(doc_id: str, stage: str, done: int, total: int) -> None:
        if stage == "reading" and done == 2:
            h.busy_flag = True  # the reader waits at its next page
            at_page_2.set()

    h.progress_hook = hook
    h.reader.start()
    assert at_page_2.wait(WAIT_S)
    h.reader.stop()
    assert not h.reader.is_alive()
    got = h.get(doc.id)
    assert got is not None and (got.state, got.reason) == ("waiting", None)
    assert h.chunk_rows(doc.id) == []


def test_the_reader_keeps_the_interrupted_mark_while_reading(h: Harness) -> None:
    doc = h.add_pdf(pages(2))
    with closing(connect(h.db)) as conn:
        store = DocumentStore(conn)
        store.set_state(doc.id, "reading")
        store.requeue_reading()
    seen: list[tuple[str, str | None]] = []

    def hook(doc_id: str, stage: str, done: int, total: int) -> None:
        if stage == "reading" and done == 1:
            got = h.get(doc_id)
            assert got is not None
            seen.append((got.state, got.reason))

    h.progress_hook = hook
    marked = h.get(doc.id)
    assert marked is not None
    h.reader.read_one(marked)
    assert seen == [("reading", "interrupted")]
    got = h.get(doc.id)
    assert got is not None and (got.state, got.reason) == ("ready", None)


def test_cancel_of_a_document_not_being_read_returns_at_once(h: Harness) -> None:
    doc = h.add_pdf(pages(1))
    h.reader.cancel(doc.id)
    h.reader.read_one(doc)  # a cancel that came before the read does not stick
    assert h.state(doc.id) == "ready"


def test_a_removed_document_mid_read_stops_quietly(h: Harness) -> None:
    doc = h.add_pdf(pages(3))

    def hook(doc_id: str, stage: str, done: int, total: int) -> None:
        if stage == "reading" and done == 3:
            with closing(connect(h.db)) as conn:
                DocumentStore(conn).remove(doc_id)

    h.progress_hook = hook
    with capture_logs() as logs:
        h.reader.read_one(doc)
    assert h.get(doc.id) is None
    assert h.chunk_rows(doc.id) == []
    assert [e for e in logs if e["event"] == "document_failed"] == []
    assert h.embed.calls == []


def test_runs_waiting_documents_in_order_on_the_thread(h: Harness) -> None:
    first = h.add_pdf(pages(1), name="a.pdf")
    second = h.add_pdf(pages(1), name="b.pdf")
    h.reader.start()
    h.wait_until(lambda: (second.id, "understanding", 1, 1) in h.progress)
    h.reader.stop()
    assert not h.reader.is_alive()
    assert [p[0] for p in h.progress if p[1] == "reading"] == [first.id, second.id]
    assert h.state(first.id) == h.state(second.id) == "ready"


def test_an_unexpected_error_does_not_stop_the_thread(h: Harness) -> None:
    first = h.add_pdf(pages(1), name="a.pdf")
    second = h.add_pdf(pages(1), name="b.pdf")
    real = h.copy_path

    def copy_path(doc: Document) -> Path:
        if doc.id == first.id:
            raise RuntimeError("boom")
        return real(doc)

    h.reader._copy_path = copy_path
    h.reader.start()
    h.wait_until(lambda: (second.id, "understanding", 1, 1) in h.progress)
    h.reader.stop()
    assert not h.reader.is_alive()
    got = h.get(first.id)
    assert got is not None
    assert (got.state, got.reason) == ("failed", "damaged")
    assert h.state(second.id) == "ready"


def test_wake_runs_a_fill(h: Harness) -> None:
    h.embed.down = True
    doc = h.add_pdf(pages(2))
    h.reader.read_one(doc)
    h.reader.start()
    # The pass at start fails (engine down); the reader then waits for the next wake.
    assert h.reader.idle.wait(WAIT_S)
    h.embed.down = False
    h.reader.wake()
    h.wait_until(lambda: h.get(doc.id).embed_model == "fake-embed")  # type: ignore[union-attr]
    h.reader.stop()
    assert not h.reader.is_alive()


def test_stop_interrupts_the_idle_wait(h: Harness) -> None:
    h.reader.start()
    assert h.reader.idle.wait(WAIT_S)
    started = time.monotonic()
    h.reader.stop()
    assert not h.reader.is_alive()
    assert time.monotonic() - started < 5.0


def test_stop_does_not_wait_long_on_a_hung_engine(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rd, "STOP_WAIT_S", 0.2)
    in_embed = threading.Event()
    release = threading.Event()

    def hung(texts: Sequence[str]) -> list[list[float]]:
        in_embed.set()
        release.wait(WAIT_S)
        return [unit_vector(t) for t in texts]

    h.reader._embed = hung
    doc = h.add_pdf(pages(2))
    h.reader.start()
    assert in_embed.wait(WAIT_S)
    started = time.monotonic()
    with capture_logs() as logs:
        h.reader.stop()
    assert time.monotonic() - started < 0.2 + 2.0
    assert h.reader.is_alive()  # still inside the engine call; a daemon, so it never holds the app
    assert [e for e in logs if e["event"] == "documents_reader_left"] == [
        {"event": "documents_reader_left", "log_level": "info"}
    ]
    release.set()
    thread = h.reader._thread
    assert thread is not None
    thread.join(WAIT_S)
    assert not h.reader.is_alive()
    # The engine's late answer is not stored: the reader was stopping.
    assert all(r["vector"] is None for r in h.chunk_rows(doc.id))


def test_stop_while_busy_writes_nothing(h: Harness) -> None:
    h.busy_flag = True
    asked = threading.Event()

    def busy() -> bool:
        asked.set()
        return True

    h.busy_hook = busy
    doc = h.add_pdf(pages(2))
    h.reader.start()
    assert asked.wait(WAIT_S)
    h.reader.stop()
    assert not h.reader.is_alive()
    assert h.state(doc.id) == "waiting"
    assert h.chunk_rows(doc.id) == []


# -- through the service ------------------------------------------------------------------------


class FakeProvider:
    def __init__(self, embed: FakeEmbed) -> None:
        self._embed = embed
        self.models: list[str] = []

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        self.models.append(model)
        return self._embed(texts)


class ServiceHarness:
    def __init__(self, root: Path, *, start_reader: bool = True) -> None:
        self.paths = AppPaths.under(root / "app")
        self.paths.ensure()
        with closing(connect(self.paths.db_path)) as conn:
            migrate(conn)
        self.fake = FakeEmbed()
        self.provider = FakeProvider(self.fake)
        self.recording = False
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.cond = threading.Condition()
        self.svc = DocumentService(
            paths=self.paths,
            emit=self.emit,
            llm=LlmSettings,
            recording_busy=lambda: self.recording,
            note_busy=lambda: False,
            provider_factory=lambda _s: self.provider,  # type: ignore[arg-type,return-value]
            start_reader=start_reader,
        )

    def emit(self, name: str, payload: dict[str, Any]) -> None:
        with self.cond:
            self.events.append((name, dict(payload)))
            self.cond.notify_all()

    def wait_until(self, check: Callable[[], bool]) -> None:
        with self.cond:
            assert self.cond.wait_for(check, timeout=WAIT_S), "timed out"


@pytest.fixture
def s(tmp_path: Path) -> Iterator[ServiceHarness]:
    harness = ServiceHarness(tmp_path)
    yield harness
    harness.svc.shutdown()
    assert not harness.svc.reader.is_alive()


def _progress(s: ServiceHarness, doc_id: str) -> list[tuple[str, int, int]]:
    return [
        (p["stage"], p["done"], p["total"])
        for name, p in s.events
        if name == "documents.progress" and p["id"] == doc_id
    ]


def test_service_reads_an_added_document(s: ServiceHarness, tmp_path: Path) -> None:
    src = make_pdf(tmp_path / "Contract.pdf", pages(2))
    (doc_id,) = s.svc.add([str(src)])["added"]
    s.wait_until(lambda: ("understanding", 2, 2) in _progress(s, doc_id))
    s.svc.shutdown()
    assert not s.svc.reader.is_alive()
    (row,) = s.svc.list()
    assert (row["state"], row["words_only"]) == ("ready", False)
    assert s.provider.models == [LlmSettings().embedding_model]
    assert _progress(s, doc_id)[0] == ("reading", 1, 2)
    assert any(name == "documents.updated" for name, _ in s.events)


def test_restart_reads_again_from_the_start(tmp_path: Path) -> None:
    s = ServiceHarness(tmp_path, start_reader=False)
    with closing(connect(s.paths.db_path)) as conn:
        store = DocumentStore(conn)
        doc = store.add(name="a.pdf", ext="pdf", sha256="x", size=1, pages=2, now=1)
        store.replace_chunks(doc.id, [ChunkIn(ordinal=0, page=1, heading="", text="half read")])
        store.set_state(doc.id, "reading")
    make_pdf(s.paths.documents_dir / f"{doc.id}.pdf", pages(2))
    s.svc.reader.start()
    try:
        s.svc.recover()
        s.wait_until(lambda: ("understanding", 2, 2) in _progress(s, doc.id))
    finally:
        s.svc.shutdown()
    assert not s.svc.reader.is_alive()
    with closing(connect(s.paths.db_path)) as conn:
        got = DocumentStore(conn).get(doc.id)
        rows = conn.execute("SELECT text FROM chunk WHERE document_id = ?", (doc.id,)).fetchall()
    assert got is not None and got.state == "ready"
    texts = [r[0] for r in rows]
    assert len(texts) == 2 and "half read" not in texts
    assert _progress(s, doc.id)[0] == ("reading", 1, 2)


def _stuck_at_page_2(s: ServiceHarness) -> tuple[threading.Event, threading.Event]:
    """Make the reader hang inside page 2 (as a bad PDF page or a slow engine call would) until
    `go` is set."""
    at_page_2 = threading.Event()
    go = threading.Event()
    real_emit = s.emit

    def emit(name: str, payload: dict[str, Any]) -> None:
        real_emit(name, payload)
        if name == "documents.progress" and payload["stage"] == "reading" and payload["done"] == 2:
            at_page_2.set()
            assert go.wait(WAIT_S)

    s.svc._emit = emit
    return at_page_2, go


def test_remove_returns_within_the_limit_while_the_read_is_stuck(
    s: ServiceHarness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(docsvc, "CANCEL_WAIT_S", 0.2)
    at_page_2, go = _stuck_at_page_2(s)
    (doc_id,) = s.svc.add([str(make_pdf(tmp_path / "Stuck.pdf", pages(6)))])["added"]
    assert at_page_2.wait(WAIT_S)
    started = time.monotonic()
    try:
        with capture_logs() as logs:
            assert s.svc.remove(doc_id) == {"ok": True}
        assert time.monotonic() - started < 0.2 + 2.0
    finally:
        go.set()
    assert {"event": "document_remove_did_not_wait", "id": doc_id, "log_level": "info"} in logs
    assert s.svc.list() == []
    # the reader gets past the page later: it lets go and writes nothing for the removed id
    assert s.svc.reader.cancel(doc_id, timeout=WAIT_S)  # returns once the reader let go
    with closing(connect(s.paths.db_path)) as conn:
        assert DocumentStore(conn).get(doc_id) is None
        assert conn.execute("SELECT count(*) FROM chunk").fetchone()[0] == 0
    assert s.fake.calls == []


def test_a_copy_kept_by_a_stuck_read_is_deleted_once_the_read_lets_go(
    s: ServiceHarness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Remove gave up waiting and Windows would not delete the copy the stuck read had open: the
    copy goes as soon as the read lets go."""
    monkeypatch.setattr(docsvc, "CANCEL_WAIT_S", 0.2)
    at_page_2, go = _stuck_at_page_2(s)
    (doc_id,) = s.svc.add([str(make_pdf(tmp_path / "Stuck.pdf", pages(6)))])["added"]
    (copy,) = list(s.paths.documents_dir.glob(f"{doc_id}.*"))
    assert at_page_2.wait(WAIT_S)
    real_unlink = Path.unlink
    held = True

    def unlink(self: Path, missing_ok: bool = False) -> None:
        if held and self == copy:
            raise PermissionError("in use")  # the read still has it open
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", unlink)
    try:
        with capture_logs() as logs:
            assert s.svc.remove(doc_id) == {"ok": True}
        assert copy.exists()
        assert {"event": "document_copy_kept", "id": doc_id, "log_level": "info"} in logs
        held = False
    finally:
        go.set()
    assert s.svc.reader.cancel(doc_id, timeout=WAIT_S)
    assert not copy.exists()


def test_recover_deletes_copies_with_no_document(tmp_path: Path) -> None:
    """A copy left behind (Remove while the file was open, a closed app mid-add) is deleted at
    the next start; the copies of documents still there are kept."""
    s = ServiceHarness(tmp_path, start_reader=False)
    with closing(connect(s.paths.db_path)) as conn:
        doc = DocumentStore(conn).add(name="a.pdf", ext="pdf", sha256="x", size=1, pages=1, now=1)
    docs_dir = s.paths.documents_dir
    kept = make_pdf(docs_dir / f"{doc.id}.pdf", pages(1))
    orphans = [docs_dir / f"{'0123abcd' * 4}.docx", docs_dir / f"{'feedface' * 4}.part"]
    strays = [docs_dir / "notes.txt", docs_dir / f"{'ab' * 16}.exe", docs_dir / "1234.pdf"]
    for path in orphans + strays:
        path.write_bytes(b"left behind")
    try:
        with capture_logs() as logs:
            s.svc.recover()
    finally:
        s.svc.shutdown()
    assert kept.exists() and not any(o.exists() for o in orphans)
    assert all(stray.exists() for stray in strays)  # not Evra's own copies: left alone
    assert {"event": "documents_orphans_deleted", "count": 2, "log_level": "info"} in logs
    assert all("feedface" not in str(e) and "notes" not in str(e) for e in logs)


def test_add_is_not_blocked_while_remove_waits_for_the_reader(
    s: ServiceHarness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(docsvc, "CANCEL_WAIT_S", WAIT_S)
    at_page_2, go = _stuck_at_page_2(s)
    (stuck,) = s.svc.add([str(make_pdf(tmp_path / "Stuck.pdf", pages(6)))])["added"]
    assert at_page_2.wait(WAIT_S)
    remover = threading.Thread(target=s.svc.remove, args=(stuck,), daemon=True)
    remover.start()
    try:
        remover.join(0.2)
        assert remover.is_alive()  # waiting for the reader, holding no lock
        started = time.monotonic()
        (added,) = s.svc.add([str(make_pdf(tmp_path / "Next.pdf", pages(2)))])["added"]
        assert time.monotonic() - started < 2.0
    finally:
        go.set()
    remover.join(WAIT_S)
    assert not remover.is_alive()
    s.wait_until(lambda: ("understanding", 2, 2) in _progress(s, added))
    assert [d["id"] for d in s.svc.list()] == [added]


def test_a_document_interrupted_twice_is_not_read_again(tmp_path: Path) -> None:
    s = ServiceHarness(tmp_path, start_reader=False)
    with closing(connect(s.paths.db_path)) as conn:
        store = DocumentStore(conn)
        doc = store.add(name="a.pdf", ext="pdf", sha256="x", size=1, pages=2, now=1)
        store.set_state(doc.id, "reading", reason="interrupted")  # a start already put it back
    make_pdf(s.paths.documents_dir / f"{doc.id}.pdf", pages(2))
    try:
        with capture_logs() as logs:
            s.svc.recover()
        s.svc.start()
        assert s.svc.reader.idle.wait(WAIT_S)
    finally:
        s.svc.shutdown()
    (row,) = s.svc.list()
    assert (row["state"], row["reason"]) == ("failed", "damaged")
    assert _progress(s, doc.id) == []
    assert {"event": "documents_recovered", "requeued": 0, "failed": 1, "log_level": "info"} in logs


def test_service_remove_while_reading_waits_for_the_reader(
    s: ServiceHarness, tmp_path: Path
) -> None:
    src = make_pdf(tmp_path / "Long.pdf", pages(6))
    at_page_2 = threading.Event()
    real_emit = s.emit

    def emit(name: str, payload: dict[str, Any]) -> None:
        real_emit(name, payload)
        if name == "documents.progress" and payload["stage"] == "reading" and payload["done"] == 2:
            s.recording = True  # a recording starts: the reader waits at its next page
            at_page_2.set()

    s.svc._emit = emit
    (doc_id,) = s.svc.add([str(src)])["added"]
    assert at_page_2.wait(WAIT_S)
    assert s.svc.remove(doc_id) == {"ok": True}
    s.recording = False
    s.svc.shutdown()
    assert not s.svc.reader.is_alive()
    with closing(connect(s.paths.db_path)) as conn:
        assert DocumentStore(conn).get(doc_id) is None
        assert conn.execute("SELECT count(*) FROM chunk").fetchone()[0] == 0
    assert [p[1] for p in _progress(s, doc_id)] == [1, 2]
    assert s.fake.calls == []
