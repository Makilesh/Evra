"""Says a reply piece by piece while it is still being written, and stops at once.

One thread makes the pieces' sound and one plays it, since both block. The voice can't leave a
piece half made, so a cut doesn't wait for it: its sound is dropped when it comes, and the next
reply's first piece is made after it.

A cut reply is let go of at once, its sound and its pieces too, but for the piece being made.

Every event is told from the playing thread, one at a time and with no lock held, only while its
reply is the current one. `cut` first makes it not current, then waits for an event that is being
told, so none of that reply comes after `cut` has returned. An event may itself call the queue;
that `cut` waits for nothing, as the event is already told.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Final, Literal

import structlog

from evra.speech.player import NoSpeaker, Player
from evra.speech.pocket import Speech
from evra.speech.sound_turns import SoundTurns
from evra.talk.pieces import Piece
from evra.workers.tts import Synthesizer

log = structlog.get_logger(__name__)

AHEAD: Final = 2  # pieces made and waiting while one plays
PIECE_S: Final = 10.0  # a voice that takes longer over a piece has failed: no long silence
# The longest `cut` waits. A sound that takes longer was told to stop and is silent: its speaker
# is still being opened or closed
CUT_S: Final = 1.0


@dataclass(frozen=True)
class PieceStarted:
    """The piece's sound starts now. One with nothing to say is told in its place, or with the
    first sound when it comes before that."""

    reply: int  # counts the `begin`s, from 1
    piece: Piece


@dataclass(frozen=True)
class Spoken:
    """The reply was heard to its end, or had nothing to say."""

    reply: int


@dataclass(frozen=True)
class VoiceFailed:
    """The reply ends here, after the pieces before the one that failed."""

    reply: int
    reason: Literal["no_speaker", "error"]


SpeechEvent = PieceStarted | Spoken | VoiceFailed


@dataclass(eq=False)
class _Reply:
    number: int
    voice_id: str
    held: bool
    pieces: deque[Piece] = field(default_factory=deque)  # still to be made
    made: deque[tuple[Piece, Speech | None]] = field(default_factory=deque)  # None: it failed
    silent: list[Piece] = field(default_factory=list)  # nothing to say, before the first sound
    making: bool = False
    failed: bool = False
    finished: bool = False
    started: bool = False  # too late to hold

    @property
    def can_make(self) -> bool:
        return bool(self.pieces) and not self.failed and len(self.made) < AHEAD

    @property
    def can_go_on(self) -> bool:
        ended = self.finished and not self.pieces and not self.making
        return not self.held and (bool(self.made) or ended)


class SpeakingQueue:
    """`on_event` must only put the event in a queue: the sound waits for it, and so does a `cut`
    or a `begin`. So it takes no lock that a caller of those may hold.

    `player` is this queue's own: another's sound on it would end a piece and count as heard."""

    def __init__(
        self, synthesizer: Synthesizer, player: Player, on_event: Callable[[SpeechEvent], None]
    ) -> None:
        self._synthesizer = synthesizer
        self._player = player
        self._on_event = on_event
        self._lock = threading.Condition()  # guards all below; never held while calling out
        self._count = 0
        self._reply: _Reply | None = None  # the current one, until its last event or a cut
        self._telling: tuple[int, threading.Thread] | None = None  # whose event, and from where
        self._closing = False
        self._sounds = SoundTurns(self._lock)
        for run, name in ((self._make, "talk-voice"), (self._play, "talk-player")):
            threading.Thread(target=run, name=name, daemon=True).start()

    def begin(self, voice_id: str, *, held: bool = False) -> int:
        """A new reply, ending the one before: its number, or 0 after `shutdown`, when nothing
        begins. A held one makes no sound until `release`."""
        with self._lock:
            if self._closing:
                return 0
            self._drop()
            self._count += 1
            number = self._count
            self._reply = _Reply(number, voice_id, held)
        self._quiet_before(number)
        return number

    def add(self, piece: Piece) -> None:
        """The reply's next piece; dropped when the reply was cut or has failed."""
        with self._lock:
            if self._reply is not None:
                self._reply.pieces.append(piece)
                self._lock.notify_all()

    def finish(self) -> None:
        """The reply has no more pieces."""
        with self._lock:
            if self._reply is not None:
                self._reply.finished = True
                self._lock.notify_all()

    def hold(self) -> bool:
        """Keep the reply from starting until `release`, while its pieces are made. False when
        it is too late, or there is no reply."""
        with self._lock:
            if self._reply is None or self._reply.started:
                return False
            self._reply.held = True
            return True

    def release(self) -> None:
        with self._lock:
            if self._reply is not None:
                self._reply.held = False
                self._lock.notify_all()

    def cut(self) -> bool:
        """End the reply. True once nothing sounds and none of its events will come. False when
        it gave up after 1 s: the sound was told to stop, but its speaker may still be open, so
        the devices must not be listed again until a later `cut` says True."""
        with self._lock:
            self._drop()
            after = self._count + 1
        return self._quiet_before(after)

    def shutdown(self) -> bool:
        """For good, and what `cut` says. A piece being made is left to its daemon thread."""
        with self._lock:
            self._closing = True
            self._lock.notify_all()
        return self.cut()

    def _drop(self) -> None:  # the caller holds the lock
        reply, self._reply = self._reply, None
        if reply is not None:  # the voice may be busy with it for seconds yet
            reply.pieces.clear()
            reply.made.clear()
            self._lock.notify_all()  # so that a waiting thread lets go of it

    def _quiet_before(self, number: int) -> bool:
        """Wait until no reply before `number`, none of them current now, sounds or is told of."""
        until = time.monotonic() + CUT_S
        silent = self._sounds.end_before(self._player, number, CUT_S)
        with self._lock:
            told = self._lock.wait_for(
                lambda: not self._told_elsewhere(number), max(0.0, until - time.monotonic())
            )
        if not (silent and told):
            log.warning("talk_not_quiet", seconds=CUT_S, silent=silent, told=told)
        return silent and told

    def _told_elsewhere(self, number: int) -> bool:
        if self._telling is None:
            return False
        reply, thread = self._telling
        return reply < number and thread is not threading.current_thread()

    # --- the thread that makes the sound -------------------------------------------------

    def _make(self) -> None:
        while self._make_next():
            pass

    def _make_next(self) -> bool:
        work = self._next_to_make()
        if work is None:
            return False
        reply, piece = work
        speech = None
        try:
            speech = self._synthesizer.say(piece.text, reply.voice_id, timeout_s=PIECE_S)
        except Exception as exc:
            log.warning("piece_not_made", error=type(exc).__name__)
        with self._lock:
            reply.making = False
            reply.failed = speech is None
            reply.made.append((piece, speech))
            self._lock.notify_all()
        return True

    def _next_to_make(self) -> tuple[_Reply, Piece] | None:
        with self._lock:
            while not self._closing:
                reply = self._reply
                if reply is not None and reply.can_make:
                    reply.making = True
                    return reply, reply.pieces.popleft()
                self._lock.wait()
        return None

    # --- the thread that plays it, and tells of it ---------------------------------------

    def _play(self) -> None:
        while self._play_next():
            pass

    def _play_next(self) -> bool:
        work = self._next_to_play()
        if work is None:
            return False
        self._go_on(*work)
        return True

    def _next_to_play(self) -> tuple[_Reply, tuple[Piece, Speech | None] | None] | None:
        """The current reply's next piece with its sound, or no piece when it has ended."""
        with self._lock:
            while not self._closing:
                reply = self._reply
                if reply is None or not reply.can_go_on:
                    self._lock.wait()
                    continue
                piece = reply.made.popleft() if reply.made else None
                self._lock.notify_all()  # there is room to make another
                if piece and _is_silent(piece[1]) and not reply.started:
                    reply.silent.append(piece[0])
                    continue
                reply.started = True
                return reply, piece
        return None

    def _go_on(self, reply: _Reply, made: tuple[Piece, Speech | None] | None) -> None:
        number = reply.number
        if made is None:
            self._tell(reply, Spoken(number), last=True)
            return
        piece, speech = made
        if speech is None:
            self._tell(reply, VoiceFailed(number, "error"), last=True)
            return
        for started in (*reply.silent, piece):
            self._tell(reply, PieceStarted(number, started))
        reply.silent.clear()
        if _is_silent(speech):
            return
        try:
            self._sounds.play(self._player, speech, number, lambda: self._reply is reply)
        except NoSpeaker:
            self._tell(reply, VoiceFailed(number, "no_speaker"), last=True)
        except Exception as exc:
            log.warning("piece_not_played", error=type(exc).__name__)
            self._tell(reply, VoiceFailed(number, "error"), last=True)

    def _tell(self, reply: _Reply, event: SpeechEvent, *, last: bool = False) -> None:
        with self._lock:
            if self._reply is not reply:
                return
            if last:
                self._reply = None
            self._telling = (reply.number, threading.current_thread())
        try:
            self._on_event(event)
        except Exception as exc:  # it must not end the thread
            log.warning("talk_event_not_taken", error=type(exc).__name__)
        finally:
            with self._lock:
                self._telling = None
                self._lock.notify_all()


def _is_silent(speech: Speech | None) -> bool:
    return speech is not None and not len(speech.samples)
