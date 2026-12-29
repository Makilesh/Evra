"""PortAudio takes no lock of its own, so Evra's opening, closing and listing must never overlap
inside it. This stand-in for the sounddevice module notes every overlap."""

import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Any

import numpy as np
import pytest

from evra.capture.devices import list_mics, refresh_devices, resolve_mic
from evra.capture.mic import MicSource
from evra.speech.player import Player
from evra.speech.pocket import Speech

WAIT = 10.0  # only broken code waits this long
INSIDE = 0.03  # each call stays in PortAudio this long, unless another one comes in


class OnePortAudio:
    PortAudioError = OSError

    def __init__(self) -> None:
        self._inside = threading.Lock()
        self._overlapped = threading.Event()
        self.overlaps: list[str] = []
        self.sounding = threading.Event()

    @contextmanager
    def call(self, name: str) -> Iterator[None]:
        if not self._inside.acquire(blocking=False):
            self.overlaps.append(name)
            self._overlapped.set()
            yield
            return
        try:
            self._overlapped.wait(INSIDE)
            yield
        finally:
            self._inside.release()

    def query_devices(self, device: Any = None, kind: str | None = None) -> Any:
        with self.call("query"):
            mic = {"name": "Mic", "hostapi": 0, "max_input_channels": 1}
            mic["default_samplerate"] = 48_000.0
            return mic if kind else [mic]

    def InputStream(self, **_: Any) -> "OneStream":
        return OneStream(self)

    def OutputStream(self, **_: Any) -> "OneStream":
        return OneStream(self)

    def _terminate(self) -> None:
        with self.call("terminate"):
            pass

    def _initialize(self) -> None:
        with self.call("initialize"):
            pass


class OneStream:
    latency = 0.01

    def __init__(self, port: OnePortAudio) -> None:
        self._port = port
        with port.call("open"):
            pass

    def start(self) -> None:
        with self._port.call("start"):
            self._port.sounding.set()

    def stop(self) -> None:
        with self._port.call("stop"):
            pass

    abort = stop

    def close(self) -> None:
        with self._port.call("close"):
            pass


SPEECH = Speech(np.ones(480, dtype=np.int16), 24_000)


def _mic(port: OnePortAudio) -> None:
    mic = MicSource(None, backend=port)
    mic.start()
    mic.stop()


def _speaker(port: OnePortAudio) -> None:
    player = Player(port.OutputStream)
    playing = threading.Thread(target=player.play, args=(SPEECH,), daemon=True)
    playing.start()
    while playing.is_alive():  # a stop that comes before play has begun is forgotten
        player.stop()
        playing.join(0.005)


def _list(port: OnePortAudio) -> None:
    list_mics(port)
    resolve_mic("Mic", port)


@pytest.mark.parametrize(
    ("one", "other"),
    [(_mic, _speaker), (_mic, refresh_devices), (_speaker, refresh_devices), (_list, _mic)],
)
def test_two_at_the_same_moment_never_overlap_inside_portaudio(
    one: Callable[[Any], None], other: Callable[[Any], None]
) -> None:
    port = OnePortAudio()
    together = threading.Barrier(2)

    def run(work: Callable[[Any], None]) -> None:
        together.wait(WAIT)
        work(port)

    threads = [threading.Thread(target=run, args=(w,), daemon=True) for w in (one, other)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(WAIT)
        assert not thread.is_alive(), "locked up"
    assert port.overlaps == []


def test_a_microphone_opens_and_closes_while_a_voice_sounds() -> None:
    """The lock is held to open and to close, never while waiting for the sound to end."""
    port = OnePortAudio()
    player = Player(port.OutputStream)
    playing = threading.Thread(target=player.play, args=(SPEECH,), daemon=True)
    playing.start()
    assert port.sounding.wait(WAIT)
    opened = threading.Thread(target=_mic, args=(port,), daemon=True)
    opened.start()
    opened.join(WAIT)
    assert not opened.is_alive()
    assert playing.is_alive()
    player.stop()
    playing.join(WAIT)
    assert not playing.is_alive()
