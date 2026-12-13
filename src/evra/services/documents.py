"""The owner's documents: add, list, open and remove (BUILD.md §8.2). Evra keeps its own copy of
each file as `<id>.<ext>`, so the shown name can be anything. A file name is the owner's content:
it goes to the owner's window only. Logs carry `document_added` (id, ext, pages, bytes) and
`document_refused` (reason, ext), never a name or a path."""

from __future__ import annotations

import hashlib
import os
import threading
import time
from collections.abc import Callable, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import structlog

from evra.config import LlmSettings
from evra.documents.errors import DocumentError, RefusalCode
from evra.documents.extract import EXTS, probe
from evra.llm.provider import LlmProvider
from evra.paths import AppPaths
from evra.services.meetings import Emit
from evra.store.db import connect, writing
from evra.store.documents import Document, DocumentStore

log = structlog.get_logger(__name__)

MAX_BYTES = 50 * 1024 * 1024
MAX_DOCUMENTS = 200
_BLOCK = 1024 * 1024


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

    # -- seams for the reader (Task 6) and the index (Task 7): no-ops until then -----------------

    def _wake(self) -> None:
        """Tell the reader there is something waiting."""

    def _before_remove(self, doc_id: str) -> None:
        """Ask the reader to cancel this document and wait for it to let go."""

    def _invalidate(self) -> None:
        """Drop the search index's copy of the passages."""

    # -- public ---------------------------------------------------------------------------------

    def copy_path(self, doc: Document) -> Path:
        return self._paths.documents_dir / f"{doc.id}.{doc.ext}"

    def recover(self) -> None:
        with closing(connect(self._paths.db_path)) as conn:
            DocumentStore(conn).requeue_reading()

    def shutdown(self) -> None:
        pass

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
        for raw in paths:
            if not isinstance(raw, str) or not raw:
                continue
            path = Path(raw)
            ext = path.suffix[1:].lower()
            try:
                added.append(self._add_one(path, ext))
            except DocumentError as e:
                log.info("document_refused", reason=e.code, ext=ext)
                refused.append({"name": path.name, "reason": e.code})
        if added:
            self._wake()
            self._publish()
        return {"added": added, "refused": refused}

    def remove(self, document_id: object) -> dict[str, bool]:
        if not isinstance(document_id, str):
            return {"ok": False}
        with self._lock, closing(connect(self._paths.db_path)) as conn:
            store = DocumentStore(conn)
            doc = store.get(document_id)
            if doc is None:
                return {"ok": False}
            self._before_remove(doc.id)
            store.remove(doc.id)
            self._copy_of(doc).unlink(missing_ok=True)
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
        try:
            sha = _sha256(path)
        except OSError:
            raise DocumentError("damaged") from None
        with self._lock, closing(connect(self._paths.db_path)) as conn:
            store = DocumentStore(conn)
            if store.count() >= MAX_DOCUMENTS:
                raise DocumentError("full")
            if store.by_sha(sha) is not None:
                raise DocumentError("duplicate")
            pages = probe(path, ext)
            self._paths.documents_dir.mkdir(parents=True, exist_ok=True)
            part: Path | None = None
            try:
                with writing(conn):  # the row and the copy stand or fall together
                    doc = store.add(
                        name=path.name,
                        ext=ext,
                        sha256=sha,
                        size=size,
                        pages=pages,
                        now=self._now(),
                    )
                    final = self.copy_path(doc)
                    part = final.with_name(final.name + ".part")
                    _copy(path, part)
                    part.replace(final)
                    part = None
            except OSError:
                raise DocumentError("damaged") from None
            finally:
                if part is not None:
                    part.unlink(missing_ok=True)
        log.info("document_added", id=doc.id, ext=ext, pages=pages, bytes=size)
        return doc.id


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while block := f.read(_BLOCK):
            h.update(block)
    return h.hexdigest()


def _copy(src: Path, dst: Path) -> None:
    with src.open("rb") as r, dst.open("wb") as w:
        while block := r.read(_BLOCK):
            w.write(block)


__all__ = ["MAX_BYTES", "MAX_DOCUMENTS", "DocumentService", "RefusalCode"]
