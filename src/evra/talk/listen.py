"""The microphone alone, as stretches of speech: what a talk hears (Talk design §5.2).

It is resampled and cut into speech as a recording's microphone is, with no second channel and no
meeting timeline. The times it tells are worked out from the sound itself: where in the sound
something happened, and when the blocks from there on arrived. A block can only come late, so the
earliest one tells the time, to within the 16 ms steps of Windows' clock (and as well as the
driver knows its own latency). Speech detection adds to that: it works in steps of 32 ms and
keeps a little of the silence, so an end comes out about 0.1 s after the last loud sound (0.07 to
0.21 s in 60 readings of one sentence by Evra's own voice).
"""

from __future__ import annotations

import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

import structlog

from evra.audio.convert import ToMono16k
from evra.audio.devices_lock import SOUND_DEVICES
from evra.audio.frames import MIC, NS, SAMPLE_RATE, Frames
from evra.audio.ringbuffer import Chunk
from evra.audio.vad import VAD_WINDOW, SpeechSegment, SpeechSegmenter, VadBackend
from evra.capture.devices import resolve_mic
from evra.capture.mic import MicSource
from evra.capture.mic_check import chunk_level
from evra.capture.sources import AudioSource, CaptureError

log = structlog.get_logger(__name__)

TICK_S: Final = 0.01
LEVEL_EVERY_S: Final = 1 / 15
LOST_AFTER_S = 2.0  # a microphone that gives no sound this long, not even silence, is gone
STEADY_S = 10.0  # this much sound after a reopen, and it may be reopened once more
STOP_S: Final = 0.8  # stop() never waits longer
BLOCKS_TIMED: Final = 200  # 2 s of them: the end of speech is known 0.4 s after it


@dataclass(frozen=True)
class SpeechStarted:
    """Silero is sure of speech; `at` is that moment. Usually 0.33 s after the first sound, but
    it wants 0.25 s without a break, so a soft or halting start can take 0.8 s."""

    at: float  # time.monotonic


@dataclass(frozen=True)
class SpeechEnded:
    """`at` is when the speech itself ended, on time.monotonic; it is known 0.4 s later. Speech
    that runs for 20 s is cut there, and another SpeechStarted follows at once."""

    at: float
    segment: SpeechSegment  # its start_index counts from when listening last began afresh


@dataclass(frozen=True)
class Level:
    level: float  # the loudest block since the last one, on the meters' 0..1


@dataclass(frozen=True)
class MicLost:
    """The last event: the microphone is closed, and the listener has ended."""


ListenEvent = SpeechStarted | SpeechEnded | Level | MicLost


@dataclass(frozen=True, eq=False)
class _Ear:
    """One stretch of not being muted. Each is its own object, so a mute followed at once by an
    unmute is still seen."""

    since_ns: int


class _Detection:
    """Speech in one unbroken stretch of one source's sound."""

    def __init__(self, vad: VadBackend, source: AudioSource) -> None:
        self._vad = vad
        self._segmenter = SpeechSegmenter(MIC, vad)
        self._to_16k = ToMono16k(source.native_rate, source.native_channels)
        self._rate = source.native_rate
        self._latency_ns = source.latency_ns
        self.heard = 0  # samples, at the source's rate
        self._made = 0  # samples, at 16 kHz
        self._blocks: deque[tuple[int, int]] = deque(maxlen=BLOCKS_TIMED)  # (end, when it sounded)
        self._speaking = False

    def began_ns(self, chunk: Chunk) -> int:
        """When the first sample of a block sounded."""
        length = len(chunk.data) * NS // self._rate
        return chunk.t_callback_ns - self._latency_ns - length

    def hear(self, chunk: Chunk) -> list[SpeechStarted | SpeechEnded]:
        self.heard += len(chunk.data)
        self._blocks.append((self.heard, chunk.t_callback_ns - self._latency_ns))
        pcm = self._to_16k.process(chunk.data)
        events: list[SpeechStarted | SpeechEnded] = []
        for first in range(0, len(pcm), VAD_WINDOW):  # so each holds one decision at most
            part = pcm[first : first + VAD_WINDOW]
            segments = self._segmenter.accept(Frames(MIC, part, 0, self._made))
            self._made += len(part)
            events += self._ended(segments)
            if self._vad.is_speech_detected() and not self._speaking:
                self._speaking = True
                events.append(SpeechStarted(self._time_of(self._made)))
        return events

    def finish(self) -> list[SpeechEnded]:
        """No more sound is coming: speech that still ran ends here."""
        return self._ended(self._segmenter.flush())

    def _ended(self, segments: list[SpeechSegment]) -> list[SpeechEnded]:
        if segments:
            self._speaking = False
        return [SpeechEnded(self._time_of(s.start_index + len(s.pcm)), s) for s in segments]

    def _time_of(self, index: int) -> float:
        """When the sample at `index` (16 kHz) sounded, on time.monotonic."""
        at = index * self._rate / SAMPLE_RATE
        since = [block for block in self._blocks if block[0] >= at] or [self._blocks[-1]]
        return min(sounded - (end - at) * NS / self._rate for end, sounded in since) / NS


class _Listening:
    """One start of the listener: its stream, and the thread that reads it."""

    def __init__(
        self,
        mic_name: str,
        vad: Callable[[], VadBackend],
        on_event: Callable[[ListenEvent], None],
        source_for: Callable[[int | None], AudioSource],
        resolver: Callable[[str], int | None],
    ) -> None:
        self._mic_name = mic_name
        self._vad = vad
        self._on_event = on_event
        self._source_for = source_for
        self._resolve = resolver
        self._halt = threading.Event()
        self._ear: _Ear | None = _Ear(0)  # None while muted
        self._stream = threading.Lock()  # held while the source is opened or closed
        self._source: AudioSource | None = None
        self._thread: threading.Thread | None = None
        self._closer: threading.Thread | None = None
        self._halting = threading.Lock()  # guards _closer, for moments

    def start(self) -> str:
        vad = self._vad()  # one that can't be made is found out before the microphone opens
        source = self._open()
        if source is None:
            raise CaptureError("stopped before the microphone opened")
        try:
            detection = _Detection(vad, source)
        except Exception:
            self._close()
            raise
        self._thread = threading.Thread(
            target=self._run, args=(source, detection), name="talk-listener", daemon=True
        )
        self._thread.start()
        return source.name

    def mute(self) -> None:
        self._ear = None

    def unmute(self) -> None:
        if self._ear is None:
            self._ear = _Ear(time.monotonic_ns())

    def halt(self) -> threading.Thread:
        """Begin to stop. The stream is closed on a thread of its own, given back: Windows may
        still be opening it, or the listener's thread be busy in `on_event`, and neither may
        hold the caller up. One thread is enough however often this is asked: once halted,
        nothing opens and stays open."""
        self._halt.set()
        with self._halting:
            if self._closer is None:
                self._closer = threading.Thread(
                    target=self._close, name="talk-mic-closer", daemon=True
                )
                self._closer.start()
            return self._closer

    def halted(self, closing: threading.Thread, until: float) -> bool:
        """Wait, `until` then at most, and say whether the stream is closed."""
        closing.join(max(0.0, until - time.monotonic()))
        if closing.is_alive():
            log.warning("talk_mic_slow_to_close")
        thread = self._thread
        if thread is not None and thread.ident and thread is not threading.current_thread():
            thread.join(max(0.0, until - time.monotonic()))
        return not closing.is_alive()

    def _open(self) -> AudioSource | None:
        """None when it was stopped meanwhile."""
        with self._stream:
            if self._halt.is_set():
                return None
            with SOUND_DEVICES:  # held throughout, or the index could go stale
                source = self._source_for(self._resolve(self._mic_name))
                source.start()
                self._source = source
                if self._halt.is_set():  # closed before anyone can list the devices again
                    self._shut()
                    return None
            return source

    def _close(self) -> None:
        with self._stream:
            self._shut()

    def _shut(self) -> None:  # the caller holds _stream
        source, self._source = self._source, None
        if source is not None:
            try:
                source.stop()
            except Exception as exc:
                log.warning("talk_mic_not_closed", error=type(exc).__name__)

    def _run(self, source: AudioSource, detection: _Detection) -> None:
        try:
            self._listen(source, detection)
        except Exception as exc:  # never leave the microphone open with nobody listening
            log.warning("talk_listening_failed", error=type(exc).__name__)
        self._close()
        if not self._halt.is_set():  # asked last: closing can take a while
            log.info("talk_mic_lost")
            self._on_event(MicLost())

    def _listen(self, source: AudioSource, detection: _Detection) -> None:
        """Until it is stopped, or the microphone is lost."""
        ear = self._ear
        loudest, level_due = 0.0, 0.0
        sound_at, reopened = time.monotonic(), False
        steady = 0.0  # seconds of sound since it was reopened
        while not self._halt.wait(TICK_S):
            chunks = source.ring.drain()
            now = time.monotonic()
            if chunks:
                sound_at = now
                steady += sum(len(chunk.data) for chunk in chunks) / source.native_rate
                reopened = reopened and steady < STEADY_S
            elif now - sound_at >= LOST_AFTER_S:
                self._tell(detection.finish(), ear)
                if reopened:
                    return
                self._close()
                again = self._open()
                if again is None:
                    return
                log.info("talk_mic_reopened")
                source, detection = again, _Detection(self._vad(), again)
                sound_at, reopened, steady = time.monotonic(), True, 0.0
                continue
            if self._ear is not ear:  # muted, or unmuted: nothing is left from before
                ear, loudest = self._ear, 0.0
                if detection.heard:
                    detection = _Detection(self._vad(), source)
            if ear is None:
                continue
            for chunk in chunks:
                if detection.began_ns(chunk) >= ear.since_ns:
                    loudest = max(loudest, chunk_level(chunk.data))
                    self._tell(detection.hear(chunk), ear)
            if now >= level_due:
                self._tell([Level(loudest)], ear)
                loudest, level_due = 0.0, now + LEVEL_EVERY_S

    def _tell(self, events: Sequence[ListenEvent], ear: _Ear | None) -> None:
        """What was heard before a mute or a stop is not told after it."""
        for event in events:
            if ear is not None and self._ear is ear and not self._halt.is_set():
                self._on_event(event)


class Listener:
    """One microphone at a time, from `start` to `stop`. Any thread may call any of these.

    `on_event` is called from the listener's own thread with no lock held. An event that is
    being handed over as `mute` or `stop` is called may still arrive just after it.

    A microphone that stops giving sound is opened once more, and lost if it stops again before
    it has given 10 s of sound.
    """

    def __init__(
        self,
        *,
        vad: Callable[[], VadBackend],
        on_event: Callable[[ListenEvent], None],
        source_for: Callable[[int | None], AudioSource] = MicSource,
        resolver: Callable[[str], int | None] = resolve_mic,
    ) -> None:
        self._vad = vad
        self._on_event = on_event
        self._source_for = source_for
        self._resolve = resolver
        self._lock = threading.Lock()  # guards the two below, for moments only
        self._listening: _Listening | None = None
        self._closing: list[_Listening] = []  # earlier ones, until their streams are closed

    def start(self, mic_name: str) -> str:
        """Open `mic_name` ("" is Windows' default), ending any listening before it, and return
        its whole name, as list_mics shows it. A CaptureError, with its hint, when it can't be
        opened, or was stopped before it had, or the one before it does not close."""
        listening = _Listening(mic_name, self._vad, self._on_event, self._source_for, self._resolve)
        with self._lock:
            if self._listening is not None:
                self._closing.append(self._listening)
            self._listening = listening
            before = list(self._closing)
        if not self._stop(before):
            with self._lock:
                if self._listening is listening:
                    self._listening = None
            raise CaptureError(
                "the microphone used before is still closing",
                "Wait a moment, or unplug or switch off a headset that isn't responding.",
            )
        return listening.start()

    def mute(self) -> None:
        """Throw away what is heard, and any speech that runs, until `unmute`. The microphone
        stays open, since opening one takes time, and one that goes away is still told."""
        with self._lock:
            if self._listening is not None:
                self._listening.mute()

    def unmute(self) -> None:
        """Hear again, from this moment on. Does nothing when not muted."""
        with self._lock:
            if self._listening is not None:
                self._listening.unmute()

    def stop(self) -> bool:
        """Close the microphone, and return within 1 s: True once every stream is closed (or
        there was none), the one a `start` is still waiting for too. False when Windows is still
        busy opening or closing one. It is then closed as soon as that ends, and until `stop`
        says True the devices must not be listed again. Speech that still runs gives no
        SpeechEnded."""
        with self._lock:
            open_ones = [*self._closing, *([self._listening] if self._listening else [])]
        return self._stop(open_ones)

    def _stop(self, listenings: list[_Listening]) -> bool:
        """All of them at once, in STOP_S together."""
        until = time.monotonic() + STOP_S
        halting = [(listening, listening.halt()) for listening in listenings]
        closed = [each for each, closing in halting if each.halted(closing, until)]
        with self._lock:
            self._closing = [each for each in self._closing if each not in closed]
        return len(closed) == len(listenings)
