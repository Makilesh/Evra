"""Can Evra hear you? The welcome window's microphone check (BUILD.md §8.4, onboarding: "device
test with meters"). It opens the chosen microphone, measures how loud it is a few times a second
and hands on only that number, on the recording meters' scale. Nothing is recorded or kept.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Protocol

import numpy as np

from evra.audio.frames import Float32Array
from evra.audio.level import meter_level
from evra.audio.ringbuffer import ChunkRing
from evra.capture.devices import resolve_mic
from evra.capture.mic import MicSource

LevelListener = Callable[[float], None]


class Source(Protocol):
    ring: ChunkRing

    def start(self) -> None: ...

    def stop(self) -> None: ...


def chunk_level(data: Float32Array) -> float:
    """One block of the microphone (float samples, full scale 1.0) on the meter's 0..1."""
    if data.size == 0:
        return 0.0
    return meter_level(float(np.sqrt(np.mean(np.square(data)))))


class MicCheck:
    """One microphone at a time, measured until `stop`. `start` and `stop` may come from any
    thread; each waits for the other, so a check is never left open behind a stop."""

    def __init__(
        self,
        *,
        on_level: LevelListener,
        interval_s: float = 1 / 15,
        source_for: Callable[[int | None], Source] = MicSource,
        resolver: Callable[[str], int | None] = resolve_mic,
    ) -> None:
        self._on_level = on_level
        self._interval = interval_s
        self._source_for = source_for
        self._resolve = resolver
        self._busy = threading.RLock()
        self._source: Source | None = None
        self._halt = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._source is not None

    def start(self, mic_name: str) -> None:
        """Open `mic_name` ("" is Windows' default) and start measuring, ending any check first.
        A CaptureError, with its hint, when the microphone can't be found or opened."""
        with self._busy:
            self.stop()
            source = self._source_for(self._resolve(mic_name))
            source.start()
            halt = threading.Event()
            thread = threading.Thread(
                target=self._measure, args=(source, halt), name="mic-check", daemon=True
            )
            self._source, self._halt, self._thread = source, halt, thread
            thread.start()

    def stop(self) -> None:
        with self._busy:
            source, thread = self._source, self._thread
            self._source = self._thread = None
            if source is None:
                return
            self._halt.set()
            if thread is not None:
                thread.join(timeout=1)
            source.stop()

    def _measure(self, source: Source, halt: threading.Event) -> None:
        """The loudest block since the last look, so a short word still moves the meter."""
        while not halt.wait(self._interval):
            chunks = source.ring.drain()
            self._on_level(max((chunk_level(chunk.data) for chunk in chunks), default=0.0))
