"""The Assistant page's service (Task 9; spec §5.1-§5.11): chats kept in the database, or only in
memory ("Don't save this chat"); one reply at a time through the slot asking shares, each on its
own thread (`evra.services.assistant_reply`); Stop, regenerate, a choice or a chip, rename,
delete, continue with a summary, and the warm-up as the page opens. Refusals come in asking's
order: invalid, recording, note, busy (naming the chat whose reply holds the slot), unknown.
Questions, answers and titles go only to the owner's window and the database; logs get codes and
counts."""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import closing
from datetime import datetime
from datetime import time as time_of_day
from typing import Any, Literal, Protocol, get_args

import structlog

from evra.assistant.answer_json import apply_chip, apply_choice
from evra.assistant.commands import Preset, parse_command
from evra.assistant.commands import starters as starter_questions
from evra.assistant.compose import (
    carried_summary,
    general_system,
    meter,
    summary_kind,
    summary_turns,
)
from evra.assistant.general import Steer
from evra.assistant.lookup import CHOSEN, carried_private
from evra.assistant.plan import CheckedPlan, meetings_system, plan_from_json
from evra.assistant.reply import Request
from evra.assistant.title import first_title
from evra.assistant.views import chat_summary, message_view
from evra.config import LlmSettings
from evra.documents.search import DocumentSearch
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import ChatMessage, LlmProvider
from evra.notes.chat_copy import note_of_chat
from evra.notes.semantic import Embedder
from evra.paths import AppPaths
from evra.services.ask import PREFILL_SCHEMA, PREFILL_USER
from evra.services.assistant_reply import BATCH_S as BATCH_S
from evra.services.assistant_reply import KEPT, Env, Job, Reply, assistant_settings
from evra.services.assistant_reply import WATCH_S as WATCH_S
from evra.services.meetings import Emit
from evra.services.slot import JobSlot
from evra.services.views import clean_title
from evra.store.chats import Chat, ChatMode, Chats, ChatStore, MemoryChats, Message, SummaryKind
from evra.store.db import connect
from evra.store.notes import NoteStore
from evra.tasks.when import MORNING
from evra.web.gather import WebSources

log = structlog.get_logger(__name__)

AssistantRefusal = Literal["invalid", "recording", "note", "busy", "unknown"]
MAX_TEXT = 2000
PREPARE_EVERY_S = 240.0
GIVE_WAY_S = 2.0  # how long a question waits for a title call, or a delete for its reply, to end
_MODES: dict[str, ChatMode] = {"meetings": "meetings", "general": "general"}
_PRESETS: dict[str, Preset] = {name: name for name in get_args(Preset)}
_STEERS: dict[str, Steer] = {name: name for name in get_args(Steer)}
_PICKS = ("choice", "chip")
# a General answer given again starts over: all its outcome set goes, the stages in its answer too
_ANEW: dict[str, Any] = {
    "state": "asking", "text": "", "answer": None, "coverage": None, "action": None,
    "reason": None, "model": None, "prompt_version": None, "tokens_in": None,
    "tokens_out": None, "cached_tokens": None, "seconds": None, "dropped": 0, "meeting_ids": (),
    "spoken_ms": None,  # given again it is written, not said
}  # fmt: skip


class Talking(Protocol):
    """The Talk service (`evra.services.talk.TalkService`), as the chats need it."""

    @property
    def chat_id(self) -> str:
        """The chat a talk runs in; "" for none."""
        ...

    def live(self, message_id: str) -> dict[str, Any] | None: ...

    def end_in(self, chat_id: str, within_s: float) -> None: ...


def _refused(reason: AssistantRefusal) -> dict[str, Any]:
    return {"ok": False, "reason": reason}


def _cleaned(text: object) -> str | None:
    """A question as typed, trimmed: 1 to MAX_TEXT characters, its lines kept."""
    cleaned = text.strip() if isinstance(text, str) else ""
    return cleaned if 0 < len(cleaned) <= MAX_TEXT else None


def _request(mode: object, text: object, preset: object, person_id: object) -> Request | None:
    chosen = _MODES.get(mode) if isinstance(mode, str) else None
    question = _cleaned(text)
    starter = _PRESETS.get(preset) if isinstance(preset, str) else None
    if chosen is None or question is None or (preset is not None and starter is None):
        return None
    if person_id is not None and not isinstance(person_id, str):
        return None
    return Request(mode=chosen, text=question, preset=starter, person_id=person_id)


def _last_general(chats: Chats, answer: Message) -> tuple[Message, list[Message]] | None:
    """For the chat's last message when it is a General answer: its question, and the messages
    before that question. None for anything else."""
    messages = chats.messages(answer.chat_id)
    if answer.role != "assistant" or answer.mode != "general" or messages[-1].id != answer.id:
        return None
    asked = [m for m in messages if m.role == "user" and m.position < answer.position]
    if not asked:
        return None
    return asked[-1], [m for m in messages if m.position < asked[-1].position]


class AssistantService:
    def __init__(
        self,
        *,
        paths: AppPaths,
        llm: Callable[[], LlmSettings],
        emit: Emit,
        recording_busy: Callable[[], bool],
        note_busy: Callable[[], bool],
        slot: JobSlot,
        provider_factory: Callable[[LlmSettings], LlmProvider] = OllamaProvider,
        now: Callable[[], datetime] = datetime.now,
        clock: Callable[[], float] = time.monotonic,
        web: Callable[[], WebSources | None] = lambda: None,
        documents: Callable[[], DocumentSearch | None] = lambda: None,
        memory: MemoryChats | None = None,
        talk: Callable[[], Talking | None] = lambda: None,
        morning: Callable[[], time_of_day] = lambda: MORNING,
    ) -> None:
        self._morning = morning
        self._paths = paths
        self._llm = llm
        self._emit = emit
        self._recording_busy = recording_busy
        self._note_busy = note_busy  # a note being written (app.py)
        self._slot = slot  # asking's: one question or reply at a time
        self._provider_factory = provider_factory
        self._now = now
        self._clock = clock
        self._web = web  # the lookups General may use, or None while Web answers is off
        self._documents = documents  # the owner's documents, searched by My meetings' topics
        # "Don't save this chat"; Talk's too (app.py)
        self._memory = MemoryChats() if memory is None else memory
        self._talk = talk  # holds the slot while it runs, in one of these chats
        self._lock = threading.Lock()
        self._running: Reply | None = None
        self._preparing = False
        self._prepared: dict[ChatMode, float] = {}
        self.unread: dict[str, list[str]] = {}  # answers still to be read for tasks, by chat
        self._embedder: tuple[str, Embedder] | None = None  # the session's, by its model

    def list_chats(self) -> list[dict[str, Any]]:
        """Every chat, kept or not, the one changed last first."""
        with closing(self._connect()) as conn:
            chats = [*self._memory.list(), *ChatStore(conn).list()]
        chats.sort(key=lambda chat: chat.updated_at, reverse=True)
        running = self._reply()
        replying = running.chat_id if running is not None and running.replying else None
        return [chat_summary(chat, replying=chat.id == replying) for chat in chats]

    def open_chat(self, chat_id: object) -> dict[str, Any] | None:
        """RULING 5: {"chat", "messages", "meter", "note_id"}, an answer being written as it is
        now. `note_id`: the meeting that holds the chat's note, once one is written."""
        if not isinstance(chat_id, str):
            return None
        with closing(self._connect()) as conn:
            found = self._chat(conn, chat_id)
            if found is None:
                return None
            chats, chat = found
            running, talk = self._running_in(chat.id), self._talk()
            messages = [
                running.view(conn, m)
                if running is not None and m.id == running.answer_id
                else (talk and talk.live(m.id)) or message_view(conn, m)
                for m in chats.messages(chat.id)
            ]
            note_id = note_of_chat(conn, chat.id)
            if note_id is not None and NoteStore(conn).current_note(note_id) is None:
                note_id = None
        shown = chat_summary(chat, replying=running is not None and running.replying)
        kept = chat.summaries[summary_kind(chat.mode)]
        return {"chat": shown, "messages": messages, "meter": meter(kept.text), "note_id": note_id}

    def starters(self) -> dict[str, Any]:
        with closing(self._connect()) as conn:
            return starter_questions(conn, self._now())

    def ask(
        self,
        chat_id: object,
        mode: object,
        text: object,
        save: object = True,
        preset: object = None,
        person_id: object = None,
    ) -> dict[str, Any]:
        """Ask in a chat, or in a new one (`chat_id` None, kept unless `save` is False). Returns
        {"ok": True, "chat", "question", "answer"} at once; the answer is written as events."""
        request = _request(mode, text, preset, person_id)
        if request is None or not isinstance(save, bool):
            return _refused("invalid")
        if chat_id is not None and not isinstance(chat_id, str):
            return _refused("invalid")
        refused = self.take()
        if refused is not None:
            return refused
        return self._begin(lambda conn: self._ask_in(conn, chat_id, request, save))

    def stop(self, message_id: object) -> dict[str, Any]:
        """Stop the answer being written: it shows "Stopped" at once, with its text so far."""
        if not isinstance(message_id, str):
            return _refused("invalid")
        running = self._reply()
        if running is None or running.answer_id != message_id or not running.stop():
            return _refused("unknown")
        return {"ok": True}

    def regenerate(self, message_id: object, steer: object) -> dict[str, Any]:
        """The chat's last General answer, answered again in its place: again, shorter, longer."""
        how = _STEERS.get(steer) if isinstance(steer, str) else None
        if not isinstance(message_id, str) or how is None:
            return _refused("invalid")
        with closing(self._connect()) as conn:
            found = self._message(conn, message_id)
            if found is not None and _last_general(*found) is None:
                return _refused("invalid")
        refused = self.take()
        if refused is not None:
            return refused
        return self._begin(lambda conn: self._regenerate_in(conn, message_id, how))

    def choose(
        self, message_id: object, what: object, index: object, label: object
    ) -> dict[str, Any]:
        """Run the plan an answer keeps, with its choice or chip (`what`, `index` in its list)
        filled in by code, as a new question worded `label`: no plan call (RULING 18)."""
        text = _cleaned(label)
        if not (isinstance(what, str) and what in _PICKS) or text is None:
            return _refused("invalid")
        if not isinstance(message_id, str) or type(index) is not int:
            return _refused("invalid")
        with closing(self._connect()) as conn:
            found = self._message(conn, message_id)
            if found is not None and self._chosen(found[1], what, index) is None:
                return _refused("invalid")
        refused = self.take()
        if refused is not None:
            return refused
        return self._begin(lambda conn: self._choose_in(conn, message_id, what, index, text))

    def rename(self, chat_id: object, title: object) -> dict[str, Any]:
        """The owner's title for a chat: no proposed title replaces it."""
        cleaned = clean_title(title) if isinstance(title, str) else None
        if not isinstance(chat_id, str) or cleaned is None:
            return _refused("invalid")
        with closing(self._connect()) as conn:
            found = self._chat(conn, chat_id)
            if found is None:
                return _refused("unknown")
            found[0].rename(chat_id, cleaned, by_owner=True)
        return {"ok": True}

    def delete(self, chat_id: object) -> dict[str, Any]:
        """Delete a chat for good, a reply or a talk in it ended first (the window waits 5 s for
        Undo)."""
        if not isinstance(chat_id, str):
            return _refused("invalid")
        running = self._running_in(chat_id)
        if running is not None:
            running.end("stopped")
            running.finished.wait(GIVE_WAY_S)
        talk = self._talk()
        if talk is not None:
            talk.end_in(chat_id, GIVE_WAY_S)
        with closing(self._connect()) as conn:
            found = self._chat(conn, chat_id)
            return _refused("unknown") if found is None else {"ok": found[0].delete(chat_id)}

    def continue_chat(self, chat_id: object) -> dict[str, Any]:
        """A new chat in the same mode, kept or not as this one, titled "{title} (continued)",
        whose summaries are each this one's and the turns not folded into it yet (so My meetings
        is given its own answers only), at most CARRIED_TOKENS: `carried_summary`. The first reply
        that reads one folds it."""
        if not isinstance(chat_id, str):
            return _refused("invalid")
        with closing(self._connect()) as conn:
            found = self._chat(conn, chat_id)
            if found is None:
                return _refused("unknown")
            chats, chat = found
            messages = chats.messages(chat.id)
            new = chats.create(mode=chat.mode, title=f"{chat.title} (continued)")
            chats.fold(new.id, "private", carried_private(messages, chat), -1)
            kinds: tuple[SummaryKind, ...] = ("meetings", "whole")
            for kind in kinds:
                kept = chat.summaries[kind]
                turns = [turn for turn, _ in summary_turns(messages, kind, kept.upto)]
                chats.fold(new.id, kind, carried_summary(kept.text, turns), -1)
            return {"ok": True, "chat": chat_summary(chats.get(new.id), replying=False)}

    def prepare(self, mode: object) -> dict[str, Any]:
        """Warm the model with the mode's system block as the page opens (spec §5.10), as the Ask
        tab's pre-read: at most once per PREPARE_EVERY_S a mode, while nothing else needs it."""
        chosen = _MODES.get(mode) if isinstance(mode, str) else None
        if chosen is None or self._recording_busy() or self._note_busy():
            return {"ok": False}
        with self._lock:
            if self._slot.busy() or self._preparing:
                return {"ok": False}
            last = self._prepared.get(chosen)
            if last is not None and self._clock() - last < PREPARE_EVERY_S:
                return {"ok": False}
            self._prepared[chosen] = self._clock()
            self._preparing = True  # one warm-up at a time
        try:
            threading.Thread(
                target=self._prefill, args=(chosen,), name="assistant-prepare", daemon=True
            ).start()
        except Exception as exc:
            log.warning("prefill_not_started", error=type(exc).__name__)
            with self._lock:
                self._prepared.pop(chosen, None)
                self._preparing = False
            return {"ok": False}
        return {"ok": True}

    def recover(self) -> int:
        """At start: an answer a closed app left asking or streaming did not finish."""
        with closing(self._connect()) as conn:
            return ChatStore(conn).interrupted()

    def shutdown(self) -> None:
        """The window closed: nothing starts; a reply running ends with the app (`recover`), and
        the title call or the folds after one end now."""
        self._slot.close()
        running = self._reply()
        if running is not None:
            running.close()

    # --- internals -------------------------------------------------------------------------

    def _connect(self) -> sqlite3.Connection:
        return connect(self._paths.db_path)

    def _find[T](
        self, conn: sqlite3.Connection, look: Callable[[Chats], T]
    ) -> tuple[Chats, T] | None:
        """What `look` finds in memory, else in the database, with the store that holds it."""
        for chats in (self._memory, ChatStore(conn)):
            try:
                return chats, look(chats)
            except KeyError:
                continue
        return None

    def _chat(self, conn: sqlite3.Connection, chat_id: str) -> tuple[Chats, Chat] | None:
        return self._find(conn, lambda chats: chats.get(chat_id))

    def _message(self, conn: sqlite3.Connection, message_id: str) -> tuple[Chats, Message] | None:
        return self._find(conn, lambda chats: chats.message(message_id))

    def _reply(self) -> Reply | None:
        with self._lock:
            return self._running

    def _running_in(self, chat_id: str) -> Reply | None:
        running = self._reply()
        return running if running is not None and running.chat_id == chat_id else None

    def take(self) -> dict[str, Any] | None:
        """Take the slot (None), else say why not, in order: recording, note, busy. A talk takes
        it this way too (app.py), once a title call or a fold in its chat has ended."""
        if self._recording_busy():
            return _refused("recording")
        if self._note_busy():
            return _refused("note")
        if not self._slot.take() and not self.take_from_title():
            return self._busy()
        late: AssistantRefusal | None = (
            "recording" if self._recording_busy() else "note" if self._note_busy() else None
        )
        if late is not None:  # one began between those checks and the take: it goes first
            self._slot.release()
            return _refused(late)
        return None

    def take_from_title(self) -> bool:
        """A stored answer's title call, or the folds after it, gives way; the slot is taken once
        free (GIVE_WAY_S).
        A meeting's Ask tab takes it this way too (app.py), so its question is never refused."""
        running = self._reply()
        if running is None or not running.give_way():
            return False
        return self._slot.wait_free(GIVE_WAY_S) == "free" and self._slot.take()

    def _busy(self) -> dict[str, Any]:
        refusal = _refused("busy")
        running, talk = self._reply(), self._talk()
        chat_id = running.chat_id if running is not None else talk.chat_id if talk else ""
        if chat_id:
            with closing(self._connect()) as conn:
                found = self._chat(conn, chat_id)
            if found is not None:
                refusal["busy_chat"] = {"id": found[1].id, "title": found[1].title}
        return refusal

    def _begin(self, start: Callable[[sqlite3.Connection], dict[str, Any]]) -> dict[str, Any]:
        """`start`, with the slot taken; a failure before its reply starts frees it ("busy")."""
        try:
            with closing(self._connect()) as conn:
                return start(conn)
        except Exception as exc:  # e.g. a busy database: stay usable
            log.warning("assistant_not_started", error=type(exc).__name__)
            self._slot.release()
            return _refused("busy")

    def _ask_in(
        self, conn: sqlite3.Connection, chat_id: str | None, request: Request, save: bool
    ) -> dict[str, Any]:
        chats: Chats
        if chat_id is None:
            chats = ChatStore(conn) if save else self._memory
            chat = chats.create(mode=request.mode, title=first_title(request.text))
        else:
            found = self._chat(conn, chat_id)
            if found is None:
                self._slot.release()
                return _refused("unknown")
            chats, chat = found
            if chat.mode != request.mode:  # the switch follows the last question's mode
                chats.set_mode(chat.id, request.mode)
        return self._turn(conn, chats, chat.id, request)

    def _regenerate_in(
        self, conn: sqlite3.Connection, message_id: str, steer: Steer
    ) -> dict[str, Any]:
        found = self._message(conn, message_id)
        asked = None if found is None else _last_general(*found)
        if found is None or asked is None:  # gone, or another answer came after it meanwhile
            self._slot.release()
            return _refused("unknown" if found is None else "invalid")
        chats, answer = found
        answer = chats.update(answer.id, **_ANEW)
        question, history = asked
        request = Request(mode=question.mode, text=question.text, steer=steer)
        job = Job(chats.get(answer.chat_id), tuple(history), request, answer, False)
        return self._launch(conn, chats, job, question)

    def _choose_in(
        self, conn: sqlite3.Connection, message_id: str, what: str, index: int, text: str
    ) -> dict[str, Any]:
        found = self._message(conn, message_id)
        plan = None if found is None else self._chosen(found[1], what, index)
        if found is None or plan is None:
            self._slot.release()
            return _refused("unknown" if found is None else "invalid")
        chats, message = found
        if chats.get(message.chat_id).mode != "meetings":
            chats.set_mode(message.chat_id, "meetings")
        return self._turn(conn, chats, message.chat_id, Request("meetings", text, plan=plan))

    def _chosen(self, message: Message, what: str, index: int) -> CheckedPlan | None:
        """The answer's plan, its choice or chip filled in; None off its list or corrupted (C13)."""
        answer = message.answer or {}
        options = answer.get("choices" if what == "choice" else "chips")
        if message.role != "assistant" or not isinstance(options, list):
            return None
        if not 0 <= index < len(options):
            return None
        try:
            plan = plan_from_json(answer["plan"])
            if what == "choice":
                return apply_choice(plan, options[index], self._now())
            return apply_chip(plan, options[index])
        except (KeyError, ValueError, TypeError):
            return None

    def _turn(
        self, conn: sqlite3.Connection, chats: Chats, chat_id: str, request: Request
    ) -> dict[str, Any]:
        """Store the question `sent` and its answer `asking`, then start the reply."""
        history, mode = chats.messages(chat_id), self._answer_mode(conn, request)
        question = chats.add(
            chat_id,
            role="user",
            mode=request.mode,
            state="sent",
            text=request.text,
            kind=CHOSEN if request.plan or request.preset else None,
        )
        answer = chats.add(chat_id, role="assistant", mode=mode, state="asking")
        # the first answer kept: one that failed (Ollama not running) left nothing to name by
        first = not any(m.role == "assistant" and m.state in KEPT for m in history)
        job = Job(chats.get(chat_id), tuple(history), request, answer, first)
        return self._launch(conn, chats, job, question)

    def _answer_mode(self, conn: sqlite3.Connection, request: Request) -> ChatMode:
        """General for a General question or `/general …`: no evidence for My meetings."""
        if request.mode == "general":
            return "general"
        if request.preset is None and request.plan is None:
            command = parse_command(conn, request.text, self._now())
            if command is not None and command.general is not None:
                return "general"
        return "meetings"

    def _launch(
        self, conn: sqlite3.Connection, chats: Chats, job: Job, question: Message
    ) -> dict[str, Any]:
        """Start the reply; say at once what the window shows. No thread: the answer fails."""
        started = {
            "ok": True,
            "chat": chat_summary(job.chat, replying=True),
            "question": message_view(conn, question),
            "answer": message_view(conn, job.answer),
        }
        reply = Reply(job, self._env(None if job.chat.saved else self._memory))
        with self._lock:
            self._running = reply
        try:
            reply.start()
        except Exception as exc:
            log.warning("assistant_not_started", error=type(exc).__name__)
            with self._lock:
                self._running = None
            chats.update(job.answer.id, state="failed", reason="llm_error")  # else `_begin` frees
            self._slot.release()
            return _refused("busy")
        return started

    def _env(self, memory: MemoryChats | None) -> Env:
        return Env(
            connect=self._connect,
            memory=memory,
            llm=self._llm,
            provider_factory=self._provider_factory,
            embedder=self.embedder_for,
            now=self._now,
            emit=self._emit,
            recording_busy=self._recording_busy,
            note_busy=self._note_busy,
            ended=self._ended,
            web=self._web,
            documents=self._documents,
            unread=self.unread,
            morning=self._morning,
        )

    def _ended(self, reply: Reply) -> None:
        """A reply is over: let go of it, then free the slot."""
        with self._lock:
            if self._running is reply:
                self._running = None
        self._slot.release()

    def embedder_for(self, provider: LlmProvider, model: str) -> Embedder:
        """One embedder for the session, made again when the embedding model changes."""
        with self._lock:
            if self._embedder is None or self._embedder[0] != model:
                self._embedder = (model, Embedder(provider, model))
            return self._embedder[1]

    def _prefill(self, mode: ChatMode) -> None:
        try:
            settings = assistant_settings(self._llm())
            build = general_system if mode == "general" else meetings_system
            system = build(today=self._now().date())
            messages = [ChatMessage("system", system), ChatMessage("user", PREFILL_USER)]
            self._provider_factory(settings).chat_json(settings.model, messages, PREFILL_SCHEMA)
        except Exception as exc:  # a warm-up only: a real question reports its own errors
            log.info("prefill_failed", error=type(exc).__name__)
        finally:
            with self._lock:
                self._preparing = False
