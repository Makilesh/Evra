"""The owner's documents: add, list, open and remove (BUILD.md §8.2). Evra keeps its own copy of
each file as `<id>.<ext>`, so the shown name can be anything. A file name is the owner's content:
it goes to the owner's window only. The service owns the reader (`evra.documents.reader`), which
reads one document at a time in the background and gives way while a recording or a note is being
made. Logs carry `document_added` (id, ext, pages, bytes) and `document_refused` (reason, ext),
never a name or a path."""

from __future__ import annotations

import builtins
import hashlib
import os
import re
import sqlite3
import threading
import time
import uuid
from collections.abc import Callable, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import structlog

from evra.config import LlmSettings
from evra.documents.errors import DocumentError, RefusalCode
from evra.documents.extract import EXTS, probe
from evra.documents.reader import Reader
from evra.documents.search import DocumentIndex
from evra.llm.provider import LlmProvider
from evra.paths import AppPaths
from evra.services.meetings import Emit
from evra.store.db import connect, writing
from evra.store.documents import Document, DocumentStore

log = structlog.get_logger(__name__)

MAX_BYTES = 50 * 1024 * 1024
MAX_DOCUMENTS = 200
CANCEL_WAIT_S = 5.0  # how long Remove waits for the reader to let go before deleting anyway
_BLOCK = 1024 * 1024
# The names Evra gives its copies: `<32-hex id>.<ext>`, and `<32-hex>.part` while adding
_OWN_COPY = re.compile(rf"^[0-9a-f]{{32}}\.(?:{'|'.join(EXTS)}|part)$")


def _now_ms() -> int:
    return int(time.time() * 1000)


class DocumentService:
    def __init__(
        self,
        *,
        paths: AppPaths,
        emit: Emit,
        llm: Callable[[], LlmSettings],
        recording_busy: Callable[[], bool],
        note_busy: Callable[[], bool],
        provider_factory: Callable[[LlmSettings], LlmProvider],
        now: Callable[[], int] = _now_ms,
        start_reader: bool = True,
    ) -> None:
        self._paths = paths
        self._emit = emit
        self._llm = llm
        self._recording_busy = recording_busy
        self._note_busy = note_busy
        self._provider_factory = provider_factory
        self._now = now
        self._start_reader = start_reader
        self._lock = threading.Lock()  # one add or remove at a time
        self._index = DocumentIndex(
            connect=lambda: connect(self._paths.db_path),
            embed_model=lambda: self._llm().embedding_model,
        )
        self.reader = Reader(
            connect=lambda: connect(self._paths.db_path),
            copy_path=self.copy_path,
            embed=self._embed,
            embed_model=lambda: self._llm().embedding_model,
            busy=lambda: self._recording_busy() or self._note_busy(),
            on_change=self._changed,
            on_progress=self._progress,
            on_let_go=self._after_let_go,
            now=now,
        )
        if start_reader:
            self.reader.start()

    # -- seams for the reader and the index --------------------------------------------

    def _wake(self) -> None:
        """Tell the reader there is something waiting."""
        self.reader.wake()

    def _before_remove(self, doc_id: str) -> None:
        """Ask the reader to cancel this document and wait a few seconds for it to let go. A read
        stuck in one page or engine call is not waited out: deleting under it is safe (passages
        hit the foreign key, every other write is an UPDATE by id that finds no row, and `_fail`
        looks for the row first), and it lets go at its next check."""
        if not self.reader.cancel(doc_id, timeout=CANCEL_WAIT_S):
            log.info("document_remove_did_not_wait", id=doc_id)

    def _after_let_go(self, doc: Document) -> None:
        """A cancelled read let go of this document: when it was removed meanwhile, its copy
        (which the read may have held open, so Remove could not delete it) goes now."""
        with closing(connect(self._paths.db_path)) as conn:
            if DocumentStore(conn).get(doc.id) is not None:
                return
        try:
            self._copy_of(doc).unlink(missing_ok=True)
        except OSError:  # open in another program too: the next start deletes it
            log.info("document_copy_kept", id=doc.id)

    def _delete_orphans(self) -> None:
        """Copies with no document (a Remove while the file was open, an add cut short) go. Only
        names Evra gives its copies are touched; anything else in the folder is left alone."""
        docs_dir = self._paths.documents_dir
        if not docs_dir.is_dir():
            return
        with closing(connect(self._paths.db_path)) as conn:
            ids = {d.id for d in DocumentStore(conn).list()}
        deleted = 0
        for path in docs_dir.iterdir():
            if not path.is_file() or not _OWN_COPY.match(path.name) or path.stem in ids:
                continue  # only Evra's own copies (and cut-short adds) of documents now gone
            try:
                path.unlink()
                deleted += 1
            except OSError:
                log.info("document_orphan_kept")
        if deleted:
            log.info("documents_orphans_deleted", count=deleted)

    def _invalidate(self) -> None:
        """Drop the search index's copy of the passages."""
        self._index.invalidate()

    # -- public ---------------------------------------------------------------------------------

    @property
    def index(self) -> DocumentIndex:
        return self._index

    def copy_path(self, doc: Document) -> Path:
        return self._paths.documents_dir / f"{doc.id}.{doc.ext}"

    def recover(self) -> None:
        """At start: documents a closed app left Reading are read again, or failed as damaged
        when a start already found them so (`requeue_reading`); copies with no document are
        deleted. Before the reader starts and before any add."""
        with closing(connect(self._paths.db_path)) as conn:
            requeued, failed = DocumentStore(conn).requeue_reading()
        if requeued or failed:
            log.info("documents_recovered", requeued=requeued, failed=failed)
        self._delete_orphans()
        self._wake()

    def start(self) -> None:
        """Start the background reader, when built with `start_reader=False` (app.py: after
        `recover()`, so it never picks up a document a closed app left Reading)."""
        self.reader.start()

    def shutdown(self) -> None:
        self.reader.stop()

    def ready(self) -> int:
        with closing(connect(self._paths.db_path)) as conn:
            return DocumentStore(conn).ready_count()

    def list(self) -> list[dict[str, Any]]:
        model = self._llm().embedding_model
        with closing(connect(self._paths.db_path)) as conn:
            docs = DocumentStore(conn).list()
        return [self._view(d, model) for d in docs]

    def add(self, paths: Sequence[str]) -> dict[str, Any]:
        added: list[str] = []
        refused: list[dict[str, str]] = []
        if not isinstance(paths, list | tuple):
            return {"added": added, "refused": refused}
        try:
            for raw in paths:
                if not isinstance(raw, str) or not raw:
                    continue
                path = Path(raw)
                ext = path.suffix[1:].lower()
                try:
                    added.append(self._add_one(path, ext))
                except DocumentError as e:
                    log.info("document_refused", reason=e.code, ext=ext if ext in EXTS else "other")
                    refused.append({"name": path.name, "reason": e.code})
        finally:
            if added:
                self._wake()
                self._publish()
        return {"added": added, "refused": refused}

    def remove(self, document_id: object) -> dict[str, bool]:
        if not isinstance(document_id, str):
            return {"ok": False}
        with closing(connect(self._paths.db_path)) as conn:
            if DocumentStore(conn).get(document_id) is None:
                return {"ok": False}
        # Outside the lock, so Add never waits on a read that is slow to let go.
        self._before_remove(document_id)
        with self._lock, closing(connect(self._paths.db_path)) as conn:
            store = DocumentStore(conn)
            doc = store.get(document_id)
            if doc is None:
                return {"ok": False}
            store.remove(doc.id)
            try:
                self._copy_of(doc).unlink(missing_ok=True)
            except OSError:  # still open in another program: the row is gone, the copy stays
                log.info("document_copy_kept", id=doc.id)
        self._invalidate()
        self._publish()
        return {"ok": True}

    def open(self, document_id: object) -> dict[str, bool]:
        if not isinstance(document_id, str):
            return {"ok": False}
        with closing(connect(self._paths.db_path)) as conn:
            doc = DocumentStore(conn).get(document_id)
        if doc is None:
            return {"ok": False}
        copy = self.copy_path(doc)
        if not copy.is_file():
            return {"ok": False}
        os.startfile(copy)  # type: ignore[attr-defined,unused-ignore]  # Windows only
        return {"ok": True}

    # -- internals ------------------------------------------------------------------------------

    def _copy_of(self, doc: Document) -> Path:
        return self.copy_path(doc)

    def _publish(self) -> None:
        self._emit("documents.updated", {"documents": self.list()})

    def _embed(self, texts: Sequence[str]) -> builtins.list[builtins.list[float]]:
        settings = self._llm()
        return self._provider_factory(settings).embed(settings.embedding_model, texts)

    def _changed(self) -> None:
        """The reader stored passages, vectors or a state: drop the index's copy and tell the UI."""
        self._invalidate()
        self._publish()

    def _progress(self, doc_id: str, stage: str, done: int, total: int) -> None:
        self._emit(
            "documents.progress", {"id": doc_id, "stage": stage, "done": done, "total": total}
        )

    @staticmethod
    def _view(d: Document, model: str) -> dict[str, Any]:
        ready = d.state == "ready"
        return {
            "id": d.id,
            "name": d.name,
            "ext": d.ext,
            "pages": d.pages,
            "skipped_pages": d.skipped_pages,
            "state": d.state,
            "reason": d.reason,
            "added_at": d.added_at,
            "words_only": ready and d.embed_model is None,
            "updating": ready and d.embed_model is not None and d.embed_model != model,
        }

    def _add_one(self, path: Path, ext: str) -> str:
        if ext not in EXTS:
            raise DocumentError("wrong_type")
        try:
            size = path.stat().st_size
        except OSError:
            raise DocumentError("damaged") from None
        if size > MAX_BYTES:
            raise DocumentError("too_big")
        docs_dir = self._paths.documents_dir
        part = docs_dir / f"{uuid.uuid4().hex}.part"
        final: Path | None = None
        try:
            with closing(connect(self._paths.db_path)) as conn:
                store = DocumentStore(conn)
                if store.count() >= MAX_DOCUMENTS:
                    raise DocumentError("full")
                docs_dir.mkdir(parents=True, exist_ok=True)
                sha = _copy_and_hash(path, part)  # no database lock is held while copying
                marked = _carry_mark(path, part)
                if store.by_sha(sha) is not None:
                    raise DocumentError("duplicate")
                pages = probe(part, ext)
                with self._lock, writing(conn):
                    if store.by_sha(sha) is not None:
                        raise DocumentError("duplicate")
                    doc = store.add(
                        name=path.name,
                        ext=ext,
                        sha256=sha,
                        size=size,
                        pages=pages,
                        now=self._now(),
                    )
                    final = self.copy_path(doc)
                    part.replace(final)
        except (OSError, sqlite3.Error) as e:
            log.info("document_error", kind=type(e).__name__)
            if final is not None:
                final.unlink(missing_ok=True)
            raise DocumentError("damaged") from None
        finally:
            part.unlink(missing_ok=True)
        if marked is False:
            log.info("document_mark_lost", id=doc.id)
        log.info("document_added", id=doc.id, ext=ext, pages=pages, bytes=size)
        return doc.id


def _copy_and_hash(src: Path, dst: Path) -> str:
    h = hashlib.sha256()
    with src.open("rb") as r, dst.open("wb") as w:
        while block := r.read(_BLOCK):
            h.update(block)
            w.write(block)
    return h.hexdigest()


_ZONE = ":Zone.Identifier"
_FALLBACK_MARK = b"[ZoneTransfer]\r\nZoneId=3\r\n"  # Internet zone


def _long(path: Path) -> str:
    """The extended-length form of an absolute path, so the stream suffix cannot push it past
    MAX_PATH."""
    full = os.path.abspath(path)
    if full.startswith("\\\\?\\"):
        return full
    if full.startswith("\\\\"):
        return "\\\\?\\UNC\\" + full[2:]
    return "\\\\?\\" + full


def _carry_mark(src: Path, dst: Path) -> bool | None:
    """Copy the downloaded-from-the-internet mark (NTFS Zone.Identifier) so Word and Acrobat still
    open the stored copy in Protected View. None: the source has no mark. False: it may have had
    one but nothing could be written. A mark that cannot be read or copied is replaced by the
    Internet-zone mark."""
    try:
        with open(_long(src) + _ZONE, "rb") as r:
            mark = r.read()
    except FileNotFoundError:
        return None
    except OSError:
        mark = _FALLBACK_MARK
    for data in (mark, _FALLBACK_MARK):
        try:
            with open(_long(dst) + _ZONE, "wb") as w:
                w.write(data)
            return True
        except OSError:
            continue
    return False


__all__ = ["MAX_BYTES", "MAX_DOCUMENTS", "DocumentService", "RefusalCode"]
