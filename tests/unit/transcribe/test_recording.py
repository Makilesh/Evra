import threading
import time
from pathlib import Path

import numpy as np
import pytest

from evra.audio import devices_lock
from evra.capture.sources import DEVICES_BUSY_HINT, MicUnavailableError
from evra.paths import AppPaths
from evra.transcribe.recording import RecordingKit, frame_level
from tests.unit.capture.test_mic import FakeSd


def test_frame_level_maps_minus_60_to_0_dbfs_onto_0_to_1() -> None:
    assert frame_level(np.zeros(160, dtype=np.int16)) == 0.0
    assert frame_level(np.full(160, 32767, dtype=np.int16)) == pytest.approx(1.0, abs=1e-3)
    assert frame_level(np.full(160, 3277, dtype=np.int16)) == pytest.approx(40 / 60, abs=1e-3)
    assert frame_level(np.zeros(0, dtype=np.int16)) == 0.0


class FakeAsr:
    def __init__(self) -> None:
        self.warmups = 0
        self.stopped = False
        self.idle = False

    def warm_up(self) -> None:
        self.warmups += 1

    def stop(self) -> None:
        self.stopped = True

    def stop_if_idle(self) -> bool:
        return self.idle


def test_the_kit_loads_once_and_stops_the_worker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[AppPaths] = []

    def fake_models(paths: AppPaths) -> dict[str, Path]:
        calls.append(paths)
        return {"silero-vad": tmp_path}

    monkeypatch.setattr("evra.transcribe.recording.ensure_speech_models", fake_models)
    asr = FakeAsr()
    kit = RecordingKit(AppPaths.under(tmp_path), asr=asr)  # type: ignore[arg-type]
    kit.prepare()
    kit.prepare()
    assert len(calls) == 1 and asr.warmups == 1
    kit.close()
    assert asr.stopped


def test_the_kit_reloads_after_the_idle_worker_was_released(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "evra.transcribe.recording.ensure_speech_models", lambda paths: {"silero-vad": tmp_path}
    )
    asr = FakeAsr()
    kit = RecordingKit(AppPaths.under(tmp_path), asr=asr)  # type: ignore[arg-type]
    assert kit.release_if_idle() is False  # nothing loaded yet
    kit.prepare()
    assert kit.release_if_idle() is False  # used recently: the worker stays
    asr.idle = True
    assert kit.release_if_idle() is True
    kit.prepare()
    assert asr.warmups == 2  # the next recording loads it again


@pytest.mark.parametrize("refresh", [True, False])
def test_the_devices_are_listed_again_only_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refresh: bool
) -> None:
    """Listing again frees every open stream, one that still plays Evra's voice too."""
    listed: list[bool] = []
    module = "evra.transcribe.recording"
    monkeypatch.setattr(f"{module}.ensure_speech_models", lambda paths: {"silero-vad": tmp_path})
    monkeypatch.setattr(f"{module}.refresh_devices", lambda: listed.append(True))
    monkeypatch.setattr(f"{module}.resolve_mic", lambda name: 0)
    monkeypatch.setattr(f"{module}.silero_vad", lambda path: None)
    monkeypatch.setattr("evra.capture.mic.MicSource", lambda device, wait: None)
    monkeypatch.setattr("evra.capture.windows.LoopbackSource", lambda: None)
    kit = RecordingKit(AppPaths.under(tmp_path), asr=FakeAsr())  # type: ignore[arg-type]
    kit.new_recording(None, title="t", situation="s", refresh=refresh)
    assert listed == ([True] if refresh else [])


@pytest.mark.parametrize("stuck", ["before it is made", "before it starts"])
def test_a_recording_gives_up_on_a_sound_device_that_stays_busy(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, stuck: str
) -> None:
    """A headset that isn't responding can keep Windows busy opening it without end."""
    module = "evra.transcribe.recording"
    monkeypatch.setattr(devices_lock, "RECORD_WAIT_S", 0.1)
    monkeypatch.setattr(f"{module}.ensure_speech_models", lambda paths: {"silero-vad": tmp_path})
    monkeypatch.setattr(f"{module}.silero_vad", lambda path: None)
    monkeypatch.setattr("evra.capture.windows.LoopbackSource", lambda: None)
    port = FakeSd()
    monkeypatch.setattr("evra.capture.mic._sounddevice", lambda: port)
    monkeypatch.setattr("evra.capture.devices._sounddevice", lambda: port)
    kit = RecordingKit(AppPaths.under(tmp_path), asr=FakeAsr())  # type: ignore[arg-type]
    held, let_go = threading.Event(), threading.Event()

    def hold() -> None:
        with devices_lock.SOUND_DEVICES:
            held.set()
            let_go.wait(10)

    holding = threading.Thread(target=hold, daemon=True)

    def record() -> None:
        live = kit.new_recording(None, title="t", situation="s", refresh=False)
        if stuck == "before it starts":
            holding.start()
            assert held.wait(10)
        live.start()

    if stuck == "before it is made":
        holding.start()
        assert held.wait(10)
    began = time.monotonic()
    with pytest.raises(MicUnavailableError, match="still busy with another sound device") as raised:
        record()
    assert time.monotonic() - began < 2
    assert raised.value.hint == DEVICES_BUSY_HINT
    assert port.stream is None  # never overlapped instead
    let_go.set()
    holding.join(10)
