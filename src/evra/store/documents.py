"""Documents the owner adds and the passages cut from them (BUILD.md §8.2). A file name, a heading
and a passage are the owner's content: they go to the owner's window only, never to a log, so
nothing here logs."""

from __future__ import annotations

import builtins
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, cast

from evra.store.db import writing
from evra.store.meetings import new_id

DocState = Literal["waiting", "reading", "ready", "failed"]
# `reason` of a document a start found left Reading and put back: found so again, it fails
INTERRUPTED = "interrupted"

_DOC_COLUMNS = (
    "id, name, ext, sha256, bytes, pages, skipped_pages, state, reason, added_at, read_at,"
    " embed_model"
)
_CHUNK_COLUMNS = "c.id, c.document_id, c.ordinal, c.page, c.heading, c.text, c.embed_model"


@dataclass(frozen=True)
class Document:
    id: str
    name: str
    ext: str
    sha256: str
    bytes: int
    pages: int
    skipped_pages: int
    state: DocState
    reason: str | None
    added_at: int
    read_at: int | None
    embed_model: str | None


@dataclass(frozen=True)
class ChunkIn:
    ordinal: int
    page: int | None
    heading: str
    text: str


@dataclass(frozen=True)
class Chunk:
    id: str
    document_id: str
    ordinal: int
    page: int | None
    heading: str
    text: str
    embed_model: str | None


def _document(row: sqlite3.Row) -> Document:
    return Document(
        id=row["id"],
        name=row["name"],
        ext=row["ext"],
        sha256=row["sha256"],
        bytes=row["bytes"],
        pages=row["pages"],
        skipped_pages=row["skipped_pages"],
        state=cast(DocState, row["state"]),
        reason=row["reason"],
        added_at=row["added_at"],
        read_at=row["read_at"],
        embed_model=row["embed_model"],
    )


def _chunk(row: sqlite3.Row) -> Chunk:
    return Chunk(
        id=row["id"],
        document_id=row["document_id"],
        ordinal=row["ordinal"],
        page=row["page"],
        heading=row["heading"],
        text=row["text"],
        embed_model=row["embed_model"],
    )


class DocumentStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def add(self, *, name: str, ext: str, sha256: str, size: int, pages: int, now: int) -> Document:
        doc_id = new_id()
        with writing(self._conn):
            self._conn.execute(
                "INSERT INTO document (id, name, ext, sha256, bytes, pages, state, added_at)"
                " VALUES (?, ?, ?, ?, ?, ?, 'waiting', ?)",
                (doc_id, name, ext, sha256, size, pages, now),
            )
        doc = self.get(doc_id)
        assert doc is not None
        return doc

    def get(self, doc_id: str) -> Document | None:
        row = self._conn.execute(
            f"SELECT {_DOC_COLUMNS} FROM document WHERE id = ?", (doc_id,)
        ).fetchone()
        return _document(row) if row else None

    def by_sha(self, sha256: str) -> Document | None:
        row = self._conn.execute(
            f"SELECT {_DOC_COLUMNS} FROM document WHERE sha256 = ? ORDER BY added_at LIMIT 1",
            (sha256,),
        ).fetchone()
        return _document(row) if row else None

    def list(self) -> builtins.list[Document]:
        rows = self._conn.execute(
            f"SELECT {_DOC_COLUMNS} FROM document ORDER BY added_at DESC, rowid DESC"
        ).fetchall()
        return [_document(r) for r in rows]

    def count(self) -> int:
        return int(self._conn.execute("SELECT count(*) FROM document").fetchone()[0])

    def ready_count(self) -> int:
        return int(
            self._conn.execute("SELECT count(*) FROM document WHERE state = 'ready'").fetchone()[0]
        )

    def ready_names(self) -> builtins.list[str]:
        """The file names of the Ready documents, newest first."""
        rows = self._conn.execute(
            "SELECT name FROM document WHERE state = 'ready' ORDER BY added_at DESC, rowid DESC"
        ).fetchall()
        return [r["name"] for r in rows]

    def next_waiting(self) -> Document | None:
        row = self._conn.execute(
            f"SELECT {_DOC_COLUMNS} FROM document WHERE state = 'waiting'"
            " ORDER BY added_at, rowid LIMIT 1"
        ).fetchone()
        return _document(row) if row else None

    def set_state(
        self,
        doc_id: str,
        state: DocState,
        *,
        reason: str | None = None,
        skipped_pages: int | None = None,
        read_at: int | None = None,
    ) -> None:
        """Move a document to a state; reason is stored as given, the other two only when given."""
        with writing(self._conn):
            self._conn.execute(
                "UPDATE document SET state = ?, reason = ?,"
                " skipped_pages = COALESCE(?, skipped_pages), read_at = COALESCE(?, read_at)"
                " WHERE id = ?",
                (state, reason, skipped_pages, read_at, doc_id),
            )

    def set_embed_model(self, doc_id: str, model: str | None) -> None:
        with writing(self._conn):
            self._conn.execute("UPDATE document SET embed_model = ? WHERE id = ?", (model, doc_id))

    def replace_chunks(self, doc_id: str, chunks: Sequence[ChunkIn]) -> builtins.list[str]:
        """Swap a document's passages for these (no vectors yet); returns their ids in order."""
        ids = [new_id() for _ in chunks]
        with writing(self._conn):
            self._conn.execute("DELETE FROM chunk WHERE document_id = ?", (doc_id,))
            self._conn.executemany(
                "INSERT INTO chunk (id, document_id, ordinal, page, heading, text)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (cid, doc_id, c.ordinal, c.page, c.heading, c.text)
                    for cid, c in zip(ids, chunks, strict=True)
                ],
            )
        return ids

    def chunks(self, ids: Sequence[str]) -> builtins.list[Chunk]:
        """The passages with these ids, in the order asked; unknown ids are left out."""
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        rows = self._conn.execute(
            f"SELECT {_CHUNK_COLUMNS} FROM chunk c WHERE c.id IN ({marks})", tuple(ids)
        ).fetchall()
        by_id = {r["id"]: _chunk(r) for r in rows}
        return [by_id[i] for i in ids if i in by_id]

    def document_chunks(self, doc_id: str) -> builtins.list[Chunk]:
        """All of one document's passages, in order."""
        rows = self._conn.execute(
            f"SELECT {_CHUNK_COLUMNS} FROM chunk c WHERE c.document_id = ? ORDER BY c.ordinal",
            (doc_id,),
        ).fetchall()
        return [_chunk(r) for r in rows]

    def finish_embedding(self, model: str) -> int:
        """Mark this model on every ready document whose passages all carry its vectors and that
        does not say so yet; returns how many were marked."""
        with writing(self._conn):
            cur = self._conn.execute(
                "UPDATE document SET embed_model = ?"
                " WHERE state = 'ready' AND (embed_model IS NULL OR embed_model != ?)"
                " AND EXISTS (SELECT 1 FROM chunk c WHERE c.document_id = document.id)"
                " AND NOT EXISTS (SELECT 1 FROM chunk c WHERE c.document_id = document.id"
                " AND (c.embed_model IS NULL OR c.embed_model != ?))",
                (model, model, model),
            )
        return cur.rowcount

    def stale_chunks(self, model: str, limit: int) -> builtins.list[tuple[Chunk, str]]:
        """Passages of ready documents not yet embedded by this model, with the document name."""
        rows = self._conn.execute(
            f"SELECT {_CHUNK_COLUMNS}, d.name AS doc_name FROM chunk c"
            " JOIN document d ON d.id = c.document_id"
            " WHERE d.state = 'ready' AND (c.embed_model IS NULL OR c.embed_model != ?)"
            " ORDER BY c.n LIMIT ?",
            (model, limit),
        ).fetchall()
        return [(_chunk(r), r["doc_name"]) for r in rows]

    def set_vectors(self, model: str, rows: Sequence[tuple[str, bytes]]) -> None:
        with writing(self._conn):
            self._conn.executemany(
                "UPDATE chunk SET vector = ?, embed_model = ? WHERE id = ?",
                [(vec, model, cid) for cid, vec in rows],
            )

    def vectors(self, model: str) -> tuple[builtins.list[str], bytes]:
        """Ids of ready documents' passages with a vector from this model, and those vectors
        (float32 bytes) joined in the same order."""
        rows = self._conn.execute(
            "SELECT c.id, c.vector FROM chunk c JOIN document d ON d.id = c.document_id"
            " WHERE d.state = 'ready' AND c.embed_model = ? AND c.vector IS NOT NULL"
            " ORDER BY c.n",
            (model,),
        ).fetchall()
        return [r["id"] for r in rows], b"".join(r["vector"] for r in rows)

    def match(self, fts_query: str, limit: int) -> builtins.list[tuple[str, float]]:
        """Passages of ready documents matching the query, best first, with their bm25 rank
        (lower is better)."""
        rows = self._conn.execute(
            "SELECT c.id, bm25(chunk_fts) AS rank FROM chunk_fts"
            " JOIN chunk c ON c.n = chunk_fts.rowid"
            " JOIN document d ON d.id = c.document_id"
            " WHERE chunk_fts MATCH ? AND d.state = 'ready'"
            " ORDER BY rank LIMIT ?",
            (fts_query, limit),
        ).fetchall()
        return [(r["id"], float(r["rank"])) for r in rows]

    def remove(self, doc_id: str) -> None:
        with writing(self._conn):
            self._conn.execute("DELETE FROM document WHERE id = ?", (doc_id,))

    def requeue_reading(self) -> tuple[int, int]:
        """After a restart, documents left Reading: the first time back to Waiting, marked
        `INTERRUPTED` in `reason` (the reader keeps the mark while it reads); the second time
        failed as damaged, so a file that never finishes cannot come back at every start.
        Returns how many went back and how many failed."""
        with writing(self._conn):
            failed = self._conn.execute(
                "UPDATE document SET state = 'failed', reason = 'damaged'"
                " WHERE state = 'reading' AND reason = ?",
                (INTERRUPTED,),
            ).rowcount
            requeued = self._conn.execute(
                "UPDATE document SET state = 'waiting', reason = ? WHERE state = 'reading'",
                (INTERRUPTED,),
            ).rowcount
        return requeued, failed

    def put_back_waiting(self, doc_id: str) -> None:
        """A read that let go for Evra closing: back to Waiting, its reason (any mark) as it was.
        Touches nothing unless the document is Reading."""
        with writing(self._conn):
            self._conn.execute(
                "UPDATE document SET state = 'waiting' WHERE id = ? AND state = 'reading'",
                (doc_id,),
            )
