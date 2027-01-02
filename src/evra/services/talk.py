"""Talk: a hands-free conversation with Evra in an Assistant chat (Talk design §5), one at a time.

A talk answers as General whatever the switch says, and may search the web with Web answers on. It
holds the slot that questions and replies share from its start until it is over, so nothing else
asks the model meanwhile. Its speech recognition, its speaking queue and its player are its own;
its voice comes from the worker that Settings' samples use, and those are refused while it runs.

Starting one takes the devices as a mic check does: Evra's voice is hushed, the meeting service's
`_mic_opening` is held, and the devices are listed again before the microphone opens. A recording
ends it (`end_for_recording`), before it says "loading" and again after: a talk that was just
opening then is either refused inside `_mic_opening` or ended by the second call. So nothing of a
talk opens between those calls and the recording's own listing of the devices.

The window hears `talk.state`, `talk.level` and `talk.turn`, and the answers as
`assistant.updated`. `_lock` guards which talk runs, for moments, and nothing is called under it.
Logs carry reasons and counts, never a word."""

from __future__ import annotations

import sqlite3
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager, closing
from datetime import datetime
from typing import Any, Final, Literal, Protocol

import structlog

from evra.assistant.views import chat_summary
from evra.audio.vad import silero_vad
from evra.capture.sources import CaptureError
from evra.config import LlmSettings, Settings
from evra.documents.search import DocumentSearch
from evra.llm.provider import LlmProvider
from evra.modelstore import is_ready, load_catalog
from evra.notes.semantic import Embedder
from evra.paths import AppPaths
from evra.services.assistant_reply import KEPT
from evra.services.meetings import Emit
from evra.services.slot import JobSlot
from evra.speech.player import Player
from evra.store.chats import Chat, ChatMode, Chats, ChatStore, MemoryChats
from evra.store.db import connect
from evra.talk.keeper import Keeper
from evra.talk.listen import Listener, ListenEvent
from evra.talk.mind import PartnerMind
from evra.talk.session import Microphone, Parts, Recogniser, TalkSession, Voice
from evra.talk.speak import SpeakingQueue, SpeechEvent
from evra.talk.teller import Teller
from evra.transcribe.cli import SPEECH_MODELS
from evra.web.gather import WebSources
from evra.workers.asr import AsrClient
from evra.workers.tts import Synthesizer

log = structlog.get_logger(__name__)

# "ended": the owner ended the talk while it was still opening, so there is nothing to say
TalkRefusal = Literal[
    "invalid", "recording", "note", "busy", "unknown",
    "no_model", "no_voice", "no_speech_model", "mic", "recogniser", "ended",
]  # fmt: skip
MAX_SAY: Final = 2000  # characters typed at once, as in the box
QUIET_S: Final = 2.0  # the longest a recording waits for a talk to go quiet
CLOSE_S: Final = 2.0  # and the window, as it closes, for one to end
VAD_ID: Final = SPEECH_MODELS[0]


class TalkVoice(Synthesizer, Protocol):
    """The voice worker's client (`evra.workers.tts.TtsClient`)."""

    def warm_up(self) -> None: ...


def _refused(reason: TalkRefusal, **more: Any) -> dict[str, Any]:
    return {"ok": False, "reason": reason, **more}


class TalkService:
    def __init__(
        self,
        *,
        paths: AppPaths,
        settings: Callable[[], Settings],
        emit: Emit,
        slot: JobSlot,
        memory: MemoryChats,
        take: Callable[[], dict[str, Any] | None],
        note_busy: Callable[[], bool],
        opening: Callable[[], AbstractContextManager[str]],
        voice_ready: Callable[[], bool],
        voice_id: Callable[[], str],
        voice: TalkVoice,
        provider_factory: Callable[[LlmSettings], LlmProvider],
        web: Callable[[], WebSources | None] = lambda: None,  # None while Web answers is off
        embedder: Callable[[LlmProvider, str], Embedder | None] = lambda provider, model: None,
        documents: Callable[[], DocumentSearch | None] = lambda: None,
        unread: dict[str, list[str]] | None = None,  # the Assistant's, by chat
        microphone: Callable[[Callable[[ListenEvent], None]], Microphone] | None = None,
        recogniser: Callable[[], Recogniser] | None = None,
        player: Callable[[], Player] = Player,
        now: Callable[[], datetime] = datetime.now,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._paths = paths
        self._settings = settings
        self._emit = Teller(emit)  # one for every talk, so that they are told of in order
        self._slot = slot
        self._memory = memory  # the chats that are not saved, shared with the Assistant
        self._take = take  # the slot, or why not: the Assistant's own refusals
        self._note_busy = note_busy
        self._opening = opening  # MeetingService.opening_for_talk
        catalogue = load_catalog()
        self._speech_models = [catalogue[model_id] for model_id in SPEECH_MODELS]
        self._voice_ready = voice_ready
        self._voice_id = voice_id
        self._synthesizer = voice
        self._provider_factory = provider_factory
        self._web = web
        self._embedder, self._documents = embedder, documents
        self._unread = {} if unread is None else unread
        self._mode: ChatMode = "general"  # the running talk's switch
        self._microphone = microphone or self._listener
        self._recogniser = recogniser or (lambda: AsrClient.for_models(paths.models_dir))
        self._player = player
        self._now = now
        self._clock = clock
        self._lock = threading.Lock()
        self._session: TalkSession | None = None  # until it is over
        self._last: TalkSession | None = None  # over, though its last words may still be stored
        self._closing = False
        self._past: list[TalkSession] = []  # over: words may come, or its chat be left unused

    # --- what the window asks ------------------------------------------------------------------

    def start(
        self, chat_id: object, save: object, mic_name: str, mode: object = None
    ) -> dict[str, Any]:
        """Begin a talk in a chat, or in a new one (`chat_id` None, kept unless `save` is False),
        on this microphone ("" = Windows' default). `mode`: the side the owner picked by hand;
        None for the one in Settings. Returns once it listens."""
        if not isinstance(save, bool) or not (chat_id is None or isinstance(chat_id, str)):
            return _refused("invalid")
        if mode not in (None, "general", "meetings"):
            return _refused("invalid")
        taken = self._take()
        if taken is not None:
            return taken
        picked: ChatMode = "meetings" if mode == "meetings" else "general"
        self._mode = self._settings().talk.starts_in if mode is None else picked
        try:
            refused = self._not_ready(chat_id)
            session = None if refused else self._new_session(chat_id, save)
        except Exception as exc:  # e.g. a busy database: stay usable
            log.warning("talk_not_started", error=type(exc).__name__)
            refused, session = None, None
        if session is None:  # the slot is still ours to give back
            self._slot.release()
            return refused or _refused("busy")
        return self._open(session, chat_id, mic_name)

    def say(self, text: object) -> dict[str, Any]:
        """What the owner typed: a turn of its own, answered aloud."""
        typed = text.strip() if isinstance(text, str) else ""
        if not 0 < len(typed) <= MAX_SAY:
            return _refused("invalid")
        return self._tell(lambda session: session.say(typed))

    def set_mode(self, mode: object) -> dict[str, Any]:
        """The switch, moved during a talk: from the next answer on."""
        if mode not in ("general", "meetings"):
            return _refused("invalid")

        def switch(session: TalkSession) -> bool:
            self._mode = "meetings" if mode == "meetings" else "general"
            session.switched()
            return True

        return self._tell(switch)

    def skip(self) -> dict[str, Any]:
        """Cut Evra off while it thinks or speaks, and listen again."""
        return self._tell(lambda session: session.skip())

    def end(self) -> dict[str, Any]:
        return self._tell(lambda session: session.end("owner"))

    def state(self) -> dict[str, Any]:
        """The talk as `talk.state` tells it; with none since the start, one that ended."""
        with self._lock:
            session = self._session or self._last
        if session is not None:
            return session.state()
        return {
            "state": "ended", "chat_id": "", "mic": "", "ended": "", "problem": "",
            "searching": False, "mode": "general", "seconds": 0,
        }  # fmt: skip

    # --- what the rest of the app asks -----------------------------------------------------------

    @property
    def running(self) -> bool:
        """From before the microphone opens until the slot is free again."""
        with self._lock:
            return self._session is not None

    @property
    def chat_id(self) -> str:
        """The running talk's chat; "" for none, or a new one still opening."""
        with self._lock:
            return "" if self._session is None else self._session.chat_id

    def live(self, message_id: str) -> dict[str, Any] | None:
        """The answer the talk is giving, as the window last heard of it."""
        with self._lock:
            session = self._session
        return None if session is None else session.live(message_id)

    def devices_free(self) -> bool:
        """Whether the devices may be listed again: no talk runs, and the last one's microphone
        and speaker are closed. One that Windows holds on to is asked again, once a call."""
        with self._lock:
            session, last = self._session, self._last
        return session is None and (last is None or last.quiet(QUIET_S))

    def end_for_recording(self) -> bool:
        """End the talk at once: a recording starts. True once its microphone is closed and
        nothing of it sounds, or there was none; False when that takes over QUIET_S, and the
        devices must not be listed again. Its last words are stored after this returns."""
        with self._lock:
            session = self._session or self._last
        if session is None:
            return True
        session.end("recording")
        quiet = session.quiet(QUIET_S)
        if not quiet:
            log.warning("talk_not_quiet_for_recording", seconds=QUIET_S)
        return quiet

    def end_in(self, chat_id: str, within_s: float) -> None:
        """End the talk in this chat, which is being deleted, and wait for its last words."""
        with self._lock:
            session = self._session or self._last
        if session is not None and session.chat_id == chat_id:
            session.end("owner")
            session.done.wait(within_s)

    def shutdown(self) -> None:
        """The window closed: none starts, and a talk ends, within CLOSE_S."""
        with self._lock:
            self._closing = True
            sessions = [*self._past, *([self._session] if self._session else [])]
        until = time.monotonic() + CLOSE_S
        for session in sessions:
            session.end("closing")
        for session in sessions:
            session.done.wait(max(0.0, until - time.monotonic()))
        self._drop_unused(None)

    # --- starting --------------------------------------------------------------------------------

    def _not_ready(self, chat_id: str | None) -> dict[str, Any] | None:
        if chat_id is not None:
            with closing(self._connect()) as conn:
                if self._find(conn, chat_id) is None:
                    return _refused("unknown")
        if self._settings().setup.notes_off:
            return _refused("no_model")
        if not self._voice_ready():
            return _refused("no_voice")
        if not all(is_ready(spec, self._paths.models_dir) for spec in self._speech_models):
            return _refused("no_speech_model")
        with self._lock:
            last = self._last
        if last is not None and not last.quiet(QUIET_S):
            return _refused(
                "mic",
                error="the microphone used before is still closing",
                hint="Wait a moment, or unplug or switch off a headset that isn't responding.",
            )
        self._drop_unused(chat_id)
        return None

    def _new_session(self, chat_id: str | None, save: bool) -> TalkSession | None:
        """None when the window has closed."""
        saved = save if chat_id is None else not self._in_memory(chat_id)
        memory = None if saved else self._memory
        keeper = Keeper(
            connect=self._connect,
            memory=memory,
            model=lambda: self._settings().llm.model,
            emit=self._emit,
            mode=lambda: self._mode,
        )
        keeper.chat_id = chat_id or ""

        def renamed() -> None:
            self._emit("chats.changed", {})

        mind = PartnerMind(
            connect=self._connect,
            memory=memory,
            llm=lambda: self._settings().llm,
            provider_factory=self._provider_factory,
            now=self._now,
            renamed=renamed,
            web=self._web,
            mode=lambda: self._mode,
            embedder=self._embedder,
            documents=self._documents,
            unread=self._unread,
            morning=lambda: self._settings().reminders.morning,
            emit=self._emit,
        )
        parts = Parts(
            microphone=self._microphone,
            voice=self._speaking_queue,
            voice_id=self._voice_id(),
            warm_voice=self._synthesizer.warm_up,
            recogniser=self._recogniser(),
            mind=mind,
            keeper=keeper,
            emit=self._emit,
            clock=self._clock,
            mode=lambda: self._mode,
        )
        session = TalkSession(parts, on_over=lambda: self._over(mind))
        with self._lock:
            closing_now = self._closing
            if not closing_now:
                self._session, self._last = session, None
        if closing_now:
            session.discard()
            return None
        session.start()
        return session

    def _open(self, session: TalkSession, chat_id: str | None, mic_name: str) -> dict[str, Any]:
        """Open the microphone, then the chat. From here on the session frees the slot."""
        refused = self._open_mic(session, chat_id, mic_name)
        if session.ended:  # why it did not open, or as its chat was opened
            told: dict[str, TalkRefusal] = {"recording": "recording", "recogniser": "recogniser"}
            refused = _refused(told.get(session.ended, "ended"))
        if isinstance(refused, Chat):
            return {"ok": True, "chat": chat_summary(refused, replying=False)}
        reason = refused["reason"]
        session.end(reason if reason in ("mic", "recording") else "owner")
        session.done.wait(QUIET_S)
        return refused

    def _open_mic(
        self, session: TalkSession, chat_id: str | None, mic_name: str
    ) -> Chat | dict[str, Any]:
        try:
            with self._opening() as busy:
                name = "" if busy else session.open_mic(mic_name)
        except CaptureError as exc:
            log.info("talk_mic_not_opened", error=type(exc).__name__)
            return _refused("mic", error=str(exc), hint=exc.hint)
        except Exception as exc:  # a sound stack that fails some other way: say so plainly
            log.warning("talk_mic_not_opened", error=type(exc).__name__)
            return _refused("mic", error=type(exc).__name__, hint="")
        if busy:
            return _refused("note" if self._note_busy() else "recording")
        if session.ended:
            return _refused("ended")
        try:
            chat, untitled, unnamed = self._chat_for(session, chat_id)
        except KeyError:  # it was deleted meanwhile
            return _refused("unknown")
        except Exception as exc:  # a busy database
            log.warning("talk_chat_not_opened", error=type(exc).__name__)
            return _refused("busy")
        session.opened(chat, name, untitled=untitled, unnamed=unnamed)
        return chat

    def _chat_for(self, session: TalkSession, chat_id: str | None) -> tuple[Chat, bool, bool]:
        """The talk's chat, whether its first words title it, and whether its first answer names
        it. A new one is made only now, so a microphone that can't open leaves none behind,
        unless something was typed meanwhile."""
        if chat_id is None:
            return session.new_chat(), False, True  # it already waits for a title
        with closing(self._connect()) as conn:
            found = self._find(conn, chat_id)
            if found is None:
                raise KeyError(chat_id)
            chats, chat = found
            messages = chats.messages(chat.id)
        answered = any(
            m.role == "assistant" and (m.state in KEPT or m.state == "cut") for m in messages
        )
        return chat, not (chat.title_set or messages), not (chat.title_set or answered)

    def _over(self, mind: PartnerMind) -> None:
        """The talk ended: another job may have the slot. Its last tasks are still to be found,
        unless a recording needs the model's room; a typed reply finds them then."""
        with self._lock:
            assert self._session is not None
            self._past.append(self._session)
            self._last, self._session = self._session, None
            over = self._last
        self._slot.release()
        if over.chat_id and over.ended in ("owner", "silence", "mic"):
            threading.Thread(
                target=self._catch_up, args=(mind, over.chat_id), name="talk-tasks", daemon=True
            ).start()

    def _catch_up(self, mind: PartnerMind, chat_id: str) -> None:
        try:
            mind.catch_up(chat_id)
        except Exception as exc:  # the chat was deleted, or the database is busy
            log.warning("talk_tasks_not_read", error=type(exc).__name__)

    # --- helpers ---------------------------------------------------------------------------------

    def _tell(self, what: Callable[[TalkSession], bool]) -> dict[str, Any]:
        with self._lock:
            session = self._session
        if session is None or not what(session):
            return _refused("unknown")
        return {"ok": True}

    def _drop_unused(self, chat_id: str | None) -> None:
        """Delete the chats that past talks made and nothing was said in. Not as a talk ends: the
        window still shows its chat, and the owner may type in it. Nor while words may still come
        to a chat, or for a talk that begins in it (`chat_id`)."""
        with self._lock:
            past = list(self._past)
            in_use = {each.chat_id for each in past if not each.done.is_set()} | {chat_id}
            unused = [each for each in past if each.done.is_set() and each.made not in in_use]
            self._past = [each for each in past if each not in unused]
        for each in unused:
            if not (made := each.made):
                continue
            try:
                with closing(self._connect()) as conn:
                    found = self._find(conn, made)
                    if found is not None:
                        chats, chat = found
                        if not chat.title_set and not chats.messages(made):
                            chats.delete(made)
            except sqlite3.Error as exc:
                log.warning("talk_chat_not_dropped", error=type(exc).__name__)
                with self._lock:
                    self._past.append(each)  # tried again at the next start, or the end

    def _connect(self) -> sqlite3.Connection:
        return connect(self._paths.db_path)

    def _find(self, conn: sqlite3.Connection, chat_id: str) -> tuple[Chats, Chat] | None:
        for chats in (self._memory, ChatStore(conn)):
            try:
                return chats, chats.get(chat_id)
            except KeyError:
                continue
        return None

    def _in_memory(self, chat_id: str) -> bool:
        try:
            self._memory.get(chat_id)
        except KeyError:
            return False
        return True

    def _listener(self, on_event: Callable[[ListenEvent], None]) -> Microphone:
        spec = next(spec for spec in self._speech_models if spec.id == VAD_ID)
        model = spec.directory(self._paths.models_dir) / "silero_vad.onnx"
        return Listener(vad=lambda: silero_vad(model), on_event=on_event)

    def _speaking_queue(self, on_event: Callable[[SpeechEvent], None]) -> Voice:
        return SpeakingQueue(self._synthesizer, self._player(), on_event)
