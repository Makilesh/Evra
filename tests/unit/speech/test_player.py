import contextlib
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from evra.audio.frames import Int16Array
from evra.capture.devices import refresh_devices
from evra.speech import player as player_module
from evra.speech.player import NoSpeaker, Player
from evra.speech.pocket import Speech

RATE = 24_000
BLOCK = 480  # 20 ms
WAIT = 10.0  # only a broken player waits this long


class FakeStream:
    """A callback stream as sounddevice 0.5.6 and PortAudio run one: a thread of its own asks for
    blocks, `latency` seconds before each is heard. `abort` drops what is not heard yet and waits
    for that thread, which calls `finished_callback` last. After `Pa_Terminate` the stream's memory
    is freed, so any use of it is a crash. Its clock is counted in blocks, not real time."""

    def __init__(self, speaker: "FakeSpeaker", **kwargs: Any) -> None:
        self.speaker = speaker
        self.kwargs = kwargs
        self.latency = speaker.latency
        self.blocks: list[Int16Array] = []
        self.clock = 0.0
        self.dropped_at: float | None = None
        self.closed = False
        self.freed = False
        self.used_after_free = False
        self._halt = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._use()
        if self.speaker.start_error:
            raise self.speaker.start_error
        self._thread.start()

    def abort(self, ignore_errors: bool = True) -> None:
        self._use()
        self._abort()

    def close(self, ignore_errors: bool = True) -> None:
        self._use()
        self._abort()
        self.closed = True

    def terminate(self) -> None:
        if not self.closed:
            self._abort()
            self.freed = True

    def _use(self) -> None:
        self.used_after_free |= self.freed

    def _abort(self) -> None:
        if self.dropped_at is None:
            self.dropped_at = self.clock
        self._halt.set()
        if self._thread.ident is not None:
            self._thread.join(WAIT)
            assert not self._thread.is_alive()

    def _ask(self) -> None:
        frames = self.kwargs["blocksize"]
        out = np.full((frames, self.kwargs["channels"]), 77, dtype=self.kwargs["dtype"])
        now = self.clock if self.speaker.clock_runs else 0.0
        dac = now + self.latency if self.speaker.tells_dac_time else 0.0
        times = SimpleNamespace(currentTime=now, outputBufferDacTime=dac)
        self.kwargs["callback"](out, frames, times, None)
        self.blocks.append(out[:, 0].copy())
        self.clock += frames / self.kwargs["samplerate"]

    def _run(self) -> None:
        # a callback that raises ends the stream: sounddevice answers paAbort for it
        with contextlib.suppress(Exception):
            self._ask_until_halted()
        self.kwargs["finished_callback"]()

    def _ask_until_halted(self) -> None:
        while not self._halt.is_set():
            if len(self.blocks) == self.speaker.fails_at:
                break
            if len(self.blocks) == self.speaker.holds_at:
                self.speaker.held.set()
                while not (self._halt.is_set() or self.speaker.go_on.wait(0.001)):
                    pass
                if self._halt.is_set():
                    self._ask()  # a block already being asked for when the abort came
                    break
            self._ask()
            self._halt.wait(0.001)  # slow enough that ending too early cuts the sound

    def written(self) -> Int16Array:
        return np.concatenate(self.blocks) if self.blocks else np.zeros(0, dtype=np.int16)

    def heard(self) -> Int16Array:
        assert self.dropped_at is not None
        seconds = max(0.0, self.dropped_at - self.latency)
        return self.written()[: round(seconds * self.kwargs["samplerate"])]


class FakeSpeaker:
    """Opens the streams, and stands in for the sounddevice module in `refresh_devices`."""

    def __init__(self) -> None:
        self.latency = 0.18
        self.tells_dac_time = True
        self.clock_runs = True
        self.open_error: Exception | None = None
        self.start_error: Exception | None = None
        self.fails_at: int | None = None  # the stream dies when it would ask for this block
        self.holds_at: int | None = None  # the stream waits here for `go_on` or an abort
        self.held = threading.Event()
        self.go_on = threading.Event()
        self.streams: list[FakeStream] = []

    def __call__(self, **kwargs: Any) -> FakeStream:
        assert all(stream.closed or stream.freed for stream in self.streams), "two sounds at once"
        if self.open_error:
            raise self.open_error
        self.streams.append(FakeStream(self, **kwargs))
        return self.streams[-1]

    def _terminate(self) -> None:
        for stream in self.streams:
            stream.terminate()

    def _initialize(self) -> None:
        pass


class Playing:
    """One `play` on a thread of its own."""

    def __init__(
        self, player: Player, speech: Speech, before: Callable[[], Any] = lambda: None
    ) -> None:
        self._outcome: bool | Exception | None = None
        self.done = threading.Event()

        def run() -> None:
            before()
            try:
                self._outcome = player.play(speech)
            except Exception as exc:
                self._outcome = exc
            self.done.set()

        threading.Thread(target=run, daemon=True).start()

    def result(self) -> bool:
        assert self.done.wait(WAIT), "play never ended"
        if isinstance(self._outcome, Exception):
            raise self._outcome
        assert self._outcome is not None
        return self._outcome


@pytest.fixture
def speaker() -> FakeSpeaker:
    return FakeSpeaker()


@pytest.fixture
def player(speaker: FakeSpeaker) -> Player:
    return Player(speaker)


def speech(samples: int, first: int = 1, rate: int = RATE) -> Speech:
    return Speech(np.arange(first, first + samples, dtype=np.int16), rate)


def heard_whole(stream: FakeStream, said: Speech) -> bool:
    size = len(said.samples)
    heard = stream.heard()
    return np.array_equal(heard[:size], said.samples) and not heard[size:].any()


def test_every_sample_is_heard_in_order_at_the_speechs_rate(
    player: Player, speaker: FakeSpeaker
) -> None:
    said = speech(BLOCK * 5 + 7)
    assert player.play(said) is True
    [stream] = speaker.streams
    assert heard_whole(stream, said)
    assert not stream.written()[len(said.samples) :].any()  # nothing but silence after it
    assert stream.closed
    kwargs = stream.kwargs
    assert (kwargs["samplerate"], kwargs["blocksize"]) == (RATE, BLOCK)
    assert (kwargs["channels"], kwargs["dtype"]) == (1, "int16")
    assert "device" not in kwargs  # Windows' default speaker


def test_blocks_are_20_ms_at_any_rate(player: Player, speaker: FakeSpeaker) -> None:
    said = speech(1000, rate=16_000)
    assert player.play(said) is True
    assert speaker.streams[0].kwargs["blocksize"] == 320
    assert heard_whole(speaker.streams[0], said)


def test_the_end_is_heard_when_the_driver_tells_no_time(
    player: Player, speaker: FakeSpeaker
) -> None:
    speaker.tells_dac_time = False
    said = speech(BLOCK * 3)
    assert player.play(said) is True
    assert heard_whole(speaker.streams[0], said)


def test_the_last_word_gets_a_little_longer_than_the_driver_says(
    player: Player, speaker: FakeSpeaker
) -> None:
    said = speech(BLOCK * 3)
    assert player.play(said) is True
    assert len(speaker.streams[0].heard()) >= len(said.samples) + RATE // 10


def test_stop_in_the_margin_after_the_end_is_at_once(player: Player, speaker: FakeSpeaker) -> None:
    speaker.holds_at = 13  # the two blocks end at the 11th, by the driver's clock
    playing = Playing(player, speech(BLOCK * 2))
    assert speaker.held.wait(WAIT)
    assert player.playing
    player.stop()
    assert playing.result() is False
    assert len(speaker.streams[0].blocks) == 14


@pytest.mark.parametrize("tells_dac_time", [True, False])
def test_a_clock_that_stands_still_does_not_hold_play_for_ever(
    player: Player, speaker: FakeSpeaker, tells_dac_time: bool
) -> None:
    speaker.clock_runs, speaker.tells_dac_time = False, tells_dac_time
    said = speech(BLOCK * 3)
    playing = Playing(player, said)
    assert playing.result() is True
    [stream] = speaker.streams
    assert heard_whole(stream, said)
    silent = len(stream.blocks) - 3
    assert 59 <= silent < 200  # 0.18 s of latency and 1 s, and what the fake asks as it ends


def test_no_samples_is_played_without_a_speaker(player: Player, speaker: FakeSpeaker) -> None:
    assert player.play(speech(0)) is True
    assert speaker.streams == []


def test_stop_ends_play_at_once(player: Player, speaker: FakeSpeaker) -> None:
    speaker.holds_at = 3
    playing = Playing(player, speech(BLOCK * 50))
    assert speaker.held.wait(WAIT)
    assert player.playing
    asked = time.perf_counter()
    player.stop()
    assert playing.result() is False
    assert time.perf_counter() - asked < 0.1
    [stream] = speaker.streams
    assert len(stream.blocks) == 4 and not stream.blocks[3].any()  # asked after the stop: silence
    assert stream.dropped_at is not None and stream.closed
    assert not player.playing


def test_stop_cuts_the_tail_that_is_still_buffered(player: Player, speaker: FakeSpeaker) -> None:
    speaker.holds_at = 3  # all of it is written, and none of it heard yet
    playing = Playing(player, speech(BLOCK * 2))
    assert speaker.held.wait(WAIT)
    player.stop()
    assert playing.result() is False
    assert not speaker.streams[0].heard().any()


def test_stop_with_nothing_playing_does_not_stop_the_next(
    player: Player, speaker: FakeSpeaker
) -> None:
    player.stop()
    assert not player.playing
    assert player.play(speech(BLOCK)) is True


def test_stop_while_the_speaker_opens(speaker: FakeSpeaker) -> None:
    opening, opened = threading.Event(), threading.Event()

    def open_slowly(**kwargs: Any) -> FakeStream:
        opening.set()
        assert opened.wait(WAIT)
        return speaker(**kwargs)

    player = Player(open_slowly)
    playing = Playing(player, speech(BLOCK * 5))
    assert opening.wait(WAIT)
    player.stop()  # returns although the speaker is still opening
    opened.set()
    assert playing.result() is False
    assert not speaker.streams[0].written().any()
    assert speaker.streams[0].closed


def test_a_second_play_stops_the_first(player: Player, speaker: FakeSpeaker) -> None:
    speaker.holds_at = 3
    first = Playing(player, speech(BLOCK * 50))
    assert speaker.held.wait(WAIT)
    said = speech(BLOCK * 6, first=9000)
    speaker.holds_at = None
    assert player.play(said) is True
    assert first.result() is False
    assert len(speaker.streams) == 2
    assert heard_whole(speaker.streams[1], said)


def test_two_plays_at_the_same_moment_leave_one_heard() -> None:
    for _ in range(5):
        speaker = FakeSpeaker()
        speaker.holds_at = 2
        player = Player(speaker)
        together = threading.Barrier(2)
        said = [speech(BLOCK * 6), speech(BLOCK * 6, first=9000)]
        plays = [Playing(player, one, together.wait) for one in said]
        deadline = time.monotonic() + WAIT
        while not any(play.done.wait(0.001) for play in plays):  # the loser ends, the winner holds
            assert time.monotonic() < deadline
        speaker.go_on.set()
        results = [play.result() for play in plays]
        assert sorted(results) == [False, True]
        assert heard_whole(speaker.streams[-1], said[results.index(True)])
        assert not player.playing


@pytest.mark.parametrize("step", ["open_error", "start_error"])
def test_a_speaker_that_cannot_open(player: Player, speaker: FakeSpeaker, step: str) -> None:
    setattr(speaker, step, RuntimeError("Error opening 'Owner Headphones'"))
    with pytest.raises(NoSpeaker) as failed:
        player.play(speech(BLOCK * 3))
    assert "Headphones" not in str(failed.value)
    assert not player.playing
    assert all(stream.closed for stream in speaker.streams)
    setattr(speaker, step, None)
    assert player.play(speech(BLOCK * 3)) is True


def test_a_speaker_that_fails_in_the_middle(player: Player, speaker: FakeSpeaker) -> None:
    speaker.fails_at = 3
    with pytest.raises(NoSpeaker):
        player.play(speech(BLOCK * 50))
    assert not player.playing
    # PortAudio ended it by itself, perhaps to free it: it must be left alone
    speaker.streams[0].freed = True
    speaker.fails_at = None
    assert player.play(speech(BLOCK * 3)) is True
    assert not speaker.streams[0].used_after_free


def test_a_fault_while_filling_a_block_ends_it(player: Player, speaker: FakeSpeaker) -> None:
    two_channels = Speech(np.ones((BLOCK * 3, 2), dtype=np.int16), RATE)
    before = time.perf_counter()
    with pytest.raises(NoSpeaker):
        player.play(two_channels)
    assert time.perf_counter() - before < 1  # told by the stream, not by its silence
    speaker.streams[0].freed = True  # PortAudio ended it by itself
    assert player.play(speech(BLOCK * 3)) is True
    assert not speaker.streams[0].used_after_free


@pytest.mark.parametrize("blocks", [50, 2])  # in the middle, and while the end is still buffered
def test_listing_the_devices_again_ends_it(
    player: Player, speaker: FakeSpeaker, blocks: int
) -> None:
    speaker.holds_at = 3
    playing = Playing(player, speech(BLOCK * blocks))
    assert speaker.held.wait(WAIT)
    refresh_devices(speaker)
    with pytest.raises(NoSpeaker):
        playing.result()
    speaker.holds_at = None
    assert player.play(speech(BLOCK * 3)) is True
    assert not speaker.streams[0].used_after_free


def test_a_speaker_that_stops_asking(
    player: Player, speaker: FakeSpeaker, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(player_module, "STALL_SECONDS", 0.05)
    speaker.holds_at = 3
    with pytest.raises(NoSpeaker):
        player.play(speech(BLOCK * 50))
    assert speaker.streams[0].closed


def test_importing_the_player_loads_no_audio_library() -> None:
    code = "import sys, evra.speech.player; sys.exit('sounddevice' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
