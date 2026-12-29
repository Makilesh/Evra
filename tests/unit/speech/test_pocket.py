import wave
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from evra.audio.frames import Int16Array
from evra.modelstore import load_voices
from evra.paths import resolve_paths
from evra.speech.pocket import PocketEngine, load_pocket
from tests.conftest import requires_models

CATALOG = load_voices()
CONVERSATION = (
    "Okay, so the real worry is the team, not the date. If you wait until January, you give "
    "the team a rest, but the customer loses a month they were counting on. What would have "
    "to be true for you to feel good about shipping this on Friday?"
)


class FakeTts:
    def __init__(self, samples: list[float]) -> None:
        self.samples = samples
        self.calls: list[tuple[str, Any]] = []

    def generate(self, text: str, config: Any) -> Any:
        self.calls.append((text, config))
        return SimpleNamespace(samples=self.samples, sample_rate=24_000)


class SameTakeEachTime:
    """The real engine reads a sentence differently every time; a fixed seed makes it repeat."""

    def __init__(self, tts: Any) -> None:
        self._tts = tts

    def generate(self, text: str, config: Any) -> Any:
        config.extra = {"seed": "0"}
        return self._tts.generate(text, config)


def write_clip(path: Path, *, channels: int = 1, width: int = 2) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(44_100)
        w.writeframes(np.full(100, 16_384, dtype="<i2").tobytes()[: 50 * channels * width])
    return path


def loudness_db(samples: Int16Array) -> float:
    """The level of the speech itself: 10 ms stretches 30 dB under the loudest are pauses."""
    stretches = samples[: len(samples) // 240 * 240].reshape(-1, 240) / 32768
    power = (stretches**2).mean(axis=1)
    return float(10 * np.log10(power[power > power.max() / 1000].mean()))


def test_each_voice_speaks_from_its_own_clip_with_its_gain(tmp_path: Path) -> None:
    tts = FakeTts([0.0, 0.25, -0.25])
    clip = write_clip(tmp_path / "a.wav")
    engine = PocketEngine(Path("unused"), {"plain": (clip, 0.0), "quiet": (clip, 6.0)}, tts=tts)
    clip.unlink()  # read once, at the start

    plain = engine.say("Hello.", "plain")
    quiet = engine.say("Hello.", "quiet")

    assert plain.sample_rate == 24_000 and plain.samples.dtype == np.int16
    assert plain.samples.tolist() == [0, 8192, -8192]
    assert quiet.samples.tolist() == [0, 16345, -16345]
    text, config = tts.calls[0]
    assert text == "Hello." and config.num_steps == 5
    assert config.reference_sample_rate == 44_100
    assert list(config.reference_audio) == [0.5] * 50


def test_gain_never_wraps_past_the_16_bit_range(tmp_path: Path) -> None:
    clip = write_clip(tmp_path / "a.wav")
    engine = PocketEngine(Path("unused"), {"v": (clip, 12.0)}, tts=FakeTts([0.9, -0.9, 1.0, -1.0]))
    assert engine.say("Hello.", "v").samples.tolist() == [32767, -32768, 32767, -32768]


@pytest.mark.parametrize(("channels", "width"), [(2, 2), (1, 1), (1, 3)])
def test_a_clip_that_is_not_mono_16_bit_is_refused(
    tmp_path: Path, channels: int, width: int
) -> None:
    clip = write_clip(tmp_path / "a.wav", channels=channels, width=width)
    with pytest.raises(ValueError, match="mono 16-bit"):
        PocketEngine(Path("unused"), {"v": (clip, 0.0)}, tts=FakeTts([]))


@requires_models(*(spec.id for spec in CATALOG.specs))
def test_real_voices_speak_about_as_loud_as_one_another() -> None:
    models_dir = resolve_paths().models_dir
    model_dir = CATALOG.engine.directory(models_dir)
    clips = {
        v.id: (v.clip.directory(models_dir) / v.clip.files[0].name, v.gain_db)
        for v in CATALOG.voices
    }
    engine = PocketEngine(model_dir, clips, tts=SameTakeEachTime(load_pocket(model_dir, 4)))
    for voice_id in clips:
        hello = engine.say("Hello there.", voice_id)
        assert hello.sample_rate == 24_000
        assert 0.4 <= len(hello.samples) / hello.sample_rate <= 3
    # Two words vary by up to 8 dB from take to take, so a few sentences are measured.
    levels = [loudness_db(engine.say(CONVERSATION, voice_id).samples) for voice_id in clips]
    assert max(levels) - min(levels) <= 4
