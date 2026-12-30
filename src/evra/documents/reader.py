"""The reading job (BUILD.md §8.2): one background thread reads one document at a time, cuts it
into passages, stores them and embeds them in batches. It gives way while Evra is busy (a
recording, a talk or a note being made) and lets go of a document as soon as it is
cancelled, before its next page, batch or write. When idle it fills in vectors that are missing or
were made by another embedding model.

Logs carry `document_read` (id, pages, skipped, passages, seconds), `document_failed` (id,
reason, and the exception type when it was not a reading problem), `document_words_only` (id),
`documents_filled` (count), `document_reader_error` (kind) and `documents_reader_left` (closing
did not wait for a slow engine call); never a name, path, heading or any document text.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from contextlib import closing
from pathlib import Path

import numpy as np
import structlog

from evra.documents.errors import DocumentError
from evra.documents.extract import extract
from evra.documents.passages import cut, embed_text
from evra.llm.provider import LlmError
from evra.store.documents import Chunk, ChunkIn, Document, DocumentStore

log = structlog.get_logger(__name__)

EMBED_BATCH = 32
YIELD_S = 0.2  # pause between embedding batches, so the laptop stays responsive
BUSY_POLL_S = 1.0  # how often a reader that is giving way looks again
FILL_EVERY_S = 300.0  # how often an idle reader looks for passages without vectors
STOP_WAIT_S = 3.0  # how long closing waits for the thread; a hung engine call is left behind


def _now_ms() -> int:
    return int(time.time() * 1000)


def _vector(values: Sequence[float]) -> bytes:
    """A unit-length float32 little-endian vector, as the store keeps it."""
    v = np.asarray(values, dtype=np.float32)
    norm = float(np.linalg.norm(v))
    if norm > 0:
        v = v / norm
    return v.astype("<f4").tobytes()


def _parts(chunks: Sequence[ChunkIn | Chunk]) -> list[int]:
    """Each passage's 1-based position among the passages with the same page and heading, in
    order (the "Part n" of a passage that has neither)."""
    seen: dict[tuple[int | None, str], int] = {}
    out = []
    for c in chunks:
        key = (c.page, c.heading)
        seen[key] = seen.get(key, 0) + 1
        out.append(seen[key])
    return out


class Reader:
    """Reads waiting documents on a daemon thread. All waits are on one Condition, so `stop()`,
    `wake()` and `cancel()` cut them short. The ids the reader is working on and the ids
    cancelled are kept under that Condition's lock."""

    def __init__(
        self,
        *,
        connect: Callable[[], sqlite3.Connection],
        copy_path: Callable[[Document], Path],
        embed: Callable[[Sequence[str]], list[list[float]]],
        embed_model: Callable[[], str],
        busy: Callable[[], bool],
        on_change: Callable[[], None],
        on_progress: Callable[[str, str, int, int], None],
        on_let_go: Callable[[Document], None] | None = None,
        now: Callable[[], int] = _now_ms,
    ) -> None:
        self._connect = connect
        self._copy_path = copy_path
        self._embed = embed
        self._embed_model = embed_model
        self._busy = busy
        self._on_change = on_change
        self._on_progress = on_progress
        self._on_let_go = on_let_go
        self._now = now
        self._cond = threading.Condition()
        self._holding: set[str] = set()  # document ids the reader is working on
        self._owner: int | None = None  # the thread working on them
        self._cancelled: set[str] = set()
        self._stopping = False
        self._woken = False
        self._thread: threading.Thread | None = None
        self.idle = threading.Event()  # set while the thread waits with nothing to do

    # -- control --------------------------------------------------------------------------------

    def start(self) -> None:
        with self._cond:
            if self._thread is not None or self._stopping:
                return
            self._thread = threading.Thread(target=self._run, name="document-reader", daemon=True)
            self._thread.start()

    def wake(self) -> None:
        """Something is waiting, or the engine may be back: look now."""
        with self._cond:
            self._woken = True
            self._cond.notify_all()

    def cancel(self, document_id: str, timeout: float | None = None) -> bool:
        """Let go of this document. Returns True once the reader is no longer working on it, so
        no write for it can follow; at once when the reader is not on it. With a timeout it gives
        up after that many seconds and returns False: the reader is stuck inside one page or
        engine call, and lets go at its next check. Called on the reader's own thread (from a
        callback) it only marks the document, which stops at its next check, and returns False."""
        with self._cond:
            if document_id not in self._holding:
                return True
            self._cancelled.add(document_id)
            self._cond.notify_all()
            if self._owner == threading.get_ident():
                return False
            return self._cond.wait_for(lambda: document_id not in self._holding, timeout)

    def stop(self) -> None:
        with self._cond:
            self._stopping = True
            self._cond.notify_all()
            thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            # Bounded: an engine call can hang for minutes. The thread is a daemon, every write
            # is one transaction, and SQLite rolls back an unfinished one.
            thread.join(timeout=STOP_WAIT_S)
            if thread.is_alive():
                log.info("documents_reader_left")

    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    # -- the thread -----------------------------------------------------------------------------

    def _run(self) -> None:
        fill = True
        last: str | None = None
        while not self._stopped():
            try:
                with closing(self._connect()) as conn:
                    doc = DocumentStore(conn).next_waiting()
                if doc is not None and doc.id != last:
                    last = doc.id
                    self.read_one(doc)
                    continue
                if doc is None and fill:
                    fill = self._fill_batch()
                    if fill:
                        self._pause(None)
                    continue
            except Exception as e:
                log.warning("document_reader_error", kind=type(e).__name__)
                fill = False
            # Nothing to do (or the same document came back waiting): wait for a wake or the
            # next fill time.
            with self._cond:
                self.idle.set()
                if not self._woken and not self._stopping:
                    self._cond.wait(FILL_EVERY_S)
                self._woken = False
                self.idle.clear()
            fill = True
            last = None

    def _stopped(self) -> bool:
        with self._cond:
            return self._stopping

    def _let_go(self, doc_id: str | None) -> bool:
        with self._cond:
            return self._stopping or (doc_id is not None and doc_id in self._cancelled)

    def _held_up(self, doc_id: str | None) -> bool:
        """Wait while Evra is busy; True when the reader must let go (stopping, or this document
        was cancelled)."""
        while True:
            if self._let_go(doc_id):
                return True
            if not self._busy():
                return False
            with self._cond:
                if self._stopping or (doc_id is not None and doc_id in self._cancelled):
                    return True
                self._cond.wait(BUSY_POLL_S)

    def _pause(self, doc_id: str | None) -> bool:
        """The short pause between batches; True when the reader must let go."""
        with self._cond:
            if not (self._stopping or (doc_id is not None and doc_id in self._cancelled)):
                self._cond.wait(YIELD_S)
        return self._let_go(doc_id)

    def _take(self, ids: Iterable[str]) -> None:
        with self._cond:
            self._holding.update(ids)
            self._owner = threading.get_ident()

    def _release(self, ids: Iterable[str]) -> None:
        with self._cond:
            for doc_id in ids:
                self._holding.discard(doc_id)
                self._cancelled.discard(doc_id)
            if not self._holding:
                self._owner = None
            self._cond.notify_all()

    # -- reading one document -------------------------------------------------------------------

    def read_one(self, doc: Document) -> None:
        """Read this document to ready (or failed), on the calling thread."""
        self._take([doc.id])
        try:
            with closing(self._connect()) as conn:
                self._read(DocumentStore(conn), doc)
        except Exception as e:
            if not self._let_go(doc.id):
                self._fail(doc.id, "damaged", kind=type(e).__name__)
        finally:
            if self._stopped():
                self._put_back(doc.id)
            with self._cond:
                cancelled = doc.id in self._cancelled
            if cancelled and self._on_let_go is not None:
                try:  # before the release, so a cancel that returns True finds it done
                    self._on_let_go(doc)
                except Exception as e:
                    log.warning("document_reader_error", kind=type(e).__name__)
            self._release([doc.id])

    def _put_back(self, doc_id: str) -> None:
        """Evra is closing and the reader let go part-way: the document goes back to Waiting as
        it was, so the next start reads it again without counting an interruption. A read that
        never lets go stays Reading, and the next start counts it (`requeue_reading`)."""
        try:
            with closing(self._connect()) as conn:
                DocumentStore(conn).put_back_waiting(doc_id)
        except Exception as e:
            log.warning("document_reader_error", kind=type(e).__name__)

    def _fail(self, doc_id: str, reason: str, *, kind: str | None = None) -> None:
        try:
            with closing(self._connect()) as conn:
                store = DocumentStore(conn)
                if store.get(doc_id) is None:  # removed meanwhile: nothing to mark
                    return
                store.set_state(doc_id, "failed", reason=reason)
        except Exception as e:
            log.warning("document_reader_error", kind=type(e).__name__)
            return
        if kind is None:
            log.info("document_failed", id=doc_id, reason=reason)
        else:
            log.warning("document_failed", id=doc_id, reason=reason, kind=kind)
        self._on_change()

    def _read(self, store: DocumentStore, doc: Document) -> None:
        if self._held_up(doc.id):
            return
        store.set_state(doc.id, "reading", reason=doc.reason)  # keeps an interrupted mark
        if store.get(doc.id) is None:
            return
        self._on_change()
        started = time.monotonic()

        def on_page(done: int, total: int) -> None:
            self._on_progress(doc.id, "reading", done, total)

        try:
            got = extract(
                self._copy_path(doc), doc.ext, on_page=on_page, stop=lambda: self._held_up(doc.id)
            )
        except DocumentError as e:
            if not self._let_go(doc.id):
                self._fail(doc.id, e.code)
            return
        if self._let_go(doc.id):  # stopped part-way: a restart reads it again from the start
            return
        chunks = cut(got.sections)
        if not chunks:
            self._fail(doc.id, "no_text")
            return
        try:
            ids = store.replace_chunks(doc.id, chunks)
        except sqlite3.IntegrityError:  # removed while it was being read
            return
        if self._let_go(doc.id):
            return
        store.set_state(doc.id, "ready", skipped_pages=got.skipped_pages, read_at=self._now())
        if store.get(doc.id) is None:
            return
        log.info(
            "document_read",
            id=doc.id,
            pages=got.pages,
            skipped=got.skipped_pages,
            passages=len(chunks),
            seconds=round(time.monotonic() - started, 2),
        )
        self._on_change()
        self._embed_document(store, doc, chunks, ids)

    def _embed_document(
        self, store: DocumentStore, doc: Document, chunks: Sequence[ChunkIn], ids: Sequence[str]
    ) -> None:
        model = self._embed_model()
        parts = _parts(chunks)
        total = len(ids)
        stored = False
        understood = 0
        self._on_progress(doc.id, "understanding", 0, total)
        try:
            for start in range(0, total, EMBED_BATCH):
                if start and self._pause(doc.id):
                    return
                if self._held_up(doc.id):
                    return
                end = start + EMBED_BATCH
                texts = [
                    embed_text(doc.name, doc.ext, c, p)
                    for c, p in zip(chunks[start:end], parts[start:end], strict=True)
                ]
                try:
                    vectors = self._embed(texts)
                except LlmError:
                    log.info("document_words_only", id=doc.id)
                    return
                if self._let_go(doc.id):
                    return
                rows = [(cid, _vector(v)) for cid, v in zip(ids[start:end], vectors, strict=True)]
                store.set_vectors(model, rows)
                stored = True
                understood = min(end, total)
                self._on_progress(doc.id, "understanding", understood, total)
            if self._let_go(doc.id):
                return
            store.set_embed_model(doc.id, model)
        finally:
            # Understanding is over, whole or not (done, the engine down, paused out, removed):
            # the window stops showing it.
            self._on_progress(doc.id, "done", understood, total)
            if stored:
                self._on_change()

    # -- filling in missing vectors -------------------------------------------------------------

    def fill(self) -> None:
        """Embed every passage that has no vector from the current model, batch by batch, until
        none is left or embedding fails; on the calling thread."""
        while self._fill_batch():
            if self._pause(None):
                return

    def _fill_batch(self) -> bool:
        """One batch of passages without a current vector; True when there may be more."""
        # Give way before taking any document, so a cancel never waits out a recording.
        if self._held_up(None):
            return False
        model = self._embed_model()
        with closing(self._connect()) as conn:
            store = DocumentStore(conn)
            stale = store.stale_chunks(model, EMBED_BATCH)
            if not stale:
                self._finish_fill(store, model)
                return False
            docs = {c.document_id for c, _ in stale}
            self._take(docs)
            try:
                more = self._fill_these(store, model, stale)
            finally:
                self._release(docs)
            if not more:
                self._finish_fill(store, model)
            return more

    def _fill_these(
        self, store: DocumentStore, model: str, stale: Sequence[tuple[Chunk, str]]
    ) -> bool:
        exts: dict[str, str] = {}
        parts: dict[str, int] = {}
        for chunk, _ in stale:
            doc_id = chunk.document_id
            if doc_id in exts:
                continue
            doc = store.get(doc_id)
            mine = store.document_chunks(doc_id)
            exts[doc_id] = doc.ext if doc is not None else ""
            parts.update(zip((c.id for c in mine), _parts(mine), strict=True))
        texts = [embed_text(name, exts[c.document_id], c, parts.get(c.id, 1)) for c, name in stale]
        try:
            vectors = self._embed(texts)
        except LlmError:
            return False
        with self._cond:
            cancelled = set(self._cancelled)
            stopping = self._stopping
        if stopping:
            return False
        rows = [
            (c.id, _vector(v))
            for (c, _), v in zip(stale, vectors, strict=True)
            if c.document_id not in cancelled
        ]
        store.set_vectors(model, rows)
        self._on_change()
        return True

    def _finish_fill(self, store: DocumentStore, model: str) -> None:
        count = store.finish_embedding(model)
        if count:
            log.info("documents_filled", count=count)
            self._on_change()
