"""One hands-free conversation as it runs: the thread that carries out its rules.

`evra.talk.conversation` decides; this does. The session's thread takes one event at a time from
its queue and never waits for anything else. What can take time is done by others, each in the
order it was asked, and comes back as an event:

    talk-ears    the recogniser: load it, then one stretch of speech after another
    talk-mind    the AI model: replies, and what runs in the background. Its load as the talk
                 begins has a thread of its own, which only the talk's end stops
    talk-pen     the chat's store, and what the window is told, in that order. Telling only puts
                 it in a queue (`evra.talk.teller`), so a window that hangs holds nothing up
    talk-mouth   the speaking queue's `begin`, `add` and `cut`, which may wait for quiet
    talk-close   the microphone's `stop`

`hold`, `release`, `mute` and `unmute` only set something, so the session's thread calls them.

Locks: `_gate` guards the queue's last moment and whether the microphone may be opened. It is held
for moments, nothing is called under it but the queue's own `put`, and no other lock of Evra's is
taken under it. No lock is held while the window is told something.
"""

from __future__ import annotations

import queue
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final, Protocol

import structlog

from evra.asr.engine import Segment
from evra.audio.frames import Int16Array
from evra.audio.vad import SpeechSegment
from evra.capture.sources import CaptureError
from evra.llm.cancel import Cancel
from evra.notes.job import failure_reason
from evra.store.chats import Chat, ChatMode
from evra.talk import messages as c
from evra.talk.conversation import Conversation
from evra.talk.keeper import Keeper
from evra.talk.listen import ListenEvent
from evra.talk.mind import Mind
from evra.talk.pieces import Piece
from evra.talk.speak import SpeechEvent, VoiceFailed
from evra.workers.protocol import WorkerCrashed

log = structlog.get_logger(__name__)

OPENING_S: Final = 0.8  # how long a closing microphone waits for one still opening
WORDS_S: Final = 15.0  # for one stretch, 20 s at most, which takes well under a second
RELOAD_S: Final = 60.0  # to load the recogniser, and for a second try, by a new worker


class Microphone(Protocol):
    """`evra.talk.listen.Listener`."""

    def start(self, mic_name: str) -> str: ...

    def mute(self) -> None: ...

    def unmute(self) -> None: ...

    def stop(self) -> bool: ...


class Voice(Protocol):
    """`evra.talk.speak.SpeakingQueue`."""

    def begin(self, voice_id: str, *, held: bool = False) -> int: ...

    def add(self, piece: Piece) -> None: ...

    def finish(self) -> None: ...

    def hold(self) -> bool: ...

    def release(self) -> None: ...

    def cut(self) -> bool: ...

    def shutdown(self) -> bool: ...


class Recogniser(Protocol):
    """A talk's own speech-to-text worker (`evra.workers.asr.AsrClient`)."""

    def warm_up(self, timeout_s: float) -> None: ...

    def transcribe(self, pcm: Int16Array, *, timeout_s: float) -> list[Segment]: ...

    def drop(self) -> None: ...


@dataclass(frozen=True)
class Parts:
    """What a talk is made of. Each is its own, but for the voice's worker."""

    microphone: Callable[[Callable[[ListenEvent], None]], Microphone]
    voice: Callable[[Callable[[SpeechEvent], None]], Voice]
    voice_id: str
    warm_voice: Callable[[], None]
    recogniser: Recogniser
    mind: Mind
    keeper: Keeper
    emit: Callable[[str, Mapping[str, Any]], object]  # must not wait for the window (`Teller`)
    clock: Callable[[], float] = time.monotonic
    mode: Callable[[], ChatMode] = lambda: "general"  # the switch, for the window


class _Hand:
    """A thread that does what it is asked, in order."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._jobs: queue.SimpleQueue[Callable[[], object] | None] = queue.SimpleQueue()
        threading.Thread(target=self._run, name=name, daemon=True).start()

    def do(self, job: Callable[[], object]) -> None:
        self._jobs.put(job)

    def close(self) -> None:
        """Once what it was asked so far is done."""
        self._jobs.put(None)

    def _run(self) -> None:
        while (job := self._jobs.get()) is not None:
            try:
                job()
            except Exception as exc:  # it must do the next one all the same
                log.warning("talk_job_failed", by=self._name, error=type(exc).__name__)


class TalkSession:
    """`start`, then `open_mic` and `opened`; `end` at any time. Any thread may call these.
    `on_over` is called once, from the pen, when the talk has ended: another job may run then."""

    def __init__(self, parts: Parts, *, on_over: Callable[[], None]) -> None:
        self._parts = parts
        self._keeper = parts.keeper
        self._looks_in = "web"  # where the answer under way looks things up
        self._clock = parts.clock
        self._on_over = on_over
        self._rules = Conversation()
        self._events: queue.SimpleQueue[c.Event] = queue.SimpleQueue()
        self._gate = threading.Lock()
        self._shut = False  # nothing more is taken from the queue
        self._end_asked = ""  # why, though the rules may not have it yet
        self._ending = False  # no microphone opens any more
        self._mic_name = ""
        self._began = self._clock()
        self._state: dict[str, Any] = {}
        self._reply_cancel = Cancel()
        self._help_cancel = Cancel()
        self._load_cancel = Cancel()  # set by the talk's end only
        self._deaf = False  # the recogniser could not be loaded
        self._voicing = 0  # the reply that the speaking queue was last given
        self._opening = threading.Event()  # clear while a microphone is being opened
        self._opening.set()
        self._mic_told = threading.Event()  # the two results below are known
        self._voice_told = threading.Event()
        self._mic_closed = self._voice_quiet = False
        self._is_over = False
        self.done = threading.Event()  # every word is stored, and the threads end

        self._mic = parts.microphone(self._told)
        self._voice = parts.voice(self._told)
        self._ears, self._mind = _Hand("talk-ears"), _Hand("talk-mind")
        self._pen, self._mouth = _Hand("talk-pen"), _Hand("talk-mouth")

    # --- from other threads --------------------------------------------------------------------

    @property
    def chat_id(self) -> str:
        return self._keeper.chat_id

    @property
    def ended(self) -> str:
        """Why the talk ended, or is ending; "" while it runs."""
        return self._rules.ended or self._end_asked

    def state(self) -> dict[str, Any]:
        """The last `talk.state` that was sent, or is on its way."""
        return self._state

    def live(self, message_id: str) -> dict[str, Any] | None:
        return self._keeper.live(message_id)

    def start(self) -> None:
        """Begin, with the microphone still to be opened."""
        self._tell("opening", "")
        self._ask(self._ears, self._load_ears, c.EarsReady(False))
        self._load_model()
        self._warm_voice()
        threading.Thread(target=self._run, name="talk-session", daemon=True).start()

    def open_mic(self, mic_name: str) -> str:
        """Blocks while Windows opens it, and gives its whole name. CaptureError when it can't be
        opened, or the talk ended first; it is closed then."""
        with self._gate:
            if self._ending:
                raise CaptureError("the talk ended before the microphone opened")
            self._opening.clear()
        try:
            name = self._mic.start(mic_name)
            with self._gate:
                ending = self._ending
            if ending:  # and who closes it may have given up waiting for it to open
                self._mic.stop()
                raise CaptureError("the talk ended before the microphone opened")
            return name
        finally:
            self._opening.set()

    def new_chat(self) -> Chat:
        """The chat of a talk that was given none."""
        return self._keeper.new_chat()

    @property
    def made(self) -> str:
        """The chat this talk made; "" for none."""
        return self._keeper.made

    def discard(self) -> None:
        """Instead of `start`: let go of a talk that won't begin."""
        for hand in (self._ears, self._mind, self._pen, self._mouth):
            hand.close()
        self._voice.shutdown()

    def opened(self, chat: Chat, mic_name: str, *, untitled: bool, unnamed: bool) -> None:
        """The microphone is open, in this chat. `untitled`: the first words become its title;
        `unnamed`: its first answer names it."""
        self._keeper.chat_id = chat.id
        if untitled:
            self._keeper.untitled = True
        self._mic_name, self._began = mic_name, self._clock()
        self._post(c.Opened(unnamed))

    def say(self, text: str) -> bool:
        return self._post(c.Say(text))

    def switched(self) -> None:
        """The switch was moved: the next answer goes by it, and the window hears."""

        def tell() -> None:
            if not self._is_over:
                self._state = {**self._state, "mode": self._parts.mode()}
                self._parts.emit("talk.state", self._state)

        self._pen.do(tell)

    def skip(self) -> bool:
        return self._post(c.Skip())

    def end(self, reason: c.EndReason) -> bool:
        self._end_asked = self._end_asked or reason
        return self._post(c.End(reason))

    def quiet(self, within_s: float) -> bool:
        """For a talk that was told to end: whether its microphone is closed and nothing of it
        sounds, waiting up to `within_s` for that. One that gave up is asked once more."""
        if self._mic_told.is_set() and self._voice_told.is_set():
            self._mic_closed = self._mic_closed or self._mic.stop()
            self._voice_quiet = self._voice_quiet or self._voice.cut()
        else:
            until = time.monotonic() + within_s
            for told in (self._mic_told, self._voice_told):
                told.wait(max(0.0, until - time.monotonic()))
        return self._mic_closed and self._voice_quiet

    def _post(self, event: c.Event) -> bool:
        """False once the talk is done, and the event dropped."""
        with self._gate:
            if self._shut:
                return False
            self._events.put(event)
            return True

    def _told(self, event: ListenEvent | SpeechEvent) -> None:
        self._post(event)

    # --- the session's thread ------------------------------------------------------------------

    def _run(self) -> None:
        try:
            while not self._shut:
                self._step(self._next())
        except Exception as exc:  # a fault in the rules must not leave the microphone open
            log.error("talk_failed", error=type(exc).__name__)
            self._abandon()
        self._let_go()

    def _next(self) -> c.Event:
        at = self._rules.next_at()
        try:
            return self._events.get(timeout=None if at is None else max(0.0, at - self._clock()))
        except queue.Empty:
            return c.Tick()

    def _step(self, event: c.Event) -> None:
        for action in self._rules.handle(event, self._clock()):
            self._carry_out(action)

    def _carry_out(self, action: c.Action) -> None:
        match action:
            case c.Mute(on):
                (self._mic.mute if on else self._mic.unmute)()
            case c.CloseMic():
                self._go_quiet()
            case c.Transcribe(stretch, segment):
                self._ask(
                    self._ears,
                    lambda: c.Heard(stretch, self._words(segment)),
                    c.Heard(stretch, None),
                )
            case c.Store() as turn:
                self._ask(
                    self._pen,
                    lambda: c.Stored(turn.turn, self._keeper.store(turn)),
                    c.Stored(turn.turn, "failed"),
                )
            case c.Grow() as grown:
                self._pen.do(lambda: self._keeper.grow(grown))
            case c.Show() as shown:
                self._pen.do(lambda: self._keeper.show(shown))
            case c.Finish() as end:
                self._pen.do(lambda: self._keeper.finish(end))
            case c.Think(reply, said):
                self._reply_cancel = cancel = Cancel()
                self._ask(
                    self._mind,
                    lambda: self._think(reply, said, cancel),
                    c.ReplyFailed(reply, "llm_error"),
                )
            case c.StopThinking():
                self._reply_cancel.set("talk")
            case c.Background() as call:
                self._help_cancel = helping = Cancel()
                self._ask(
                    self._mind,
                    lambda: self._help(call, helping),
                    c.BackgroundDone(call.number, False),
                )
            case c.StopBackground():
                self._help_cancel.set("talk")
            case c.BeginVoice(reply):
                self._ask(self._mouth, lambda: self._begin(reply), VoiceFailed(reply, "error"))
            case c.Speak(pieces, last):
                self._mouth.do(lambda: self._speak(pieces, last))
            case c.Hold():
                self._voice.hold()
            case c.Release():
                self._voice.release()
            case c.Cut(reply):
                self._ask(self._mouth, lambda: self._cut(reply), c.Quiet(reply))
            case c.WarmVoice():
                self._warm_voice()
            case c.Tell(state, problem, searching):
                self._tell(state, problem, searching)
            case c.TellLevel(level):
                self._parts.emit("talk.level", {"level": round(level, 3)})
            case c.Over():
                self._pen.do(self._over)
            case c.Done():
                self._shut_down()

    def _ask(self, hand: _Hand, work: Callable[[], c.Event], failed: c.Event) -> None:
        """Have `hand` do `work` and post what comes of it. Something always comes: `failed` when
        it broke off, so the rules never wait for an answer in vain."""

        def job() -> None:
            event = failed
            try:
                event = work()
            finally:
                self._post(event)

        hand.do(job)

    def _shut_down(self) -> None:
        """Take nothing more in, but for what came before now: it may be typed words."""
        with self._gate:
            self._shut = True
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                return
            self._step(event)

    def _abandon(self) -> None:
        with self._gate:
            self._shut = True
        self._reply_cancel.set("talk")
        self._help_cancel.set("talk")
        self._go_quiet()
        self._pen.do(self._keeper.abandon)
        self._pen.do(self._over)

    def _let_go(self) -> None:
        """The last of it. A piece, a load or a call under way is not waited for."""
        recogniser = self._parts.recogniser
        for hand in (self._mind, self._mouth):
            hand.close()
        self._ears.do(recogniser.drop)  # should it have begun to load just after the next line
        self._ears.close()
        threading.Thread(target=recogniser.drop, name="talk-let-go", daemon=True).start()
        self._pen.do(self.done.set)
        self._pen.close()
        log.info(
            "talk_ended",
            why=self._rules.ended,
            turns=self._rules.turns,
            replies=self._rules.replies,
            seconds=self._seconds(),
        )

    # --- what the others do --------------------------------------------------------------------

    def _load_ears(self) -> c.Event:
        """What is said meanwhile waits its turn. One that can't be loaded is not tried again for
        each stretch: that could take a minute every time."""
        self._deaf = True
        self._parts.recogniser.warm_up(RELOAD_S)
        self._deaf = False
        return c.EarsReady(True)

    def _load_model(self) -> None:
        """Load the AI model on a thread of its own: a turn that ends meanwhile cancels what runs
        in the background, and a load that is cancelled starts over."""

        def load() -> None:
            try:
                self._parts.mind.load(self._load_cancel)
            except Exception as exc:  # the first reply tries again, and says why
                log.info("talk_model_not_loaded", error=type(exc).__name__)
            else:
                self._post(c.ModelLoaded())

        threading.Thread(target=load, name="talk-model-load", daemon=True).start()

    def _words(self, segment: SpeechSegment) -> str | None:
        """What was said, "" for no words, None when the recogniser failed on it."""
        if self._deaf:
            return None
        for last_try in (False, True):  # one that crashed or hung was replaced by a new one
            limit = RELOAD_S if last_try else WORDS_S
            try:
                heard = self._parts.recogniser.transcribe(segment.pcm, timeout_s=limit)
                return " ".join(part.text for part in heard if part.text)
            except (WorkerCrashed, TimeoutError) as exc:
                log.warning("talk_not_transcribed", error=type(exc).__name__, last_try=last_try)
            except Exception as exc:
                log.warning("talk_not_transcribed", error=type(exc).__name__, last_try=True)
                break
        return None

    def _think(self, reply: int, said: str, cancel: Cancel) -> c.Event:
        def on_text(text: str) -> None:
            self._post(c.ReplyText(reply, text))

        self._looks_in = "meetings" if self._parts.mode() == "meetings" else "web"

        def on_search() -> None:
            self._post(c.Searching(reply))

        try:
            result = self._parts.mind.answer(self.chat_id, said, on_text, on_search, cancel)
        except Exception as exc:  # one that was cancelled is no longer the current reply
            return c.ReplyFailed(reply, failure_reason(exc))
        return c.ReplyDone(reply, result)

    def _help(self, call: c.Background, cancel: Cancel) -> c.Event:
        named = not cancel.is_set() and self._parts.mind.help(self.chat_id, call, cancel)
        return c.BackgroundDone(call.number, named)

    def _begin(self, reply: int) -> c.Event:
        self._voicing = reply
        self._voice.begin(self._parts.voice_id, held=True)
        return c.Began(reply)

    def _speak(self, pieces: tuple[Piece, ...], last: bool) -> None:
        """What comes of it is told by the speaking queue, unless it can't take the pieces."""
        try:
            for piece in pieces:
                self._voice.add(piece)
            if last:
                self._voice.finish()
        except Exception:
            self._post(VoiceFailed(self._voicing, "error"))
            self._voice.cut()
            raise

    def _cut(self, reply: int) -> c.Event:
        self._voice.cut()
        return c.Quiet(reply)

    def _warm_voice(self) -> None:
        """Load the voice, if it isn't. One that can't be loaded fails each reply's sound, and
        the replies are shown."""

        def warm() -> None:
            try:
                self._parts.warm_voice()
            except Exception as exc:
                log.warning("talk_voice_not_loaded", error=type(exc).__name__)

        threading.Thread(target=warm, name="talk-voice-warmup", daemon=True).start()

    def _go_quiet(self) -> None:
        """Close the microphone and the voice, for good, neither waiting for the other. A load of
        the AI model stops too: a recording may want the PC."""
        self._load_cancel.set("talk")
        with self._gate:
            self._ending = True

        def close_mic() -> None:
            try:
                closed = self._mic.stop()
                if not self._opening.is_set():  # it may have begun just after that
                    closed = self._opening.wait(OPENING_S) and self._mic.stop()
                self._mic_closed = closed
            finally:
                self._mic_told.set()
                self._post(c.MicClosed())

        def close_voice() -> None:
            try:
                self._voice_quiet = self._voice.shutdown()
            finally:
                self._voice_told.set()

        threading.Thread(target=close_mic, name="talk-close", daemon=True).start()
        self._mouth.do(close_voice)

    # --- what the window hears -----------------------------------------------------------------

    def _tell(self, state: c.State, problem: c.Problem, searching: bool = False) -> None:
        payload = self._payload(state, "", problem, searching)
        self._pen.do(lambda: self._parts.emit("talk.state", payload))

    def _payload(
        self, state: c.State, ended: str, problem: c.Problem, searching: bool = False
    ) -> dict[str, Any]:
        self._state = {
            "state": state,
            "chat_id": self.chat_id,
            "mic": self._mic_name,
            "ended": ended,
            "problem": problem,
            "searching": searching and self._looks_in,
            "mode": self._parts.mode(),
            "seconds": self._seconds(),
        }
        return self._state

    def _seconds(self) -> int:
        return max(0, int(self._clock() - self._began))

    def _over(self) -> None:  # the pen's thread
        if self._is_over:
            return
        self._is_over = True
        payload = self._payload("ended", self._rules.ended or "closing", self._rules.problem)
        self._parts.emit("talk.state", payload)  # before the next talk can begin, and tell its own
        self._on_over()
        self._parts.emit("chats.changed", {})
