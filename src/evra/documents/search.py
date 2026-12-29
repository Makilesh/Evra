"""Finding the passages of the owner's documents that answer a question: by words (SQLite FTS5)
and by meaning (a cosine over the stored vectors), fused by rank. The matrix of vectors is loaded
once and kept until `invalidate()`; a passage still without a vector (a document read part-way)
is judged by words alone. A question, a passage and a name are the owner's content, so logs carry
`documents_searched` (fts, vectors, kept, seconds) and `document_search_words_only` (the error's
class) and never any text."""

from __future__ import annotations

import re
import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from typing import Protocol

import numpy as np
import numpy.typing as npt
import structlog

from evra.documents.reader import _parts
from evra.llm.provider import LlmError
from evra.notes.bm25 import QUESTION_WORDS, STEM, tokenize
from evra.notes.semantic import Embedder, as_query
from evra.store.documents import Chunk, Document, DocumentStore

log = structlog.get_logger(__name__)

FTS_TOP = 30
VEC_TOP = 30
RRF_K = 60
PER_PAGE = 2
MAX_PASSAGES = 6
PASSAGE_MIN_WORDS = 0.5  # of the question's content words, when meaning is not available
# Measured 2026-12-25: drops only the unrelated (near misses 0.42-0.71, answers 0.53-0.83).
PASSAGE_MIN_COSINE = 0.45
DUPLICATE_OVERLAP = 0.8
PASSAGE_TASK = "Given a question, retrieve the document passages that answer it"

_Matrix = npt.NDArray[np.float32]


@dataclass(frozen=True)
class Hit:
    chunk_id: str
    document_id: str
    name: str
    ext: str
    page: int | None
    heading: str
    part: int  # position among the document's passages with this page and heading
    text: str
    cosine: float | None  # None when the passage has no vector or the question did not embed


class DocumentSearch(Protocol):
    def ready(self) -> int: ...

    def names(self) -> list[str]: ...

    def search(self, question: str, embedder: Embedder | None) -> list[Hit]: ...


def _content_words(question: str) -> list[str]:
    return [t for t in dict.fromkeys(tokenize(question)) if t not in QUESTION_WORDS]


def _covered(terms: list[str], tokens: set[str]) -> float:
    """The share of the question's words a passage holds. Words are cut to five characters, so
    "booked" and "booking" differ ("booke", "booki"): a cut-short word also counts when it
    shares its first four characters with one of the passage's; a shorter one ("meet") also counts
    when a passage word starts with it ("meeti")."""
    heads = {t[:4] for t in tokens}
    held = sum(
        1
        for t in terms
        if t in tokens
        or (len(t) == STEM and t[:4] in heads)
        or (len(t) < STEM and any(w.startswith(t) for w in tokens))
    )
    return held / len(terms)


def _fts_query(question: str) -> str:
    """The question's content words, whole and quoted, joined by OR, so the index's own stemmer
    treats them as it treated the passages (a cut-short word would miss "meeting", stored as
    "meet"). A word is dropped when its cut-short form is a stop word or a question word, as in
    `_content_words`. Words hold only letters, digits and underscores, so nothing in the
    question can break the syntax."""
    words = dict.fromkeys(re.findall(r"\w+", question.lower()))
    kept = [w for w in words if (t := tokenize(w)) and t[0] not in QUESTION_WORDS]
    return " OR ".join(f'"{w}"' for w in kept)


class DocumentIndex:
    def __init__(
        self, connect: Callable[[], sqlite3.Connection], embed_model: Callable[[], str]
    ) -> None:
        self._connect = connect
        self._embed_model = embed_model
        self._lock = threading.Lock()
        self._generation = 0
        self._built: tuple[str, list[str], _Matrix] | None = None  # model, ids, unit rows

    def invalidate(self) -> None:
        """The passages changed: the next search loads the vectors again."""
        with self._lock:
            self._generation += 1
            self._built = None

    def ready(self) -> int:
        with closing(self._connect()) as conn:
            return DocumentStore(conn).ready_count()

    def names(self) -> list[str]:
        """The Ready documents' file names, newest first."""
        with closing(self._connect()) as conn:
            return DocumentStore(conn).ready_names()

    def _matrix(self, conn: sqlite3.Connection) -> tuple[list[str], _Matrix]:
        model = self._embed_model()
        with self._lock:
            if self._built is not None and self._built[0] == model:
                return self._built[1], self._built[2]
            generation = self._generation
        ids, raw = DocumentStore(conn).vectors(model)  # read outside the lock
        matrix = np.zeros((0, 0), dtype=np.float32)
        if ids:
            matrix = np.frombuffer(raw, dtype="<f4").astype(np.float32).reshape(len(ids), -1)
            norms = np.linalg.norm(matrix, axis=1, keepdims=True)
            matrix = (matrix / np.where(norms == 0, 1.0, norms)).astype(np.float32)
        with self._lock:
            if generation == self._generation:  # nothing changed while it was read
                self._built = (model, ids, matrix)
        return ids, matrix

    def _question_vector(self, question: str, embedder: Embedder | None) -> _Matrix | None:
        if embedder is None:
            return None
        try:
            (values,) = embedder.vectors([as_query(question, PASSAGE_TASK)])
        except LlmError as exc:
            log.info("document_search_words_only", error=type(exc).__name__)
            return None
        q = np.asarray(values, dtype=np.float32)
        norm = float(np.linalg.norm(q))
        return q / norm if norm > 0 else None

    def search(self, question: str, embedder: Embedder | None) -> list[Hit]:
        started = time.monotonic()
        terms = _content_words(question)
        with closing(self._connect()) as conn:
            store = DocumentStore(conn)
            if store.ready_count() == 0:
                return []
            fts_query = _fts_query(question)
            try:
                fts = store.match(fts_query, FTS_TOP) if fts_query else []
            except sqlite3.OperationalError as exc:  # a query FTS5 cannot read finds nothing
                log.info("document_search_query_unreadable", error=type(exc).__name__)
                fts = []
            ids, matrix = self._matrix(conn)
            query = self._question_vector(question, embedder)
            if query is not None and matrix.shape[0] and matrix.shape[1] != query.shape[0]:
                query = None  # a vector of another width: words alone
            scores: dict[str, float] = {}
            cosines: dict[str, float] = {}
            vec_ranked: list[str] = []
            if query is not None and matrix.shape[0]:
                dots = matrix @ query
                order = np.argsort(-dots)[:VEC_TOP]
                vec_ranked = [ids[i] for i in order]
                cosines = {ids[i]: float(dots[i]) for i in range(len(ids))}
            for ranked in ([cid for cid, _ in fts], vec_ranked):
                for rank, cid in enumerate(ranked, 1):
                    scores[cid] = scores.get(cid, 0.0) + 1.0 / (RRF_K + rank)
            fused = sorted(scores, key=lambda c: -scores[c])
            chunks = store.chunks(fused)
            doc_ids = {c.document_id for c in chunks}
            docs = {d: doc for d in doc_ids if (doc := store.get(d)) is not None}
            hits = self._pick(chunks, docs, _part_numbers(store, doc_ids), cosines, terms)
        log.info(
            "documents_searched",
            fts=len(fts),
            vectors=len(vec_ranked),
            kept=len(hits),
            seconds=round(time.monotonic() - started, 3),
        )
        return hits

    @staticmethod
    def _pick(
        chunks: list[Chunk],
        docs: dict[str, Document],
        parts: dict[str, int],
        cosines: dict[str, float],
        terms: list[str],
    ) -> list[Hit]:
        kept: list[Hit] = []
        words: list[set[str]] = []
        per_page: dict[tuple[str, int | str], int] = {}
        for c in chunks:
            doc = docs.get(c.document_id)
            if doc is None:  # removed since its passages were read
                continue
            tokens = set(tokenize(c.text))
            cos = cosines.get(c.id)
            if cos is not None:
                if cos < PASSAGE_MIN_COSINE:
                    continue
            elif not terms or _covered(terms, tokens) < PASSAGE_MIN_WORDS:
                continue
            key = (c.document_id, c.page if c.page is not None else c.heading)
            if per_page.get(key, 0) >= PER_PAGE:
                continue
            if any(len(tokens & w) / len(tokens | w) >= DUPLICATE_OVERLAP for w in words if w):
                continue
            per_page[key] = per_page.get(key, 0) + 1
            words.append(tokens)
            kept.append(
                Hit(
                    chunk_id=c.id,
                    document_id=c.document_id,
                    name=doc.name,
                    ext=doc.ext,
                    page=c.page,
                    heading=c.heading,
                    part=parts.get(c.id, 1),
                    text=c.text,
                    cosine=cos,
                )
            )
            if len(kept) == MAX_PASSAGES:
                break
        return kept


def _part_numbers(store: DocumentStore, doc_ids: set[str]) -> dict[str, int]:
    out: dict[str, int] = {}
    for doc_id in doc_ids:
        mine = store.document_chunks(doc_id)
        out.update(zip((c.id for c in mine), _parts(mine), strict=True))
    return out
