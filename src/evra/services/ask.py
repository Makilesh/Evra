"""Asking a meeting a question from the window (Ask a meeting, task 6): one question at a time,
answered on a daemon thread, announced with `question.updated`. A prefill warms the model with
the meeting's shared system message while the owner types; for a call too long to read whole it
loads the model and embeds the call's parts instead. Each of the two meetings asked most
recently keeps its embedder for the session, so a long call's parts are embedded once.

One question at a time is the `JobSlot`, which an assistant reply takes too: while either is
being written, the other is refused as "busy" (BUILD.md §8.3).

Nothing slow, and no event, runs while holding the lock. Question and answer text go only to the
owner's window and the database; logs get codes and counts.
"""

from __future__ import annotations

import sqlite3
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from typing import Any, Literal

import structlog

from evra.config import LlmSettings
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import ChatMessage, LlmError, LlmProvider
from evra.notes.ask import (
    MAX_QUESTION_CHARS,
    ask_meeting,
    ask_settings,
    build_ask_messages,
    clean_question,
    embed_parts,
    whole_meeting_fits,
)
from evra.notes.context import estimate_tokens
from evra.notes.errors import NoteError
from evra.notes.job import failure_reason
from evra.notes.semantic import Embedder
from evra.notes.user_notes import meeting_context
from evra.paths import AppPaths
from evra.services.meetings import Emit
from evra.services.slot import JobSlot
from evra.services.views import question_view
from evra.store.db import connect
from evra.store.meetings import MeetingStore, Utterance
from evra.store.notepad import NoteLine, NotepadStore
from evra.store.questions import QuestionStore, StoredQuestion

log = structlog.get_logger(__name__)

# Why a question is not taken, checked in this order: bad input, a recording under way, a note
# being written (RC11), another question or a reply, then a meeting with nothing transcribed.
AskRefusal = Literal["invalid", "recording", "note", "busy", "no_transcript"]
# what the window is shown of an answer: the question, its lines' starts, the typed lines
_Shown = tuple[StoredQuestion, Mapping[str, int], Sequence[NoteLine]]
PREPARE_EVERY_S = 240.0
EMBEDDERS_KEPT = 2  # meetings whose vectors stay in memory, the most recently asked
PREFILL_USER = 'Reply with {"ready": true}.'
PREFILL_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"ready": {"type": "boolean"}},
    "required": ["ready"],
}


class AskService:
    def __init__(
        self,
        *,
        paths: AppPaths,
        llm: Callable[[], LlmSettings],
        emit: Emit,
        recording_busy: Callable[[], bool],
        note_busy: Callable[[], bool],
        provider_factory: Callable[[LlmSettings], LlmProvider] = OllamaProvider,
        clock: Callable[[], float] = time.monotonic,
        slot: JobSlot | None = None,
        title_gives_way: Callable[[], bool] = lambda: False,
    ) -> None:
        self._paths = paths
        # an Assistant chat's title call gives way, the slot then taken (spec §5.3, app.py)
        self._title_gives_way = title_gives_way
        self._llm = llm
        self._emit = emit
        self._recording_busy = recording_busy
        self._note_busy = note_busy  # a note being written (app.py)
        self._provider_factory = provider_factory
        self._clock = clock
        self._slot = slot or JobSlot()  # shared with the Assistant (app.py)
        self._lock = threading.Lock()
        self._preparing = False
        self._prepared: dict[str, float] = {}
        self._embedders: OrderedDict[tuple[str, str], Embedder] = OrderedDict()

    def ask(self, meeting_id: object, question: object) -> dict[str, Any]:
        cleaned = clean_question(question) if isinstance(question, str) else None
        if not isinstance(meeting_id, str) or cleaned is None:
            return {"ok": False, "reason": "invalid"}
        if self._recording_busy():
            return {"ok": False, "reason": "recording"}
        if self._note_busy():
            return {"ok": False, "reason": "note"}
        if not self._slot.take() and not self._title_gives_way():
            return {"ok": False, "reason": "busy"}
        late = "recording" if self._recording_busy() else "note" if self._note_busy() else None
        if late is not None:  # one began between those checks and the take: it goes first
            self._release()
            return {"ok": False, "reason": late}
        stored: StoredQuestion | None = None
        try:
            conn = connect(self._paths.db_path)
            try:
                if not _has_lines(MeetingStore(conn), meeting_id):
                    self._release()
                    return {"ok": False, "reason": "no_transcript"}
                stored = QuestionStore(conn).add(meeting_id, cleaned)
            finally:
                conn.close()
            threading.Thread(
                target=self._answer, args=(stored,), name="ask-answer", daemon=True
            ).start()
        except Exception as exc:  # e.g. a busy database or no thread: stay usable
            log.warning("question_not_started", error=type(exc).__name__)
            if stored is not None:
                self._fail(stored, "llm_error")  # never leave an asking row without a thread
            self._release()
            return {"ok": False, "reason": "busy"}
        return {"ok": True, "question": question_view(stored, {})}

    def prepare(self, meeting_id: object) -> dict[str, Any]:
        if not isinstance(meeting_id, str) or self._recording_busy() or self._note_busy():
            return {"ok": False}
        with self._lock:
            if self._slot.busy() or self._preparing:
                return {"ok": False}
            last = self._prepared.get(meeting_id)
            if last is not None and self._clock() - last < PREPARE_EVERY_S:
                return {"ok": False}
            self._prepared[meeting_id] = self._clock()
            self._preparing = True  # one pre-read at a time
        try:
            plan = self._prefill_plan(meeting_id)
            if plan is not None:
                threading.Thread(
                    target=self._prefill, args=(meeting_id, plan), name="ask-prepare", daemon=True
                ).start()
        except Exception as exc:
            log.warning("prefill_not_started", error=type(exc).__name__)
            plan = None
        if plan is None:
            with self._lock:
                self._prepared.pop(meeting_id, None)
                self._preparing = False
            return {"ok": False}
        return {"ok": True}

    def recover(self) -> int:
        conn = connect(self._paths.db_path)
        try:
            return QuestionStore(conn).interrupted()
        finally:
            conn.close()

    def shutdown(self) -> None:
        """The window closed: no question (and, through the shared slot, no reply) starts."""
        self._slot.close()

    # --- internals -------------------------------------------------------------------------

    def _release(self) -> None:
        self._slot.release()

    def _prefill_plan(self, meeting_id: str) -> str | list[Utterance] | None:
        """What to read ahead: the meeting's shared system message when the whole meeting fits
        one prompt with a 500-character question (the cache a question reuses); otherwise its
        lines, whose parts a question would rank; None when it has no lines. The history is left
        out, as `ask_meeting` decides: it drops the oldest exchanges before it reads parts."""
        conn = connect(self._paths.db_path)
        try:
            meetings = MeetingStore(conn)
            if not _has_lines(meetings, meeting_id):
                return None
            version_id = meetings.current_transcript_version(meeting_id)
            assert version_id is not None
            utterances = meetings.utterances(version_id)
            context, _ = meeting_context(conn, meeting_id)  # what a question sends (RB1)
        finally:
            conn.close()
        user = build_ask_messages(context, "x" * MAX_QUESTION_CHARS, ())[0][1].content
        if not whole_meeting_fits(context, estimate_tokens(user), ask_settings(self._llm())):
            return utterances
        return context.system

    def _prefill(self, meeting_id: str, plan: str | list[Utterance]) -> None:
        """A whole call: the system message read once, so questions reuse it. A long call: the
        model loaded, then its parts embedded into the meeting's embedder (§8.3: the language
        model first, the embeddings after), so each question embeds only its query."""
        llm = self._llm()
        settings = ask_settings(llm)
        try:
            provider = self._provider_factory(settings)
            if isinstance(plan, str):
                provider.chat_json(
                    llm.model,
                    [ChatMessage("system", plan), ChatMessage("user", PREFILL_USER)],
                    PREFILL_SCHEMA,
                )
            else:
                try:
                    provider.load(llm.model)
                except Exception as exc:  # the parts can still be embedded
                    log.info("prefill_failed", error=type(exc).__name__)
                embed_parts(self._embedder(meeting_id, provider, llm.embedding_model), plan)
        except Exception as exc:  # a warm-up only: the real question reports its own errors
            log.info("prefill_failed", error=type(exc).__name__)
        finally:
            with self._lock:
                self._preparing = False

    def _embedder(self, meeting_id: str, provider: LlmProvider, model: str) -> Embedder:
        """The meeting's embedder for the session, kept for the EMBEDDERS_KEPT meetings used most
        recently; the pre-read and the questions about one meeting share it (and take turns)."""
        key = (meeting_id, model)
        with self._lock:
            embedder = self._embedders.pop(key, None)
            if embedder is None:
                embedder = Embedder(provider, model)
            self._embedders[key] = embedder  # now the most recent
            while len(self._embedders) > EMBEDDERS_KEPT:
                self._embedders.popitem(last=False)
        return embedder

    def _answer(self, stored: StoredQuestion) -> None:
        outcome: _Shown | None = None
        reason = "llm_error"
        try:
            outcome = self._answer_and_store(stored)
        except (LlmError, NoteError) as exc:
            reason = failure_reason(exc)
            log.info("question_failed", reason=reason)
        except Exception as exc:  # never leave the question asking
            log.warning("question_job_failed", error=type(exc).__name__)
        try:
            if outcome is None:
                outcome = (self._fail(stored, reason), {}, ())
        finally:
            self._release()
        self._emit(
            "question.updated",
            {"meeting_id": stored.meeting_id, "question": question_view(*outcome)},
        )

    def _answer_and_store(self, asked: StoredQuestion) -> _Shown:
        llm = self._llm()
        settings = ask_settings(llm)
        conn = connect(self._paths.db_path)
        try:
            meetings, questions = MeetingStore(conn), QuestionStore(conn)
            version_id = meetings.current_transcript_version(asked.meeting_id)
            utterances = meetings.utterances(version_id) if version_id else []
            # the meeting's shared context, its notes included (RB1); NoTranscript without lines
            context, notes = meeting_context(conn, asked.meeting_id)
            provider = self._provider_factory(settings)
            result = ask_meeting(
                provider,
                model=llm.model,
                meeting=meetings.get_meeting(asked.meeting_id),
                utterances=utterances,
                question=asked.text,
                settings=settings,
                history=questions.history(asked.meeting_id),
                notes=notes,
                context=context,
                # the same Ollama: a long call's parts and the answer's points by meaning too,
                # on the meeting's embedder, so its parts are embedded once a session
                embedder=self._embedder(asked.meeting_id, provider, llm.embedding_model),
            )
            assert version_id is not None  # ask_meeting raised NoTranscript otherwise
            stored = questions.answer(asked.id, result, transcript_version_id=version_id)
            # the typed lines too: a point from the notes quotes its line, as a note's does. They
            # only add quotes: the answer is stored, so a read that fails leaves it without them.
            lines: Sequence[NoteLine] = ()
            try:
                lines = NotepadStore(conn).lines(asked.meeting_id)
            except sqlite3.Error as exc:
                log.warning("answer_quotes_not_read", error=type(exc).__name__)
            return stored, {u.id: u.start_ms for u in utterances}, lines
        finally:
            conn.close()

    def _fail(self, asked: StoredQuestion, reason: str) -> StoredQuestion:
        """Store the failure; if even that cannot be written, still say it in memory so the
        window hears back."""
        try:
            conn = connect(self._paths.db_path)
            try:
                return QuestionStore(conn).fail(asked.id, reason)
            finally:
                conn.close()
        except Exception as exc:
            log.warning("question_not_marked", error=type(exc).__name__)
            return replace(asked, state="failed", reason=reason)


def _has_lines(meetings: MeetingStore, meeting_id: str) -> bool:
    try:
        meetings.get_meeting(meeting_id)
    except KeyError:
        return False
    version_id = meetings.current_transcript_version(meeting_id)
    return version_id is not None and meetings.has_utterances(version_id)
