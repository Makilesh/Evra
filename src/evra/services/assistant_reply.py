"""One reply of the Assistant on its own thread (Task 9, RULING 20). It runs `run_reply` and sends
each stage to the window as it starts. Its text goes out in batches every BATCH_S, and is kept,
so a chat opened meanwhile shows the text sent so far; each live event carries the next count
(`seq`), so the window adds every later batch once. The outcome is stored with the stages it
took (RULING 22), then sent. After a chat's first answer, a title is proposed (A19). After one that
did not wait for a summary far behind, the summary is brought up to date, a step at a time.

A watcher ends the reply once a recording starts. The owner's Stop shows "Stopped" at once. A
question that arrives during the title call or those folds takes the slot from them. Logs carry
the mode, kind, state, stages, seconds and counts, never a question, an answer or a title."""

from __future__ import annotations

import dataclasses
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from datetime import time as time_of_day
from typing import Any, Literal

import structlog

from evra.assistant.compose import (
    NOT_HEARD,
    compose,
    due_fold,
    fold,
    general_system,
    history_turns,
    newest_turns,
    summary_kind,
)
from evra.assistant.plan import meetings_system
from evra.assistant.reply import AnswerKind, Deps, Outcome, Request, Stage, run_reply
from evra.assistant.title import propose_title
from evra.assistant.views import message_view
from evra.config import LlmSettings
from evra.documents.search import DocumentSearch
from evra.llm.cancel import Cancel
from evra.llm.provider import (
    ChatChunk,
    ChatMessage,
    ChatResult,
    LlmCancelled,
    LlmError,
    LlmProvider,
    Sampling,
)
from evra.notes.ask import ask_settings
from evra.notes.errors import NoteError
from evra.notes.job import failure_reason
from evra.notes.semantic import Embedder
from evra.services.meetings import Emit
from evra.store.chats import Chat, ChatMode, Chats, ChatStore, MemoryChats, Message, MessageState
from evra.tasks.find import asks_to_be_reminded
from evra.tasks.turn import TurnTasks, asks_more, reminder_words, tasks_of_turn
from evra.tasks.when import MORNING
from evra.web.gather import WebSources

log = structlog.get_logger(__name__)

BATCH_S = 0.1  # the spike's Q7: an event every 100 ms costs the window about a millisecond
WATCH_S = 0.25
READ_AHEAD = "..."  # the last message of a call made only so that Ollama holds the chat
GPU_ALL = 0.999  # less of the model than this in VRAM: answers will be slow (spec §5.9)
KEPT: tuple[MessageState, ...] = ("answered", "unchecked")  # an answer that names its chat
# "reply" while it is written, "stored" once its outcome is, "title" while A19 runs, "folding"
# while its chat's summary catches up, then "over"
Phase = Literal["reply", "stored", "title", "folding", "over"]


def assistant_settings(llm: LlmSettings) -> LlmSettings:
    """Every assistant call's settings: asking's (keep-alive 5m, its wait and its reply room) on
    the owner's model and context size, thinking off in this step (Decision 6)."""
    return ask_settings(llm.model_copy(update={"think": False}))


@dataclass(frozen=True)
class Job:
    """One reply: its chat as asked in, the messages before its question, the request, and the
    answer it fills (stored `asking`). `first`: the chat's first kept answer, then named (A19)."""

    chat: Chat
    history: tuple[Message, ...]
    request: Request
    answer: Message
    first: bool


@dataclass(frozen=True)
class Env:
    """What a reply runs with, from the service."""

    connect: Callable[[], sqlite3.Connection]
    memory: MemoryChats | None  # the chat's store when it is not saved
    llm: Callable[[], LlmSettings]
    provider_factory: Callable[[LlmSettings], LlmProvider]
    embedder: Callable[[LlmProvider, str], Embedder]  # the session's
    now: Callable[[], datetime]
    emit: Emit
    recording_busy: Callable[[], bool]
    ended: Callable[[Reply], None]  # the service lets go of the reply and frees the slot
    web: Callable[[], WebSources | None] = lambda: None  # asked per reply: Web answers on or off
    documents: Callable[[], DocumentSearch | None] = lambda: None  # what My meetings searches
    note_busy: Callable[[], bool] = lambda: False  # a note is being made, or waits for the slot
    # answers whose question was not read for tasks, since another question came: by chat.
    # shortcut: kept while Evra runs, as a closed app reads none of them; store it if that is missed
    unread: dict[str, list[str]] = dataclasses.field(default_factory=dict)
    morning: Callable[[], time_of_day] = lambda: MORNING  # a reminder's time on a day with none


@dataclass(frozen=True)
class _Live:
    state: MessageState
    text: str
    stage: Stage | None
    stages: tuple[dict[str, Any], ...]
    cpu: bool
    seq: int  # the live events sent so far: the view reflects them all
    kind: AnswerKind | None  # once the plan has picked it ("detail" reads lines)


class Reply:
    """One reply while it runs. Its state is under `_lock`; its events go out one at a time and
    in order under `_sending`, which is always taken first.

    Every live event (a stage's or Stop's `assistant.updated`, each `assistant.delta`) carries the
    next `seq`, taken under `_lock` with the change it sends. A view of the answer while it is
    written shows the seq of the last event sent and only the text already sent, so the window
    adds each later piece once, in order, whenever it read the view."""

    def __init__(self, job: Job, env: Env) -> None:
        self.job = job
        self._env = env
        self._lock = threading.Lock()
        self._sending = threading.Lock()
        self._cancel = Cancel()  # the reply's, then the title call's
        self._phase: Phase = "reply"
        self._halt: str | None = None  # why it was ended: no title call follows
        self._stopped = False  # the owner's Stop, already shown
        self._streaming = False
        self._text: list[str] = []
        self._pending: list[str] = []  # text not sent yet
        self._sent: list[str] = []  # text sent in a delta
        self._seq = 0  # the live events sent
        self._thinking: list[str] = []
        self._stage: Stage | None = None
        self._stages: list[dict[str, Any]] = []
        self._kind: AnswerKind | None = None
        self._cpu = False
        self._tasks_read = False  # before the answer, since a reminder was asked for
        self._deltas = 0
        self._over = threading.Event()  # the reply's thread is done: the watcher ends
        self.finished = threading.Event()  # and the slot is free again

    @property
    def chat_id(self) -> str:
        return self.job.answer.chat_id

    @property
    def answer_id(self) -> str:
        return self.job.answer.id

    @property
    def replying(self) -> bool:
        """False once only its chat's summary is still being brought up to date."""
        with self._lock:
            return self._phase not in ("folding", "over")

    def start(self) -> None:
        """Start the watcher, then the reply. Raises if a thread can't start; then none runs."""
        watcher = threading.Thread(target=self._watch, name="assistant-watch", daemon=True)
        worker = threading.Thread(target=self._run, name="assistant-reply", daemon=True)
        watcher.start()
        try:
            worker.start()
        except BaseException:
            self._over.set()
            raise

    def stop(self) -> bool:
        """The owner's Stop: end the reply and show it "Stopped", with its text so far, at once.
        False once its outcome is stored: nothing is left to stop."""
        with self._sending:
            with self._lock:
                if self._phase != "reply":
                    return False
                if self._stopped:
                    return True
                self._stopped = True
                self._seq += 1
                live = self._live()
            self._cancel.set("stopped")
            with closing(self._env.connect()) as conn:
                self._send(self._live_view(conn, live))
        return True

    def give_way(self) -> bool:
        """A question arrived. Once the answer is stored, the title call and the folds after it
        (running or to come) give way to it; the chat keeps its title and the folds done. False
        while the answer is written."""
        with self._lock:
            if self._phase == "reply":
                return False
            self._halt = self._halt or "title"
            cancel = self._cancel
        cancel.set("title")
        return True

    def end(self, reason: str) -> None:
        """End whatever runs, the title call and the folds included (a recording, a delete)."""
        with self._lock:
            self._halt = self._halt or reason
            cancel = self._cancel
        cancel.set(reason)

    def close(self) -> None:
        """The app is closing: end the title call or the folds under way, and start none. An
        answer still being written is left to end with the app."""
        with self._lock:
            self._halt = self._halt or "closing"
            writing, cancel = self._phase == "reply", self._cancel
        if not writing:
            cancel.set("closing")

    def view(self, conn: sqlite3.Connection, message: Message) -> dict[str, Any]:
        """The answer as it is now: while it is written, its state, its text so far and its
        stage; once stored, as stored (its steps kept with it) with the CPU notice."""
        with self._lock:
            live = self._live() if self._phase == "reply" else None
            cpu = self._cpu
        if live is not None:
            return self._live_view(conn, live)
        return message_view(conn, message, cpu=cpu)

    # --- the reply's own thread ----------------------------------------------------------------

    def _run(self) -> None:
        started = time.monotonic()
        outcome: Outcome | None = None
        titled = False
        seconds: float | None = None  # the answer's and its title's, not the folds' after them
        try:
            with closing(self._env.connect()) as conn:
                memory = self._env.memory
                chats: Chats = ChatStore(conn) if memory is None else memory
                settings = assistant_settings(self._env.llm())
                outcome, provider = self._reply(conn, chats, settings)
                stored = self._store(conn, chats, outcome)
                if provider is not None and stored is not None and self._names_the_chat(stored):
                    titled = self._title(chats, provider, settings)
                if provider is not None and stored is not None:
                    self._find_tasks(conn, chats, provider, settings, stored)
                seconds = time.monotonic() - started
                if provider is not None and stored is not None:
                    self._catch_up(chats, provider, settings, stored)
        except Exception as exc:  # never leave the slot taken
            log.warning("assistant_reply_failed", error=type(exc).__name__)
        finally:
            self._over.set()
            with self._lock:
                self._phase = "over"
            self._env.ended(self)
            self._env.emit("chats.changed", {})  # its chat is no longer replying, maybe renamed
            took = time.monotonic() - started if seconds is None else seconds
            self._log(outcome, took, titled)
            self.finished.set()

    def _reply(
        self, conn: sqlite3.Connection, chats: Chats, settings: LlmSettings
    ) -> tuple[Outcome, LlmProvider | None]:
        try:
            provider = self._env.provider_factory(settings)

            def on_share(share: float | None) -> None:
                self._on_share(conn, chats, share)

            deps = Deps(
                provider=_Checked(provider, settings.model, on_share),
                connect=self._env.connect,
                llm=settings,
                embedder=self._env.embedder(provider, settings.embedding_model),
                now=self._env.now,
                web=self._env.web(),
                documents=self._env.documents(),
            )
            reminded = self._remind_first(conn, chats, deps.provider, settings)
            if reminded is not None:
                return reminded, provider
            outcome = run_reply(
                deps,
                self.job.chat,
                self.job.history,
                self.job.request,
                on_stage=lambda stage, n, kind: self._on_stage(conn, chats, stage, n, kind),
                on_delta=self._on_delta,
                on_fold=lambda kind, text, upto: chats.fold(self.chat_id, kind, text, upto),
                cancel=self._cancel,
            )
            return outcome, provider
        except Exception as exc:  # a provider that refuses its settings, a busy database
            reason = failure_reason(exc) if isinstance(exc, LlmError | NoteError) else "llm_error"
            log.warning("assistant_reply_failed", error=type(exc).__name__)
            return self._failed(reason, settings), None

    def _failed(self, reason: str, settings: LlmSettings) -> Outcome:
        """A reply that failed before it could run (C10: My meetings' kind is "topic")."""
        return Outcome(
            state="failed",
            kind="answer" if self.job.answer.mode == "general" else "topic",
            text="",
            answer=None,
            coverage=None,
            action=None,
            reason=reason,
            meeting_ids=(),
            model=settings.model,
            prompt_version="",
            tokens_in=0,
            tokens_out=0,
            cached_tokens=0,
            seconds=0.0,
            dropped=0,
        )

    def _on_share(self, conn: sqlite3.Connection, chats: Chats, share: float | None) -> None:
        """The CPU check, before the reply's first model call: a model not loaded yet is
        "loading"; one partly on the CPU gives the answer the CPU notice."""
        if share is None:
            self._on_stage(conn, chats, "loading", None)
        elif share < GPU_ALL:
            with self._lock:
                self._cpu = True

    def _on_stage(
        self,
        conn: sqlite3.Connection,
        chats: Chats,
        stage: Stage,
        count: int | None,
        kind: AnswerKind | None = None,
    ) -> None:
        if stage == "writing" and not self._streaming:
            chats.update(self.answer_id, state="streaming")  # so a restart sees it unfinished
        with self._sending:
            with self._lock:
                self._streaming = self._streaming or stage == "writing"
                self._stage = stage
                self._kind = kind or self._kind
                self._stages.append({"stage": stage, "count": count})
                if self._stopped:  # the window has it stopped already
                    return
                self._seq += 1
                live = self._live()
            self._send(self._live_view(conn, live))

    def _on_delta(self, text: str, thinking: str) -> None:
        with self._lock:
            self._text.append(text)
            self._pending.append(text)
            self._thinking.append(thinking)

    def _store(self, conn: sqlite3.Connection, chats: Chats, outcome: Outcome) -> Message | None:
        """Send the text still waiting, store the outcome with the steps it took in its answer
        (RULING 22; one that took none is stored as it is), then send it. None when it was not
        stored: the chat is gone, or the database refused (the window still hears)."""
        with self._sending:
            with self._lock:
                self._phase = "stored"
                self._stage = None
                stages = [dict(s) for s in self._stages]
            self._send_waiting()
        fields = _fields(outcome)
        if stages:
            fields["answer"] = {**(outcome.answer or {}), "stages": stages}
        try:
            stored = chats.update(self.answer_id, **fields)
        except KeyError:  # deleted meanwhile
            return None
        except Exception as exc:
            log.warning("assistant_answer_not_stored", error=type(exc).__name__)
            self._send(self.view(conn, dataclasses.replace(self.job.answer, **fields)))
            return None
        self._send(self.view(conn, stored))
        return stored

    def _read_for_tasks(self) -> bool:
        """A question the owner wrote: not a starter, a choice, or an answer given again."""
        request = self.job.request
        return request.preset is None and request.plan is None and request.steer is None

    def _tasks_of(
        self,
        conn: sqlite3.Connection,
        chats: Chats,
        provider: LlmProvider,
        settings: LlmSettings,
        answer_id: str,
        cancel: Cancel,
    ) -> TurnTasks:
        turn = tasks_of_turn(
            conn,
            provider,
            model=settings.model,
            chat=chats.get(self.chat_id),
            messages=chats.messages(self.chat_id),
            answer_id=answer_id,
            cancel=cancel,
            morning=self._env.morning(),
        )
        if turn.found:
            self._env.emit("promises.changed", {})
        for message_id in turn.moved_from:  # its row stands under this turn now, or is gone
            self._send(message_view(conn, chats.message(message_id)))
        return turn

    def _remind_first(
        self,
        conn: sqlite3.Connection,
        chats: Chats,
        provider: LlmProvider,
        settings: LlmSettings,
    ) -> Outcome | None:
        """When the owner asks to be reminded, the reminder is set before any answer, and code
        says for when. None when there is more to answer, or no task was found."""
        text = self.job.request.text
        if not self._read_for_tasks() or not asks_to_be_reminded(text):
            return None
        started = time.monotonic()
        try:
            turn = self._tasks_of(conn, chats, provider, settings, self.answer_id, self._cancel)
        except LlmCancelled as exc:
            stopped = self._failed(exc.reason, settings)
            return dataclasses.replace(stopped, state="stopped", kind="reminded")
        except LlmError as exc:  # the model answers, and it is read again after that
            log.info("tasks_not_read", reason=failure_reason(exc), waiting=1)
            return None
        self._tasks_read = True
        said = reminder_words(turn.shown, self.job.answer.created_at)
        if not said or asks_more(text, turn.found):
            return None
        took = time.monotonic() - started
        outcome = self._failed("", settings)
        return dataclasses.replace(
            outcome, state="answered", kind="reminded", text=said, reason=None, seconds=took
        )

    def _find_tasks(
        self,
        conn: sqlite3.Connection,
        chats: Chats,
        provider: LlmProvider,
        settings: LlmSettings,
        stored: Message,
    ) -> None:
        """After the answer: the tasks in its question, and in those that an earlier reply had no
        time to read (A30). A new question ends it, and the next reply reads what is left."""
        waiting = self._env.unread.pop(self.chat_id, [])
        called = self._tasks_read
        if stored.state not in ("stopped", "failed") and self._read_for_tasks():
            waiting += [] if self._tasks_read else [stored.id]
        while waiting:
            with self._lock:
                if self._halt is not None:
                    break
                self._phase = "title"
                self._cancel = cancel = Cancel()
            called = True
            try:
                turn = self._tasks_of(conn, chats, provider, settings, waiting[0], cancel)
            except LlmError as exc:
                log.info("tasks_not_read", reason=failure_reason(exc), waiting=len(waiting))
                if cancel.is_set():
                    break
                waiting.pop(0)  # a call that failed by itself is not tried again
                continue
            if turn.shown:
                self._send(message_view(conn, chats.message(waiting[0])))
            waiting.pop(0)
        if waiting:
            self._env.unread[self.chat_id] = waiting
        elif called:
            self._read_ahead(chats, provider, settings, stored.mode)

    def _read_ahead(
        self, chats: Chats, provider: LlmProvider, settings: LlmSettings, mode: ChatMode
    ) -> None:
        """Have the model read the chat again: A30 pushed it out of Ollama's memory, and the next
        answer would start half a second later. Not with Web answers on, whose own first call
        does the same."""
        if mode == "general" and self._env.web() is not None:
            return
        with self._lock:
            if self._halt is not None:
                return
            self._phase = "title"
            self._cancel = cancel = Cancel()
        kept = chats.get(self.chat_id).summaries[summary_kind(mode)]
        messages = chats.messages(self.chat_id)
        turns = newest_turns(history_turns(messages, mode=mode, after=kept.upto))
        build = general_system if mode == "general" else meetings_system
        system = build(today=self._env.now().date(), summary=kept.text)
        try:
            provider.chat_json(
                settings.model,
                compose(system, turns, READ_AHEAD).messages,
                {"type": "object", "properties": {}},
                max_output_tokens=1,
                cancel=cancel,
            )
        except LlmError as exc:
            log.info("chat_not_read_ahead", reason=failure_reason(exc))

    def _names_the_chat(self, stored: Message) -> bool:
        return self.job.first and stored.state in KEPT

    def _title(self, chats: Chats, provider: LlmProvider, settings: LlmSettings) -> bool:
        """After the chat's first answer: A19 on the chat's answered turns as stored, under
        its mode's own system block (RULING 21). A title the owner gave, a question or a
        recording keeps the chat's title. True when the chat was renamed."""
        chat = chats.get(self.chat_id)
        kept = chat.summaries[summary_kind(chat.mode)]
        read = history_turns(chats.messages(chat.id), mode=chat.mode, after=kept.upto)
        turns = newest_turns([turn for turn in read if turn.answer != NOT_HEARD])
        if chat.title_set or not turns:
            return False
        with self._lock:
            if self._halt is not None:
                return False
            self._phase = "title"
            self._cancel = cancel = Cancel()
        build = general_system if chat.mode == "general" else meetings_system
        system = build(today=self._env.now().date(), summary=kept.text)
        try:
            title = propose_title(
                provider, model=settings.model, system=system, turns=turns, cancel=cancel
            )
        except LlmError as exc:
            log.info("chat_not_titled", reason=failure_reason(exc))
            return False
        return title is not None and chats.rename(chat.id, title, by_owner=False)

    def _catch_up(
        self, chats: Chats, provider: LlmProvider, settings: LlmSettings, stored: Message
    ) -> None:
        """When the summary the answer read was too far behind to fold before it (`Due.more`),
        fold it now, a step at a time, each kept as it is made. Only the messages before the
        question just answered: its answer may still be given again in its place. A question, a
        recording, a delete or the app closing ends the step under way; a note waits for that
        step only."""
        if stored.state in ("stopped", "failed") or not self.job.history:
            return
        last = self.job.history[-1].position
        kind = summary_kind(stored.mode)
        build = general_system if stored.mode == "general" else meetings_system
        steps = 0
        while not self._env.note_busy():
            kept = chats.get(self.chat_id).summaries[kind]
            before = [m for m in chats.messages(self.chat_id) if m.position <= last]
            due = due_fold(before, kind, kept)
            if due is None or (steps == 0 and not due.more):  # the next reply folds one step
                break
            with self._lock:
                if self._halt is not None:
                    break
                self._phase = "folding"
                self._cancel = cancel = Cancel()
            if steps == 0:
                self._env.emit("chats.changed", {})  # its chat is no longer replying
            try:
                text = fold(
                    provider,
                    model=settings.model,
                    system=build(today=self._env.now().date()),
                    summary=kept.text,
                    turns=due.turns,
                    cancel=cancel,
                )
            except LlmError as exc:
                log.info("chat_not_folded", reason=failure_reason(exc), steps=steps)
                return
            if not text or not chats.fold(self.chat_id, kind, text, due.upto):
                break
            steps += 1
        if steps:
            log.info("chat_folded", kind=kind, steps=steps)

    # --- the watcher's thread ------------------------------------------------------------------

    def _watch(self) -> None:
        """Every BATCH_S the text waiting goes out; every WATCH_S, a recording that has started
        ends the reply, its title call too."""
        now = time.monotonic()
        flush_at, check_at = now + BATCH_S, now + WATCH_S
        while not self._over.wait(max(0.0, min(flush_at, check_at) - time.monotonic())):
            now = time.monotonic()
            if now >= flush_at:
                with self._sending:
                    self._send_waiting()
                flush_at = now + BATCH_S
            if now >= check_at:
                check_at = now + WATCH_S
                if self._env.recording_busy():
                    self.end("recording")

    # --- events ---------------------------------------------------------------------------------

    def _send_waiting(self) -> None:
        """One `assistant.delta` with the text waiting and the next seq, unless the owner stopped
        it or nothing waits: a seq is only ever taken by an event sent (the caller holds
        `_sending`)."""
        with self._lock:
            text, thinking = "".join(self._pending), "".join(self._thinking)
            self._pending.clear()
            self._thinking.clear()
            if self._stopped or not (text or thinking):
                return
            self._deltas += 1
            self._seq += 1
            seq = self._seq
            self._sent.append(text)
        self._env.emit(
            "assistant.delta",
            {
                "chat_id": self.chat_id,
                "message_id": self.answer_id,
                "seq": seq,
                "text": text,
                "thinking": thinking,
            },
        )

    def _live(self) -> _Live:
        """The answer now (the caller holds `_lock`): while it is written, only the text already
        sent, as the next delta carries the rest; once stopped, all of it, as no batch follows."""
        state: MessageState = "asking"
        if self._stopped:
            state = "stopped"
        elif self._streaming:
            state = "streaming"
        return _Live(
            state,
            "".join(self._text if self._stopped else self._sent),
            None if self._stopped else self._stage,
            tuple(dict(s) for s in self._stages),
            self._cpu,
            self._seq,
            self._kind,
        )

    def _live_view(self, conn: sqlite3.Connection, live: _Live) -> dict[str, Any]:
        reason = "stopped" if live.state == "stopped" else None
        kind = live.kind or self.job.answer.kind
        answer = dataclasses.replace(self.job.answer, state=live.state, reason=reason, kind=kind)
        return message_view(
            conn,
            answer,
            live_text=live.text,
            stage=live.stage,
            stages=live.stages,
            cpu=live.cpu,
            seq=live.seq,
        )

    def _send(self, view: dict[str, Any]) -> None:
        self._env.emit("assistant.updated", {"chat_id": self.chat_id, "message": view})

    def _log(self, outcome: Outcome | None, seconds: float, titled: bool) -> None:
        with self._lock:
            stages, deltas, cpu = [s["stage"] for s in self._stages], self._deltas, self._cpu
        log.info(
            "assistant_reply",
            mode=self.job.request.mode,
            kind=None if outcome is None else outcome.kind,
            state="failed" if outcome is None else outcome.state,
            reason="llm_error" if outcome is None else outcome.reason,
            stages=stages,
            seconds=round(seconds, 2),
            deltas=deltas,
            cpu=cpu,
            titled=titled,
        )


def _fields(outcome: Outcome) -> dict[str, Any]:
    """The outcome as its answer's stored fields: an Outcome has exactly those."""
    return {f.name: getattr(outcome, f.name) for f in dataclasses.fields(outcome)}


class _Checked:
    """The reply's provider. Just before the reply's first model call it reads how much of the
    model is in VRAM (`gpu_share`, spec §5.9), so a reply that calls no model (a starter's list)
    shows no notice. Every call goes on to the provider as it came."""

    def __init__(
        self, provider: LlmProvider, model: str, on_share: Callable[[float | None], None]
    ) -> None:
        self.name = provider.name
        self._provider = provider
        self._model = model
        self._on_share = on_share
        self._checked = False

    def _check(self, cancel: Cancel | None) -> None:
        if self._checked or (cancel is not None and cancel.is_set()):
            return
        self._checked = True
        try:
            share = self._provider.gpu_share(self._model)
        except LlmError:  # the call itself says what is wrong
            return
        self._on_share(share)

    def chat_json(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        schema: Mapping[str, Any],
        *,
        max_output_tokens: int | None = None,
        cancel: Cancel | None = None,
    ) -> ChatResult:
        self._check(cancel)
        return self._provider.chat_json(
            model, messages, schema, max_output_tokens=max_output_tokens, cancel=cancel
        )

    def chat_stream(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        *,
        sampling: Sampling,
        think: bool,
        max_output_tokens: int,
        cancel: Cancel | None = None,
    ) -> Iterator[ChatChunk]:
        self._check(cancel)
        return self._provider.chat_stream(
            model,
            messages,
            sampling=sampling,
            think=think,
            max_output_tokens=max_output_tokens,
            cancel=cancel,
        )

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        return self._provider.embed(model, texts)

    def installed_models(self) -> list[str]:
        return self._provider.installed_models()

    def load(self, model: str) -> None:
        self._provider.load(model)

    def gpu_share(self, model: str) -> float | None:
        return self._provider.gpu_share(model)
