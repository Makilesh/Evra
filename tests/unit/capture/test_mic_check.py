import threading
import time

import numpy as np
import pytest

from evra.audio.ringbuffer import ChunkRing
from evra.capture.mic_check import MicCheck, chunk_level
from evra.capture.sources import MIC_PRIVACY_HINT, MicUnavailableError


class FakeMic:
    """Stands in for MicSource: the test puts blocks in its ring, as the audio callback would."""

    def __init__(self, device: int | None, *, fail: bool = False) -> None:
        self.device = device
        self.ring = ChunkRing(64)
        self.fail = fail
        self.started = self.stopped = False

    def start(self) -> None:
        if self.fail:
            raise MicUnavailableError("could not open microphone 'Headset'", MIC_PRIVACY_HINT)
        self.started = True

    def stop(self) -> None:
        self.stopped = True

    def speak(self, amplitude: float, blocks: int = 3) -> None:
        for _ in range(blocks):
            self.ring.put(np.full((441, 1), amplitude, dtype=np.float32), 0)


class Levels:
    def __init__(self) -> None:
        self.items: list[float] = []
        self._cond = threading.Condition()

    def __call__(self, level: float) -> None:
        with self._cond:
            self.items.append(level)
            self._cond.notify_all()

    def wait_for(self, check: "type[object] | object", timeout: float = 5.0) -> float:
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                for level in self.items:
                    if check(level):  # type: ignore[operator]
                        return level
                left = deadline - time.monotonic()
                assert left > 0, f"no such level; got {self.items[-5:]}"
                self._cond.wait(left)


def _check(levels: Levels, mics: list[FakeMic], *, fail: bool = False) -> MicCheck:
    def source_for(device: int | None) -> FakeMic:
        mic = FakeMic(device, fail=fail)
        mics.append(mic)
        return mic

    return MicCheck(
        on_level=levels,
        interval_s=0.01,
        source_for=source_for,
        resolver=lambda name: {"": None, "Headset": 3}[name],
    )


def test_a_block_is_measured_on_the_recording_meters_scale() -> None:
    assert chunk_level(np.zeros((441, 1), dtype=np.float32)) == 0.0
    assert chunk_level(np.ones((441, 1), dtype=np.float32)) == pytest.approx(1.0)
    assert chunk_level(np.full((441, 1), 0.1, dtype=np.float32)) == pytest.approx(40 / 60)
    assert chunk_level(np.zeros((0, 1), dtype=np.float32)) == 0.0


def test_the_chosen_mic_is_opened_and_its_loudness_sent_until_stopped() -> None:
    levels, mics = Levels(), []
    check = _check(levels, mics)
    check.start("Headset")
    [mic] = mics
    assert (mic.device, mic.started, check.running) == (3, True, True)
    mic.speak(0.1)
    assert levels.wait_for(lambda level: level > 0.6) == pytest.approx(40 / 60)
    check.stop()
    assert (mic.stopped, check.running) == (True, False)
    assert not any(t.name == "mic-check" for t in threading.enumerate())
    sent = len(levels.items)
    time.sleep(0.05)
    assert len(levels.items) == sent  # nothing after the stop


def test_quiet_sends_zero_so_the_meter_falls() -> None:
    levels, mics = Levels(), []
    check = _check(levels, mics)
    check.start("")
    assert mics[0].device is None  # Windows' default mic
    levels.wait_for(lambda level: level == 0.0)
    check.stop()


def test_the_loudest_block_since_the_last_look_is_sent() -> None:
    """A short word between two quiet blocks still moves the meter."""
    levels = Levels()
    mic = FakeMic(None)
    mic.speak(0.001, blocks=1)
    mic.speak(0.1, blocks=1)
    mic.speak(0.001, blocks=1)
    check = MicCheck(
        on_level=levels, interval_s=0.01, source_for=lambda device: mic, resolver=lambda name: None
    )
    check.start("")
    levels.wait_for(lambda level: True)
    check.stop()
    assert levels.items[0] == pytest.approx(40 / 60)


def test_starting_again_ends_the_check_before_it() -> None:
    levels, mics = Levels(), []
    check = _check(levels, mics)
    check.start("")
    check.start("Headset")
    first, second = mics
    assert (first.stopped, second.started, second.stopped) == (True, True, False)
    check.stop()


def test_a_mic_that_cannot_open_says_why_and_leaves_nothing_running() -> None:
    levels, mics = Levels(), []
    check = _check(levels, mics, fail=True)
    with pytest.raises(MicUnavailableError) as raised:
        check.start("Headset")
    assert raised.value.hint == MIC_PRIVACY_HINT
    assert check.running is False
    assert not any(t.name == "mic-check" for t in threading.enumerate())


def test_stopping_with_nothing_running_does_nothing() -> None:
    check = _check(Levels(), [])
    check.stop()
    assert check.running is False
