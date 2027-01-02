import contextlib
import threading
import time
from collections.abc import Callable, Iterator
from typing import Any

import numpy as np
import pytest
import samplerate

from evra.audio.devices_lock import SOUND_DEVICES
from evra.audio.frames import NS, SAMPLE_RATE, Float32Array
from evra.audio.ringbuffer import ChunkRing
from evra.audio.vad import VAD_WINDOW, silero_vad
from evra.capture.devices import list_mics, refresh_devices
from evra.capture.mic import MicSource
from evra.capture.sources import MIC_PRIVACY_HINT, CaptureError, MicUnavailableError
from evra.modelstore import load_voices
from evra.paths import resolve_paths
from evra.speech.pocket import PocketEngine
from evra.talk import listen
from evra.talk.listen import Level, Listener, ListenEvent, MicLost, SpeechEnded, SpeechStarted
from tests.conftest import requires_models

WAIT = 10.0  # only a broken listener waits this long
SILERO = resolve_paths().models_dir / "silero-vad" / "silero_vad.onnx"


@pytest.fixture(autouse=True)
def _patient(monkeypatch: pytest.MonkeyPatch) -> None:
    """A scripted microphone gives its sound at once, then none: only the tests about a lost
    microphone take that for a loss."""
    monkeypatch.setattr(listen, "LOST_AFTER_S", 60.0)


class FakeMic:
    """A microphone whose sound the test puts in, in 10 ms blocks with the time each arrives."""

    pads_silence = False
    native_channels = 1
    overflows = 0

    def __init__(self, rate: int = SAMPLE_RATE, latency_ns: int = 0) -> None:
        self.name = "Headset (Test)"
        self.native_rate = rate
        self.latency_ns = latency_ns
        self.ring = ChunkRing(10_000)
        self.at_start: Callable[[], object] = lambda: None
        self.open = False
        self.starts = 0

    def start(self) -> None:
        self.starts += 1
        self.at_start()
        self.open = True

    def stop(self) -> None:
        self.open = False

    def reopen(self) -> None:
        raise AssertionError("the listener opens a new source instead")

    def is_active(self) -> bool:
        return self.open

    def hear(self, audio: Float32Array, from_ns: int | None = None) -> int:
        """`audio`, whose first sample sounded at `from_ns` (now). Returns when it ended."""
        first = time.monotonic_ns() if from_ns is None else from_ns
        step = self.native_rate // 100
        end = first
        for at in range(0, len(audio), step):
            block = audio[at : at + step]
            end = first + (at + len(block)) * NS // self.native_rate
            self.ring.put(block[:, None], end + self.latency_ns)
        return end


class _Seg:
    def __init__(self, start: int, samples: Float32Array) -> None:
        self.start, self.samples = start, samples


class LoudVad:
    """Silero's rules on loudness: speech after 0.25 s of it, closed by 0.4 s without."""

    def __init__(self) -> None:
        self._audio: Float32Array = np.zeros(0, dtype=np.float32)
        self._first: int | None = None  # where the loud stretch began
        self._quiet = 0
        self._speech = False
        self._ready: list[_Seg] = []

    def accept_waveform(self, samples: Float32Array) -> None:
        at = len(self._audio)
        self._audio = np.concatenate([self._audio, samples])
        if np.abs(samples).max() > 0.05:
            self._first, self._quiet = at if self._first is None else self._first, 0
            self._speech = self._speech or len(self._audio) - self._first >= 4_000
            return
        self._quiet += len(samples)
        if not self._speech:
            self._first = None
        elif self._quiet >= 6_400:
            self._close(len(self._audio) - self._quiet)

    def _close(self, end: int) -> None:
        assert self._first is not None
        self._ready.append(_Seg(self._first, self._audio[self._first : end]))
        self._first, self._speech = None, False

    def flush(self) -> None:
        if self._speech:
            self._close(len(self._audio))

    def empty(self) -> bool:
        return not self._ready

    def is_speech_detected(self) -> bool:
        return self._speech

    @property
    def front(self) -> Any:
        return self._ready[0]

    def pop(self) -> None:
        self._ready.pop(0)


class Heard:
    def __init__(self) -> None:
        self.events: list[ListenEvent] = []
        self.threads: set[str] = set()
        self.locked = False
        self._new = threading.Condition()

    def __call__(self, event: ListenEvent) -> None:
        self.threads.add(threading.current_thread().name)
        if not isinstance(event, Level):
            free: list[bool] = []  # asked from another thread: an RLock lets its owner in again
            asking = threading.Thread(target=lambda: free.append(_is_free()))
            asking.start()
            asking.join()
            self.locked |= not free[0]
        with self._new:
            self.events.append(event)
            self._new.notify_all()

    def of(self, *kinds: type) -> list[Any]:
        with self._new:
            return [e for e in self.events if isinstance(e, kinds)]

    def wait_for(self, kind: type, count: int = 1) -> Any:
        with self._new:
            arrived = self._new.wait_for(
                lambda: sum(isinstance(e, kind) for e in self.events) >= count, WAIT
            )
            assert arrived, f"no {kind.__name__}: {[type(e).__name__ for e in self.events]}"
        return self.of(kind)[count - 1]


def _is_free() -> bool:
    taken = SOUND_DEVICES.acquire(timeout=1)
    if taken:
        SOUND_DEVICES.release()
    return taken


class Rig:
    def __init__(self, *mics: FakeMic, vad: Callable[[], Any] = LoudVad) -> None:
        self.mics = list(mics) or [FakeMic()]
        self.asked: list[int | None] = []
        self.heard = Heard()
        self.vads = 0

        def new_vad() -> Any:
            self.vads += 1
            return vad()

        self.listener = Listener(
            vad=new_vad,
            on_event=self.heard,
            source_for=self._source,
            resolver={"": None, "Headset": 3}.__getitem__,
        )

    def _source(self, device: int | None) -> FakeMic:
        self.asked.append(device)
        return self.mics[len(self.asked) - 1]


@pytest.fixture
def rig() -> Iterator[Rig]:
    rig = Rig()
    yield rig
    rig.listener.stop()


def loud(seconds: float, rate: int = SAMPLE_RATE) -> Float32Array:
    return (0.3 * np.sin(np.arange(round(seconds * rate)) * 1_500 / rate)).astype(np.float32)


def quiet(seconds: float, rate: int = SAMPLE_RATE) -> Float32Array:
    return np.zeros(round(seconds * rate), dtype=np.float32)


# --- speech ----------------------------------------------------------------------------------


def test_speech_gives_its_start_then_its_end_with_the_sound_and_pre_roll(rig: Rig) -> None:
    assert rig.listener.start("Headset") == "Headset (Test)"
    assert rig.asked == [3]
    word = loud(VAD_WINDOW * 20 / SAMPLE_RATE)
    lead = quiet(VAD_WINDOW * 30 / SAMPLE_RATE)
    audio = np.concatenate([lead, word, quiet(0.6)])
    began = time.monotonic_ns()
    rig.mics[0].hear(audio, began)
    ended = rig.heard.wait_for(SpeechEnded)
    started, _ = rig.heard.of(SpeechStarted, SpeechEnded)
    speech_at = (began + len(lead) * NS // SAMPLE_RATE) / NS
    assert speech_at + 0.25 <= started.at <= speech_at + 0.30
    assert ended.at == pytest.approx(speech_at + len(word) / SAMPLE_RATE, abs=0.001)
    first = len(lead) - round(0.3 * SAMPLE_RATE)
    want = np.round(audio[first : len(lead) + len(word)] * 32767).astype(np.int16)
    np.testing.assert_array_equal(ended.segment.pcm, want)
    assert rig.heard.threads == {"talk-listener"}
    assert rig.heard.locked is False


@pytest.mark.parametrize("rate", [48_000, 44_100])
def test_any_rate_becomes_16_khz(rate: int) -> None:
    rig = Rig(FakeMic(rate))
    rig.listener.start("")
    end = rig.mics[0].hear(np.concatenate([quiet(0.5, rate), loud(1.0, rate), quiet(0.6, rate)]))
    ended = rig.heard.wait_for(SpeechEnded)
    rig.listener.stop()
    assert len(ended.segment.pcm) == pytest.approx(1.3 * SAMPLE_RATE, abs=2 * VAD_WINDOW)
    assert ended.at == pytest.approx(end / NS - 0.6, abs=0.04)


def test_the_end_is_timed_without_the_latency_or_a_late_block() -> None:
    """Blocks can only come late, so the earliest one since then tells the time."""
    mic = FakeMic(latency_ns=180_000_000)
    rig = Rig(mic)
    rig.listener.start("")
    lead, word = VAD_WINDOW * 10, VAD_WINDOW * 20
    audio = np.concatenate([quiet(lead / SAMPLE_RATE), loud(word / SAMPLE_RATE), quiet(0.6)])
    began = time.monotonic_ns()
    late = (lead + word) // 160  # the block the speech ends in
    for i in range(len(audio) // 160):
        arrives = began + (i + 1) * NS // 100 + mic.latency_ns + (90_000_000 if i == late else 0)
        mic.ring.put(audio[i * 160 : (i + 1) * 160, None], arrives)
    ended = rig.heard.wait_for(SpeechEnded)
    rig.listener.stop()
    assert ended.at == pytest.approx(began / NS + (lead + word) / SAMPLE_RATE, abs=0.001)


def test_speech_without_a_pause_ends_and_starts_again(rig: Rig) -> None:
    rig.listener.start("")
    rig.mics[0].hear(np.concatenate([loud(21.0), quiet(0.6)]))
    rig.heard.wait_for(SpeechEnded, 2)
    kinds = [type(e) for e in rig.heard.of(SpeechStarted, SpeechEnded)]
    assert kinds == [SpeechStarted, SpeechEnded, SpeechStarted, SpeechEnded]


def test_the_level_is_told_at_most_15_times_a_second(rig: Rig) -> None:
    began = time.monotonic()
    rig.listener.start("")
    rig.mics[0].hear(np.full(1_600, 0.1, dtype=np.float32))
    rig.heard.wait_for(Level, 8)
    levels, took = rig.heard.of(Level), time.monotonic() - began
    assert max(e.level for e in levels) == pytest.approx(40 / 60)
    assert len(levels) <= took * 15 + 2


@requires_models("silero-vad", *(spec.id for spec in load_voices().specs))
@pytest.mark.parametrize("rate", [48_000, 44_100])
def test_real_speech_through_the_real_silero(spoken: Float32Array, rate: int) -> None:
    speech = samplerate.resample(spoken, rate / 24_000, "sinc_fastest").astype(np.float32)
    above = np.nonzero(np.abs(speech) > 0.02)[0]
    rig = Rig(FakeMic(rate), vad=lambda: silero_vad(SILERO))
    rig.listener.start("")
    began = time.monotonic_ns()
    rig.mics[0].hear(np.concatenate([quiet(0.5, rate), speech, quiet(1.0, rate)]), began)
    _drained(rig.mics[0])
    rig.heard.wait_for(Level, len(rig.heard.of(Level)) + 2)  # what was taken is also told
    rig.listener.stop()
    # the voice reads it a little differently each time: a soft start is heard later, and a long
    # pause would make two of it
    started, ended = rig.heard.of(SpeechStarted)[0], rig.heard.of(SpeechEnded)
    first, last = (began / NS + 0.5 + above[i] / rate for i in (0, -1))
    assert first < started.at < last
    speech_from = ended[0].at - len(ended[0].segment.pcm) / SAMPLE_RATE + 0.3  # after the pre-roll
    assert started.at - speech_from == pytest.approx(0.314, abs=0.04)  # as soon as Silero could
    assert -0.1 <= ended[-1].at - last <= 0.35


@pytest.fixture(scope="module")
def spoken() -> Float32Array:
    """A made-up sentence, said by an installed voice; nothing is played."""
    models, catalog = resolve_paths().models_dir, load_voices()
    voice = catalog.voices[0]
    clip = voice.clip.directory(models) / voice.clip.files[0].name
    engine = PocketEngine(catalog.engine.directory(models), {voice.id: (clip, voice.gain_db)})
    said = engine.say("I think we should wait until January.", voice.id)
    assert said.sample_rate == 24_000
    return said.samples.astype(np.float32) / 32768


# --- mute ------------------------------------------------------------------------------------


def _drained(mic: FakeMic) -> None:
    """Wait until the listener has taken everything put in so far."""
    until = time.monotonic() + WAIT
    while mic.ring._items:
        assert time.monotonic() < until
        threading.Event().wait(0.001)


def test_a_mute_cuts_speech_without_an_end_and_unmute_starts_afresh(rig: Rig) -> None:
    [mic] = rig.mics
    rig.listener.start("")
    mic.hear(loud(0.5))
    rig.heard.wait_for(SpeechStarted)
    rig.listener.mute()
    mic.hear(np.concatenate([loud(0.5), quiet(0.6), loud(0.5), quiet(0.6)]))
    _drained(mic)
    before = len(rig.heard.events)
    assert mic.open and mic.starts == 1  # opening takes time, so it stays open
    rig.listener.unmute()
    mic.hear(np.concatenate([loud(0.5), quiet(0.6)]))
    ended = rig.heard.wait_for(SpeechEnded)
    after = [e for e in rig.heard.events[before:] if not isinstance(e, Level)]
    assert [type(e) for e in after] == [SpeechStarted, SpeechEnded]
    # nothing before it, not even as pre-roll
    assert ended.segment.start_index == 0
    assert len(ended.segment.pcm) <= 0.5 * SAMPLE_RATE + VAD_WINDOW


def test_nothing_is_told_while_muted(rig: Rig) -> None:
    [mic] = rig.mics
    rig.listener.start("")
    rig.heard.wait_for(Level)
    rig.listener.mute()
    mic.hear(loud(0.1))
    _drained(mic)
    told = len(rig.heard.events)
    mic.hear(np.concatenate([loud(1.0), quiet(0.6)]))
    _drained(mic)
    assert len(rig.heard.events) == told


def test_sound_from_before_the_unmute_that_arrives_after_it_is_dropped() -> None:
    """The microphone hands its sound over late, so Evra's last word can still be on its way."""
    mic = FakeMic(latency_ns=180_000_000)
    rig = Rig(mic)
    rig.listener.start("")
    rig.listener.mute()
    rig.listener.unmute()
    now = time.monotonic_ns()
    mic.hear(np.concatenate([loud(0.5), quiet(0.5)]), now - NS)
    mic.hear(np.concatenate([loud(0.8), quiet(0.6)]), now + NS)
    ended = rig.heard.wait_for(SpeechEnded)
    rig.listener.stop()
    assert len(rig.heard.of(SpeechEnded)) == 1
    assert ended.at == pytest.approx(now / NS + 1.8, abs=0.04)


def test_unmute_without_a_mute_keeps_the_speech_that_runs(rig: Rig) -> None:
    rig.listener.start("")
    rig.mics[0].hear(loud(0.5))
    rig.heard.wait_for(SpeechStarted)
    rig.listener.unmute()
    rig.mics[0].hear(quiet(0.6))
    rig.heard.wait_for(SpeechEnded)
    assert rig.vads == 1


def test_mute_and_unmute_with_nothing_running_do_nothing(rig: Rig) -> None:
    rig.listener.mute()
    rig.listener.unmute()
    rig.listener.stop()
    assert rig.asked == []


# --- a microphone that goes away ---------------------------------------------------------------


def test_the_wait_for_a_silent_microphone_is_2_s(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.undo()
    assert listen.LOST_AFTER_S == 2.0


def test_a_mic_that_stops_is_opened_once_more_then_lost(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(listen, "LOST_AFTER_S", 0.05)
    rig = Rig(FakeMic(), FakeMic())
    rig.mics[0].at_start = lambda: rig.mics[0].hear(loud(0.5))
    closed_when_told: list[bool] = []
    tell = rig.heard.__call__

    def on_event(event: ListenEvent) -> None:
        if isinstance(event, MicLost):
            closed_when_told.append(not any(m.open for m in rig.mics))
        tell(event)

    listener = Listener(
        vad=LoudVad, on_event=on_event, source_for=rig._source, resolver=lambda name: None
    )
    listener.start("")
    rig.heard.wait_for(MicLost)
    listener.stop()
    assert closed_when_told == [True]
    assert [m.starts for m in rig.mics] == [1, 1]
    # what was said before the sound stopped is not lost
    kinds = [type(e) for e in rig.heard.of(SpeechStarted, SpeechEnded, MicLost)]
    assert kinds == [SpeechStarted, SpeechEnded, MicLost]


def test_a_mic_that_comes_back_goes_on_and_has_its_try_again(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(listen, "LOST_AFTER_S", 0.05)
    monkeypatch.setattr(listen, "STEADY_S", 1.0)
    rig = Rig(FakeMic(), FakeMic(48_000), FakeMic())
    back = np.concatenate([loud(0.5, 48_000), quiet(0.6, 48_000)])
    rig.mics[1].at_start = lambda: rig.mics[1].hear(back)
    rig.listener.start("")
    rig.heard.wait_for(MicLost)
    rig.listener.stop()
    assert [m.starts for m in rig.mics] == [1, 1, 1]
    kinds = [type(e) for e in rig.heard.of(SpeechStarted, SpeechEnded, MicLost)]
    assert kinds == [SpeechStarted, SpeechEnded, MicLost]


def test_a_mic_that_gives_a_little_each_time_is_lost_the_second_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(listen, "LOST_AFTER_S", 0.05)
    rig = Rig(*(FakeMic() for _ in range(5)))
    for mic in rig.mics:
        mic.at_start = lambda mic=mic: mic.hear(quiet(0.01))  # type: ignore[misc]
    rig.listener.start("")
    rig.heard.wait_for(MicLost)
    rig.listener.stop()
    assert [m.starts for m in rig.mics] == [1, 1, 0, 0, 0]


def test_a_mic_that_cannot_be_opened_again_is_lost_even_while_muted(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(listen, "LOST_AFTER_S", 0.05)
    rig = Rig(FakeMic(), FakeMic())

    def gone() -> None:
        raise MicUnavailableError("gone", MIC_PRIVACY_HINT)

    rig.mics[1].at_start = gone
    rig.listener.start("")
    rig.listener.mute()
    rig.heard.wait_for(MicLost)
    rig.listener.stop()
    assert not any(m.open for m in rig.mics)


def test_a_detector_that_fails_closes_the_microphone_and_says_so() -> None:
    class Broken(LoudVad):
        def accept_waveform(self, samples: Float32Array) -> None:
            raise RuntimeError("onnxruntime failed")

    rig = Rig(vad=Broken)
    rig.listener.start("")
    rig.mics[0].hear(loud(0.1))
    rig.heard.wait_for(MicLost)
    assert rig.mics[0].open is False
    rig.listener.stop()


# --- start and stop --------------------------------------------------------------------------


def test_a_mic_that_cannot_open_says_why() -> None:
    rig = Rig()

    def blocked() -> None:
        raise MicUnavailableError("could not open microphone", MIC_PRIVACY_HINT)

    rig.mics[0].at_start = blocked
    with pytest.raises(CaptureError) as raised:
        rig.listener.start("")
    assert raised.value.hint == MIC_PRIVACY_HINT
    assert not any(t.name == "talk-listener" for t in threading.enumerate())
    rig.listener.stop()


def _stop(listener: Listener) -> float:
    began = time.perf_counter()
    listener.stop()
    return time.perf_counter() - began


def test_stop_closes_the_stream_and_nothing_is_told_after_it(rig: Rig) -> None:
    rig.listener.start("")
    rig.mics[0].hear(loud(0.5))
    rig.heard.wait_for(SpeechStarted)
    assert _stop(rig.listener) < 1
    assert rig.mics[0].open is False
    assert not any(t.name == "talk-listener" for t in threading.enumerate())
    assert rig.heard.of(SpeechEnded) == []


def test_starting_again_closes_the_one_before() -> None:
    rig = Rig(FakeMic(), FakeMic())
    rig.listener.start("")
    rig.listener.start("Headset")
    assert [m.open for m in rig.mics] == [False, True]
    rig.listener.stop()
    assert rig.mics[1].open is False


def test_stop_while_an_event_is_still_being_handled() -> None:
    entered, go_on = threading.Event(), threading.Event()

    def on_event(event: ListenEvent) -> None:
        entered.set()
        go_on.wait(WAIT)

    mic = FakeMic()
    listener = Listener(
        vad=LoudVad, on_event=on_event, source_for=lambda d: mic, resolver=lambda n: None
    )
    listener.start("")
    assert entered.wait(WAIT)
    assert _stop(listener) < 1
    assert mic.open is False
    go_on.set()


def test_stop_from_on_event_itself() -> None:
    mic, stopped = FakeMic(), threading.Event()
    took: list[float] = []

    def on_event(event: ListenEvent) -> None:
        took.append(_stop(listener))
        stopped.set()

    listener = Listener(
        vad=LoudVad, on_event=on_event, source_for=lambda d: mic, resolver=lambda n: None
    )
    listener.start("")
    assert stopped.wait(WAIT)
    assert len(took) == 1 and took[0] < 1
    assert mic.open is False


def test_stop_while_the_microphone_is_still_opening() -> None:
    """Windows can't be told to give up opening one: it is closed as soon as it has opened."""
    rig = Rig()
    [mic] = rig.mics
    opening, opened, closed = (threading.Event() for _ in range(3))

    def slowly() -> None:
        opening.set()
        assert opened.wait(WAIT)

    mic.at_start = slowly
    mic.stop = closed.set  # type: ignore[method-assign]
    outcome: list[object] = []

    def start() -> None:
        try:
            outcome.append(rig.listener.start(""))
        except CaptureError as exc:
            outcome.append(exc)

    starting = threading.Thread(target=start, daemon=True)
    starting.start()
    assert opening.wait(WAIT)
    assert _stop(rig.listener) < 1
    opened.set()
    starting.join(WAIT)
    assert closed.wait(WAIT)
    assert isinstance(outcome[0], CaptureError)
    assert rig.heard.events == []


def test_stop_while_it_is_opened_once_more(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(listen, "LOST_AFTER_S", 0.05)
    rig = Rig(FakeMic(), FakeMic())
    second = rig.mics[1]
    opening, opened, closed = (threading.Event() for _ in range(3))

    def slowly() -> None:
        opening.set()
        assert opened.wait(WAIT)

    second.at_start = slowly
    second.stop = closed.set  # type: ignore[method-assign]
    rig.listener.start("")
    assert opening.wait(WAIT)
    assert rig.mics[0].open is False
    assert _stop(rig.listener) < 1
    opened.set()
    assert closed.wait(WAIT)
    assert rig.heard.of(MicLost) == []


def test_a_loss_is_not_told_after_a_stop(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(listen, "LOST_AFTER_S", 0.05)
    rig = Rig(FakeMic(), FakeMic())
    closing, closed = threading.Event(), threading.Event()

    def slowly() -> None:
        closing.set()
        assert closed.wait(WAIT)

    rig.mics[1].stop = slowly  # type: ignore[method-assign]
    rig.listener.start("")
    assert closing.wait(WAIT)
    assert rig.listener.stop() is False
    threads = [t for t in threading.enumerate() if t.name == "talk-listener"]
    closed.set()
    for thread in threads:
        thread.join(WAIT)
    assert rig.heard.of(MicLost) == []
    assert rig.listener.stop() is True


class Port:
    """sounddevice over a PortAudio that frees every stream when it lists devices again. Its
    streams take until `opened` to start. Notes each use of a freed one."""

    PortAudioError = OSError

    def __init__(self) -> None:
        self.opening, self.opened, self.listed = (threading.Event() for _ in range(3))
        self.streams: list[PortStream] = []
        self.after_free: list[str] = []

    def query_devices(self, device: Any = None, kind: str | None = None) -> Any:
        return {"name": "Mic", "default_samplerate": 48_000.0}

    def InputStream(self, **_: Any) -> "PortStream":
        self.streams.append(PortStream(self))
        return self.streams[-1]

    def _terminate(self) -> None:
        for stream in self.streams:
            stream.freed = True

    def _initialize(self) -> None:
        self.listed.set()


class PortStream:
    latency = 0.0

    def __init__(self, port: Port) -> None:
        self.port, self.freed, self.closed = port, False, False

    def _use(self, name: str) -> None:
        if self.freed:
            self.port.after_free.append(name)

    def start(self) -> None:
        self.port.opening.set()
        assert self.port.opened.wait(WAIT)

    def stop(self) -> None:
        self._use("stop")

    def close(self) -> None:
        self._use("close")
        self.closed = True


def test_devices_listed_again_right_after_a_stop_free_no_stream_in_use() -> None:
    port = Port()
    listener = Listener(
        vad=LoudVad,
        on_event=lambda event: None,
        source_for=lambda device: MicSource(device, backend=port),
        resolver=lambda name: None,
    )

    def start() -> None:
        with contextlib.suppress(CaptureError):
            listener.start("")

    starting = threading.Thread(target=start, daemon=True)
    starting.start()
    assert port.opening.wait(WAIT)
    assert listener.stop() is False  # it gave up waiting: the stream is not closed yet
    assert listener.stop() is False  # asking again tells the same
    threading.Thread(target=refresh_devices, args=(port,), daemon=True).start()
    assert not port.listed.wait(0.05)  # it waits for the open
    port.opened.set()
    starting.join(WAIT)
    assert listener.stop() is True
    assert port.listed.wait(WAIT)
    assert port.streams[0].closed
    assert port.after_free == []


def test_starting_again_waits_for_the_one_before_to_close() -> None:
    """Else its late close could come after the devices are listed again."""
    rig = Rig(FakeMic(), FakeMic())
    closed = threading.Event()
    rig.mics[0].stop = lambda: closed.wait(WAIT) and None  # type: ignore[method-assign]
    rig.listener.start("")
    with pytest.raises(CaptureError):
        rig.listener.start("")
    assert rig.mics[1].starts == 0
    assert rig.listener.stop() is False
    closed.set()
    rig.listener.start("")
    assert rig.mics[1].open
    assert rig.listener.stop() is True


def test_stop_while_a_start_waits_for_the_one_before_asks_both() -> None:
    """The new one has nothing open yet, but the one before it does."""
    rig = Rig(FakeMic(), FakeMic())
    closing, closed = threading.Event(), threading.Event()

    def slowly() -> None:
        closing.set()
        assert closed.wait(WAIT)

    rig.mics[0].stop = slowly  # type: ignore[method-assign]
    rig.listener.start("")
    refused = threading.Event()

    def again() -> None:
        with contextlib.suppress(CaptureError):
            rig.listener.start("")
        refused.set()

    threading.Thread(target=again, daemon=True).start()
    assert closing.wait(WAIT)
    assert _stop_says(rig.listener) is False
    assert refused.wait(WAIT)
    assert _stop_says(rig.listener) is False  # still, after the start has given up
    closed.set()
    assert _stop_says(rig.listener) is True
    assert rig.mics[1].starts == 0


def _stop_says(listener: Listener) -> bool:
    began = time.monotonic()
    said = listener.stop()
    assert time.monotonic() - began < 1
    return said


def test_the_name_told_is_the_whole_one() -> None:
    """MME cuts a name at 31 characters; the list of microphones shows it whole."""

    class Named(Port):
        def query_devices(self, device: Any = None, kind: str | None = None) -> Any:
            whole = "Microphone Array (Realtek(R) Audio)"
            rows = [
                {"name": name, "hostapi": i, "max_input_channels": 1, "default_samplerate": 48e3}
                for i, name in enumerate([whole[:31], whole])
            ]
            return rows[0] if kind else rows

    port = Named()
    port.opened.set()
    listener = Listener(
        vad=LoudVad,
        on_event=lambda event: None,
        source_for=lambda device: MicSource(device, backend=port),
        resolver=lambda name: 0,
    )
    try:
        assert (
            listener.start("") == list_mics(port).default == "Microphone Array (Realtek(R) Audio)"
        )
    finally:
        listener.stop()


def test_stops_against_a_close_that_hangs_share_one_thread(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(listen, "STOP_S", 0.02)
    rig = Rig()
    closed = threading.Event()
    before = set(threading.enumerate())
    rig.mics[0].stop = lambda: closed.wait(WAIT)  # type: ignore[method-assign, return-value, assignment]
    rig.listener.start("")
    assert [rig.listener.stop() for _ in range(5)] == [False] * 5
    waiting = [t for t in set(threading.enumerate()) - before if t.name == "talk-mic-closer"]
    monkeypatch.setattr(listen, "STOP_S", WAIT)
    closed.set()
    assert rig.listener.stop() is True
    assert len(waiting) == 1
