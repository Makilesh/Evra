"""Plays speech on Windows' default speaker, one sound at a time, and stops it at once.

Opening and closing a stream hold SOUND_DEVICES, but waiting for the sound can't. Ending a stream
while `write()` waits inside it (as `refresh_devices` does to every open stream) would free memory
that call still uses. So the stream asks for its sound from a thread of its own, which PortAudio
always ends first, and `play` only waits.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any, Final

from evra.audio.devices_lock import SOUND_DEVICES
from evra.speech.pocket import Speech

BLOCK_MS: Final = 20
STALL_SECONDS = 3.0  # a speaker that asks for nothing this long is gone
MARGIN_SECONDS: Final = 0.1  # after the end, for what Windows or Bluetooth adds to the latency
CLOCK_SECONDS: Final = 1.0  # past the latency, a clock that still says "not heard" is wrong


class NoSpeaker(RuntimeError):
    """The sound could not be played to its end: no speaker, or it went away."""


def _output_stream(**kwargs: Any) -> Any:
    import sounddevice

    return sounddevice.OutputStream(**kwargs)


class _Sound:
    """One speech on its way out. PortAudio's thread calls `fill` and `ended`."""

    def __init__(self, speech: Speech) -> None:
        self._samples = speech.samples
        self._next = 0
        self._heard_at = 0.0  # on the stream's clock, once the last sample is written
        self._silent = 0  # blocks asked for since then
        self.latency = 0.0  # seconds, the stream's own
        self.blocks = 0
        self.wake = threading.Event()  # one of the three below is set
        self.heard = False
        self.stopped = False
        self.lost = False

    def fill(self, out: Any, frames: int, times: Any, _status: Any) -> None:
        self.blocks += 1
        out.fill(0)
        if self.stopped:
            return
        block = self._samples[self._next : self._next + frames]
        if len(block):
            out[: len(block), 0] = block
            self._next += len(block)
            # some drivers tell no DAC time, so the end is never put before the stream's latency
            starts = max(times.outputBufferDacTime, times.currentTime + self.latency)
            self._heard_at = starts + BLOCK_MS / 1000 + MARGIN_SECONDS
            return
        self._silent += 1
        waited = self._silent * BLOCK_MS / 1000
        if times.currentTime >= self._heard_at or waited >= self.latency + CLOCK_SECONDS:
            self.heard = True
            self.wake.set()

    def ended(self) -> None:
        self.lost = True
        self.wake.set()

    def stop(self) -> None:
        self.stopped = True
        self.wake.set()

    def wait(self) -> None:
        """Until it is heard, stopped or lost, or the speaker stops asking for sound."""
        blocks = -1
        while not self.wake.wait(STALL_SECONDS) and blocks != self.blocks:
            blocks = self.blocks


class Player:
    """`open_stream` takes the arguments of `sounddevice.OutputStream`."""

    def __init__(self, open_stream: Callable[..., Any] | None = None) -> None:
        self._open_stream = open_stream or _output_stream
        self._lock = threading.Lock()  # guards _sound, and is only ever held for a moment
        self._speaker = threading.Lock()  # held while a stream is open
        self._sound: _Sound | None = None
        self._lost_stream: Any = None

    @property
    def playing(self) -> bool:
        return self._sound is not None

    def play(self, speech: Speech) -> bool:
        """Blocks until the end was heard (True) or it was stopped (False), by `stop` or by a
        later `play`. Raises NoSpeaker. An empty speech is heard at once, and doesn't stop the
        sound that plays."""
        if not len(speech.samples):
            return True
        sound = _Sound(speech)
        with self._lock:
            if self._sound:
                self._sound.stop()
            self._sound = sound
        try:
            with self._speaker:
                if not sound.stopped:
                    self._run(sound, speech.sample_rate)
        except Exception as exc:
            if not sound.stopped:
                raise NoSpeaker("the speaker could not be opened") from exc
        finally:
            with self._lock:
                if self._sound is sound:
                    self._sound = None
        if not sound.heard and not sound.stopped:
            raise NoSpeaker("the speaker went away")
        return sound.heard

    def stop(self) -> None:
        with self._lock:
            if self._sound:
                self._sound.stop()

    def _run(self, sound: _Sound, sample_rate: int) -> None:
        with SOUND_DEVICES:
            stream = self._open_stream(
                samplerate=sample_rate,
                blocksize=sample_rate * BLOCK_MS // 1000,
                channels=1,
                dtype="int16",
                callback=sound.fill,
                finished_callback=sound.ended,
            )
            try:
                sound.latency = float(stream.latency)
                stream.start()
            except BaseException:
                self._close(sound, stream)
                raise
        try:
            sound.wait()
        finally:
            self._close(sound, stream)

    def _close(self, sound: _Sound, stream: Any) -> None:
        with SOUND_DEVICES:
            if sound.lost:  # asked under the lock: listing the devices again may just have done it
                # PortAudio ended it by itself and may be freeing it, so it is not touched again,
                # only kept: PortAudio's thread may still be leaving `ended`. So a stream whose
                # speaker went away stays open until the devices are next listed again
                self._lost_stream = stream
            else:
                stream.abort()  # at the natural end only silence is left to drop
                stream.close()
