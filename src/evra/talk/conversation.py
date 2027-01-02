"""The rules of a hands-free conversation (Talk design §5), with no thread and no clock.

`Conversation.handle(event, now)` takes one event and returns what is to be done about it, in
order. The session (`evra.talk.session`) does those things elsewhere, and what comes of them comes
back as events. Stretches of speech, turns, replies and background calls are numbered from 1, and
every event about one carries its number, so one about something dropped meanwhile is told apart.

A turn is one question and its answer in the chat. A reply is one try at the answer: when the
owner goes on speaking before its first sound it is dropped, and the next reply is for the same
turn with the longer text. Replies are counted as the speaking queue counts its `begin`s, one
each. A reply that is cut is `_leaving` until the queue says it is quiet, since a piece may start
until then, and nothing new begins before that.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Final, Literal

from evra.audio.frames import SAMPLE_RATE
from evra.audio.vad import MAX_SPEECH_S, SpeechSegment
from evra.store.chats import MessageState
from evra.talk.listen import Level, MicLost, SpeechEnded, SpeechStarted
from evra.talk.messages import (
    Action,
    Background,
    BackgroundDone,
    Began,
    BeginVoice,
    CloseMic,
    Cut,
    Done,
    EarsReady,
    End,
    EndReason,
    Event,
    Finish,
    Grow,
    Heard,
    Hold,
    MicClosed,
    ModelLoaded,
    Mute,
    Opened,
    Over,
    Problem,
    Quiet,
    Release,
    ReplyDone,
    ReplyFailed,
    ReplyText,
    Say,
    Searching,
    Show,
    Skip,
    Speak,
    State,
    StopBackground,
    StopThinking,
    Store,
    Stored,
    StoreResult,
    Switched,
    Tell,
    TellLevel,
    Think,
    Tick,
    Transcribe,
    WarmVoice,
)
from evra.talk.partner import PartnerResult
from evra.talk.pieces import Piece, Pieces
from evra.talk.speak import PieceStarted, Spoken, VoiceFailed
from evra.talk.turns import TurnTaker

LIMIT: Final = 8000  # characters in one turn
SETTLE_S: Final = 0.3  # after Evra's last sound, before the microphone counts again
SILENCE_S: Final = 120.0
NOISE_S: Final = 30.0  # past SILENCE_S, for speech that still runs: a noise never keeps a talk on
SHOW_EVERY_S: Final = 0.1
# Measured with Silero: speech cut for running too long starts again 0.04 s later, and after a
# pause 0.7 s later at the soonest
CARRIES_ON_S: Final = 0.5
BURSTS_S: Final = 20.0  # of stretches without words, one after another, hold a reply no longer
OVER_S: Final = 1.5  # an ended talk is over by then, though words may still be stored after it
FAILURES: Final = 2  # replies in a row

Outcome = Literal["grown", "skipped", "failed", "unstored"]


@dataclass(eq=False)
class _Turn:
    number: int
    text: str
    spoken_ms: int | None
    stored: bool = False


@dataclass(eq=False)
class _Reply:
    number: int
    turn: _Turn
    held: bool
    begun: bool = False
    noise_ms: int = 0  # of the stretches without words since the last quiet moment
    bursts: int = 0  # how many
    asked: bool = False
    searching: bool = False
    text: str = ""
    pieces: Pieces = field(default_factory=Pieces)
    said: int = 0  # characters begun to sound
    sounded_at: float | None = None  # its first sound
    voice_over: bool = False  # the voice failed: the rest is only shown
    done: PartnerResult | None = None
    helped: bool = False  # its background call was started
    outcome: Outcome = "skipped"  # once it is leaving
    reason: str = ""

    @property
    def noisy(self) -> bool:
        """Only a noise goes on like this. One long stretch may still have the owner after it."""
        return self.bursts > 1 and self.noise_ms >= BURSTS_S * 1000

    def spoken_ms(self, now: float) -> int:
        return 0 if self.sounded_at is None else round((now - self.sounded_at) * 1000)


class Conversation:
    def __init__(self, limit: int = LIMIT) -> None:
        self.state: State = "opening"
        self.ended: EndReason | Literal[""] = ""
        self.problem: Problem = ""
        self.turns = self.replies = 0  # begun, for numbers and the log
        self._limit = limit
        self._out: list[Action] = []
        self._now = 0.0

        self._taker = TurnTaker(limit)
        self._spoken_ms = 0  # of the words in _taker
        self._hearing = False
        self._stretches = self._backgrounds = 0
        self._due: deque[tuple[int, int]] = deque()  # stretches without words yet, and their ms
        self._words: dict[int, str] = {}  # those that came before an earlier one's
        self._cut_at: float | None = None  # when the latest stretch was cut for its length
        self._carries_on = False  # what is heard now goes straight on from it
        self._typed: deque[tuple[str, int]] = deque()  # and the stretches before each

        self._turn: _Turn | None = None  # stored, and not answered yet
        self._reply: _Reply | None = None
        self._leaving: _Reply | None = None
        self._failures = 0
        self._unnamed = False
        self._background: int | None = None
        self._loaded = self._can_hear = False  # the AI model is in memory; the recogniser is

        self._muted = False
        self._unmute_at: float | None = None
        self._shown_at = 0.0
        self._show_due = False
        self._quiet_since = 0.0
        self._mic_closed = False
        self._over_by = 0.0
        self._is_over = self._is_done = False

    def handle(self, event: Event, now: float) -> list[Action]:
        self._now, self._out = now, []
        self._take(event)
        self._go_on()
        return self._out

    def next_at(self) -> float | None:
        """When to come back with a Tick if nothing else happens."""
        times: list[float | None] = [self._unmute_at]
        if self.state == "ended":
            times.append(None if self._is_over else self._over_by)
        elif self.state != "opening":
            if self._show_due:
                times.append(self._shown_at + SHOW_EVERY_S)
            if self._leaving is None and not self._typed and self.state == "listening":
                times += [self._taker.ready_at(), self._silent_at()]
        return min((at for at in times if at is not None), default=None)

    # --- events ------------------------------------------------------------------------------

    def _take(self, event: Event) -> None:
        match event:
            case SpeechStarted(at):
                self._speech_started(at)
            case SpeechEnded(at, segment):
                self._speech_ended(at, segment)
            case Heard(stretch, text):
                self._heard(stretch, text)
            case Level(level):
                if self.state == "listening" and not self._muted:
                    self._do(TellLevel(level))
            case MicLost():
                self._end("mic")
            case PieceStarted(number, piece):
                self._piece_started(number, piece)
            case Spoken(number):
                if (reply := self._current(number)) and reply.done:
                    self._answered(reply)
            case VoiceFailed(number, why):
                self._voice_failed(number, why)
            case Quiet(number):
                if self._leaving is not None and self._leaving.number == number:
                    self._left(self._leaving)
            case Began(number):
                if reply := self._current(number):
                    reply.begun = True
                    if not reply.held:
                        self._do(Release())
            case ReplyText(number, text):
                if reply := self._current(number):
                    reply.text += text
                    if reply.searching:
                        reply.searching = False
                        self._tell()
                    self._speak(reply, reply.pieces.feed(text))
                    self._show_due = True
            case Searching(number):
                if reply := self._current(number):
                    reply.searching = True
                    self._speak(reply, reply.pieces.flush())
                    self._tell()
            case ReplyDone(number, result):
                self._reply_done(number, result)
            case ReplyFailed(number, reason):
                if reply := self._current(number):
                    self._reply_failed(reply, reason)
            case Stored(turn, result):
                self._stored(turn, result)
            case BackgroundDone(number, named):
                self._unnamed = self._unnamed and not named
                if self._background == number:
                    self._background = None
            case Opened(unnamed):
                if self.state == "opening":
                    self._unnamed = unnamed
                    self._listen()
                    self._read_ahead()
            case ModelLoaded():
                self._loaded = True
                self._read_ahead()
            case EarsReady(ok):
                self._can_hear, self._quiet_since = ok, self._now
                if not ok:
                    self._end("recogniser")
            case MicClosed():
                self._mic_closed = True
            case Say(text):
                self._typed.append((text, self._stretches))
                self._skip()
            case Skip():
                self._skip()
            case Switched():
                if self.state != "ended":
                    self._tell()
            case End(why):
                self._end(why)
            case Tick():
                pass

    def _current(self, number: int) -> _Reply | None:
        reply = self._reply
        return reply if reply is not None and reply.number == number else None

    def _speech_started(self, at: float) -> None:
        if self._muted or self.state == "ended":  # told as it was muted: no end will come
            return
        self._hearing = True
        self._carries_on = self._cut_at is not None and at - self._cut_at < CARRIES_ON_S
        self._taker.speech_started(at)
        reply = self._reply
        if reply is not None and self._may_grow(reply) and not reply.noisy:
            reply.held = True
            if reply.begun:  # it may be too late: then its PieceStarted is on the way
                self._do(Hold())

    def _speech_ended(self, at: float, segment: SpeechSegment) -> None:
        """Told, so it was said before any mute, even when it is read after it."""
        self._hearing = False
        self._stretches += 1
        self._cut_at = at if len(segment.pcm) >= MAX_SPEECH_S * SAMPLE_RATE else None
        self._due.append((self._stretches, len(segment.pcm) * 1000 // SAMPLE_RATE))
        self._taker.speech_ended(at)
        self._do(Transcribe(self._stretches, segment))

    def _cut_speech(self) -> None:
        """Speech that a mute or the end cut off: the listener tells no end of it."""
        if self._hearing:
            self._hearing = False
            self._stretches += 1
            self._due.append((self._stretches, 0))
            self._taker.speech_ended(self._now)
            self._heard(self._stretches, "")

    def _heard(self, stretch: int, text: str | None) -> None:
        if text is None and self.state != "ended":
            self.problem = "not_caught"
            self._quiet_since = self._now
            self._tell()
        self._words[stretch] = text or ""
        any_words, reply = False, self._reply
        while self._due and self._due[0][0] in self._words:  # the oldest first
            number, spoken_ms = self._due.popleft()
            words = self._words.pop(number).strip()
            self._taker.words(words)
            if words:
                any_words = True
                self._spoken_ms += spoken_ms
            elif reply is not None and text is not None:
                reply.noise_ms += spoken_ms
                reply.bursts += 1
        if not any_words:
            # a noise that runs on and on, or comes in bursts, must not hold the reply for good
            noise = text == "" and not self._due and self._hearing
            if noise and reply is not None and (self._carries_on or reply.noisy):
                self._let_speak(reply)
            return
        self._quiet_since = self._now
        if reply is not None:
            reply.noise_ms = reply.bursts = 0
            if self._may_grow(reply):
                self._leave("grown")
        elif self._leaving is None and self._turn is not None:
            self._grow(self._turn)

    def _may_grow(self, reply: _Reply) -> bool:
        """Whether what is said now belongs to the turn being answered: before the first sound,
        and only while there is room, or a full turn would be answered again and again."""
        return reply.sounded_at is None and len(reply.turn.text) < self._limit

    def _piece_started(self, number: int, piece: Piece) -> None:
        reply = self._current(number)
        leaving = self._leaving
        if reply is None and leaving is not None and leaving.number == number:
            reply = leaving
        if reply is None:
            return
        reply.said = piece.end
        self._unmute_at = None
        if reply.sounded_at is None:
            reply.sounded_at = self._now
            if not self._muted:
                self._muted = True
                self._do(Mute(True))
                self._cut_speech()
        if reply is self._reply:
            if self.state != "speaking":
                self.state = "speaking"
                self._tell()
            self._show(reply)
            self._help_while(reply)

    def _voice_failed(self, number: int, why: Literal["no_speaker", "error"]) -> None:
        reply = self._current(number)
        if reply is None:
            return
        reply.voice_over = True
        self.problem = "no_speaker" if why == "no_speaker" else "voice"
        if why == "error":  # a piece that took too long ended the voice's worker
            self._do(WarmVoice())
        if self._muted:
            self._unmute_at = self._now + SETTLE_S
        self._help_while(reply)
        if reply.done:
            self._answered(reply)
            return
        self.state = "thinking"
        self._tell()
        self._show(reply)

    def _reply_done(self, number: int, result: PartnerResult) -> None:
        reply = self._current(number)
        if reply is None:
            return
        if not reply.text.strip():
            self._reply_failed(reply, "llm_error")
            return
        self._failures = 0
        reply.done = result
        self._speak(reply, reply.pieces.end(), last=True)
        self._show(reply)
        self._help_while(reply)
        if reply.voice_over:
            self._answered(reply)

    def _reply_failed(self, reply: _Reply, reason: str) -> None:
        self._failures += 1
        reply.reason = reason
        self._leave("failed")
        self._too_many_failures()

    def _too_many_failures(self) -> None:
        if self._failures >= FAILURES:
            self._end("model")

    def _stored(self, number: int, result: StoreResult) -> None:
        turn = self._turn
        if turn is None or turn.number != number:
            return
        if result == "gone":
            self._end("owner")
            return
        if result == "ok":
            turn.stored = True
            self._think()
            return
        self._failures += 1  # its words lead the next turn, which is stored anew
        if self._reply is not None:
            self._leave("unstored")
        elif self._leaving is not None:
            if self._leaving.outcome == "grown":  # skipped, it stays so, and is stored as that
                self._leaving.outcome = "unstored"
        else:
            self._turn = None  # they are back in _taker already
        self._too_many_failures()

    # --- a reply -------------------------------------------------------------------------------

    def _begin(self, turn: _Turn) -> None:
        self.replies += 1
        full = len(turn.text) >= self._limit
        waits = (self._hearing or bool(self._due)) and not full
        self._reply = _Reply(self.replies, turn, held=waits)
        self.state, self.problem = "thinking", ""
        self._tell()
        if self._background is not None:
            self._background = None
            self._do(StopBackground())
        self._do(BeginVoice(self.replies))
        self._think()

    def _think(self) -> None:
        reply = self._reply
        if reply is not None and reply.turn.stored and not reply.asked:
            reply.asked = True
            self._do(Think(reply.number, reply.turn.text))

    def _speak(self, reply: _Reply, pieces: list[Piece], *, last: bool = False) -> None:
        if (pieces or last) and not reply.voice_over:
            self._do(Speak(tuple(pieces), last))

    def _let_speak(self, reply: _Reply) -> None:
        if reply.held:
            reply.held = False
            if reply.begun:
                self._do(Release())

    def _show(self, reply: _Reply) -> None:
        self._show_due, self._shown_at = False, self._now
        said = None if reply.voice_over else reply.said
        self._do(Show(reply.turn.number, reply.text, said))

    def _answered(self, reply: _Reply) -> None:
        """Heard to its end, or shown whole."""
        turn, spoken_ms = reply.turn.number, reply.spoken_ms(self._now)
        reason = "cut_off" if reply.done and reply.done.cut else None  # the page says so
        self._do(Finish(turn, "answered", reply.text, spoken_ms, reason, reply.done))
        self._turn = self._reply = None
        self._show_due = False
        self._listen()

    def _leave(self, outcome: Outcome) -> None:
        """Drop the reply. What becomes of its answer is settled once the voice is quiet."""
        reply = self._reply
        assert reply is not None
        self._reply, self._leaving, reply.outcome = None, reply, outcome
        self._show_due = False
        if reply.asked and reply.done is None and outcome != "failed":
            self._do(StopThinking())
        self._do(Cut(reply.number))
        self._listen()

    def _left(self, reply: _Reply) -> None:
        turn = reply.turn
        heard = reply.text if reply.voice_over else reply.text[: reply.said]  # or read
        self._leaving = None
        if self._muted and self.state != "ended":
            self._unmute_at = self._now + SETTLE_S
        if reply.outcome == "unstored" or (reply.outcome == "grown" and not heard):
            self._taker.put_back(turn.text)
            self._spoken_ms += turn.spoken_ms or 0
            if reply.outcome == "grown":
                self._grow(turn)
            else:
                self._turn = None
            return
        self._turn = None
        spoken_ms = reply.spoken_ms(self._now)
        if reply.outcome == "failed":  # what was heard stays, as when the owner cuts Evra off
            state: MessageState = "cut" if heard else "failed"
            self._do(Finish(turn.number, state, heard, spoken_ms, reply.reason))
        elif heard:
            self._do(Finish(turn.number, "cut", heard, spoken_ms, result=reply.done))
        else:
            self._do(Finish(turn.number, "skipped"))

    def _grow(self, turn: _Turn) -> None:
        """The turn's question has all the words said so far."""
        turn.text, turn.spoken_ms = self._taker.text, self._spoken_ms or None
        self._do(Grow(turn.number, turn.text, turn.spoken_ms))

    def _skip(self) -> None:
        if self._reply is not None:
            self._leave("skipped")

    # --- turns ---------------------------------------------------------------------------------

    def _new_turn(self, text: str, spoken_ms: int | None) -> _Turn:
        self.turns += 1
        self._do(Store(self.turns, text, spoken_ms))
        return _Turn(self.turns, text, spoken_ms)

    def _answer_words(self) -> None:
        """The owner has finished: answer what was said."""
        text, spoken_ms, self._spoken_ms = self._taker.take(), self._spoken_ms, 0
        if self._turn is None:
            self._turn = self._new_turn(text, spoken_ms or None)
        self._begin(self._turn)

    def _set_aside(self) -> None:
        """What was said and not answered stays in the chat, as a question nobody answered."""
        text, spoken_ms, self._spoken_ms = self._taker.take(), self._spoken_ms, 0
        turn, self._turn = self._turn, None
        if turn is None:
            if not text:
                return
            turn = self._new_turn(text, spoken_ms or None)
        elif text != turn.text:
            self._do(Grow(turn.number, text, spoken_ms or None))
        self._do(Finish(turn.number, "skipped"))

    def _typed_can_go(self) -> bool:
        """What was said before the latest typed words is known, so that it can go before them."""
        return not self._due or self._due[0][0] > self._typed[-1][1]

    def _skip_typed(self) -> None:
        turn = self._new_turn(self._typed.popleft()[0], None)
        self._do(Finish(turn.number, "skipped"))

    # --- what the time brings ------------------------------------------------------------------

    def _go_on(self) -> None:
        now = self._now
        if self.state == "ended":
            self._wind_up()
            return
        if self.state == "opening":
            return
        if self._unmute_at is not None and now >= self._unmute_at:
            self._unmute_at, self._muted = None, False
            self._do(Mute(False))
        reply = self._reply
        if reply is not None:
            if self._show_due and now >= self._shown_at + SHOW_EVERY_S:
                self._show(reply)
            if not self._hearing and not self._due:
                reply.noise_ms = reply.bursts = 0
                self._let_speak(reply)
            return
        if self._leaving is not None:
            return
        ready = self._taker.ready_at()
        silent = self._silent_at()
        if self._typed:
            if self._typed_can_go():
                self._set_aside()
                while len(self._typed) > 1:  # only the latest is answered
                    self._skip_typed()
                self._turn = self._new_turn(self._typed.popleft()[0], None)
                self._begin(self._turn)
        elif ready is not None and now >= ready:
            self._answer_words()
        elif silent is not None and now >= silent:
            self._end("silence")

    def _silent_at(self) -> float | None:
        """When the talk ends if no words come; a noise only puts it off for a while. Not while
        the recogniser loads: words may have been said."""
        if not self._can_hear:
            return None
        busy = self._hearing or bool(self._due)
        if self._typed or (self._taker.text and not busy):  # answered soon
            return None
        return self._quiet_since + SILENCE_S + (NOISE_S if busy else 0.0)

    def _listen(self) -> None:
        if self.state == "ended":
            return
        self.state, self._quiet_since = "listening", self._now
        if self._muted and self._leaving is None:
            self._unmute_at = self._now + SETTLE_S
        self._tell()

    # --- in the background ---------------------------------------------------------------------

    def _read_ahead(self) -> None:
        """Once the model is loaded and the chat known, unless a reply has read it already."""
        if self._loaded and self.state == "listening" and not self.replies:
            self._help(Background(0))

    def _help_while(self, reply: _Reply) -> None:
        """One call while the owner listens or reads, once the model is free: a reply's."""
        if reply.done and not reply.helped and (reply.sounded_at is not None or reply.voice_over):
            reply.helped = True
            self._help(Background(0, self._unnamed, reply.turn.text, reply.text))

    def _help(self, call: Background) -> None:
        if self._background is None:
            self._backgrounds += 1
            self._background = self._backgrounds
            self._do(Background(self._backgrounds, call.name, call.question, call.answer))

    # --- the end -------------------------------------------------------------------------------

    def _end(self, reason: EndReason) -> None:
        if self.state == "ended":
            return
        self.state, self.ended = "ended", reason
        self._over_by = self._now + OVER_S
        self._unmute_at = None
        self._do(CloseMic())
        if self._reply is not None:
            self._leave("skipped")
        if self._background is not None:
            self._background = None
            self._do(StopBackground())
        self._cut_speech()

    def _wind_up(self) -> None:
        """Store what is left once the microphone, the voice and the recogniser are through."""
        settled = self._mic_closed and self._leaving is None and not self._due
        if settled:
            self._set_aside()
            while self._typed:
                self._skip_typed()
        if not self._is_over and (settled or self._now >= self._over_by):
            self._is_over = True
            self._do(Over())
        if settled and not self._is_done:
            self._is_done = True
            self._do(Done())

    def _tell(self) -> None:
        if self.state != "ended":  # Over tells that
            searching = self._reply is not None and self._reply.searching
            self._do(Tell(self.state, self.problem, searching))

    def _do(self, action: Action) -> None:
        self._out.append(action)
