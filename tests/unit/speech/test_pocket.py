import wave
from collections.abc import Sequence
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
    """Each take makes the next number of raw frames in `takes` (one frame when none are left),
    or as many as its cap allows, and gives back `samples`."""

    def __init__(self, samples: list[float], takes: Sequence[int] = ()) -> None:
        self.samples = samples
        self.takes = list(takes)
        self.calls: list[tuple[str, Any]] = []
        self.caps: list[str] = []

    def generate(self, text: str, config: Any, callback: Any) -> Any:
        self.calls.append((text, config))
        self.caps.append(config.extra["max_frames"])
        frames = min(self.takes.pop(0) if self.takes else 1, int(self.caps[-1]))
        for _ in range(frames):
            assert callback(np.zeros(1920, dtype=np.float32), 0.5) == 1
        return SimpleNamespace(samples=self.samples, sample_rate=24_000)


class SameTakeEachTime:
    """The real engine reads a sentence differently every time; a fixed seed makes it repeat."""

    def __init__(self, tts: Any, seed: int) -> None:
        self._tts = tts
        self._seed = str(seed)

    def generate(self, text: str, config: Any, callback: Any) -> Any:
        config.extra = {**config.extra, "seed": self._seed}
        return self._tts.generate(text, config, callback)


def real_engine(seed: int) -> PocketEngine:
    models_dir = resolve_paths().models_dir
    model_dir = CATALOG.engine.directory(models_dir)
    clips = {
        v.id: (v.clip.directory(models_dir) / v.clip.files[0].name, v.gain_db)
        for v in CATALOG.voices
    }
    return PocketEngine(model_dir, clips, tts=SameTakeEachTime(load_pocket(model_dir, 4), seed))


def write_clip(path: Path, *, channels: int = 1, width: int = 2, frames: int = 50) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(44_100)
        w.writeframes(np.full(100, 16_384, dtype="<i2").tobytes()[: frames * channels * width])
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
    engine = PocketEngine(Path("unused"), {"v": (clip, 0.0)}, tts=FakeTts([0.5]))
    with pytest.raises(ValueError, match="mono 16-bit"):
        engine.say("Hello.", "v")


def test_a_broken_clip_stops_only_its_own_voice(tmp_path: Path) -> None:
    garbled = tmp_path / "garbled.wav"
    garbled.write_bytes(b"not a sound")
    cut_short = tmp_path / "cut.wav"
    cut_short.write_bytes(b"")
    clips = {
        "good": (write_clip(tmp_path / "good.wav"), 0.0),
        "empty": (write_clip(tmp_path / "empty.wav", frames=0), 0.0),
        "missing": (tmp_path / "missing.wav", 0.0),
        "garbled": (garbled, 0.0),
        "cut": (cut_short, 0.0),
    }
    engine = PocketEngine(Path("unused"), clips, tts=FakeTts([0.5]))
    for voice_id in ("empty", "missing", "garbled", "cut"):
        with pytest.raises(ValueError, match="clip"):
            engine.say("Hello.", voice_id)
    assert len(engine.say("Hello.", "good").samples) == 1


def test_no_sound_for_real_words_is_an_error(tmp_path: Path) -> None:
    clips = {"v": (write_clip(tmp_path / "a.wav"), 0.0)}
    engine = PocketEngine(Path("unused"), clips, tts=FakeTts([]))
    with pytest.raises(RuntimeError) as error:
        engine.say("Hello.", "v")
    assert "Hello" not in str(error.value)


def test_a_take_may_be_only_as_long_as_its_text_needs(tmp_path: Path) -> None:
    tts = FakeTts([0.5])
    engine = PocketEngine(Path("unused"), {"v": (write_clip(tmp_path / "a.wav"), 0.0)}, tts=tts)
    engine.say("OK", "v")
    engine.say("x" * 80, "v")
    assert tts.caps == ["29", "150"]  # 2.25 s and 12 s, at 80 ms a frame


@pytest.mark.parametrize(
    ("takes", "retries"), [([28], 0), ([29, 5], 1), ([29, 29, 5], 2), ([29, 29, 29, 5], 2)]
)
def test_a_take_that_runs_on_is_tried_again_at_most_twice(
    tmp_path: Path, takes: list[int], retries: int
) -> None:
    tts = FakeTts([0.5], takes)
    engine = PocketEngine(Path("unused"), {"v": (write_clip(tmp_path / "a.wav"), 0.0)}, tts=tts)
    speech = engine.say("OK", "v")
    assert speech.retries == retries and len(tts.calls) == retries + 1
    assert len(speech.samples) == 1


@requires_models(*(spec.id for spec in CATALOG.specs))
def test_real_voices_speak_about_as_loud_as_one_another() -> None:
    engine = real_engine(seed=0)
    voice_ids = [v.id for v in CATALOG.voices]
    for voice_id in voice_ids:
        hello = engine.say("Hello there.", voice_id)
        assert hello.sample_rate == 24_000
        assert 0.4 <= len(hello.samples) / hello.sample_rate <= 3
    # Two words vary by up to 7 dB from take to take, so a few sentences are measured.
    levels = [loudness_db(engine.say(CONVERSATION, voice_id).samples) for voice_id in voice_ids]
    assert max(levels) - min(levels) <= 4


@requires_models(*(spec.id for spec in CATALOG.specs))
def test_real_short_reply_that_used_to_run_on_is_short() -> None:
    speech = real_engine(seed=2).say("OK", "voice-1")  # 16 s of sound without a cap
    assert speech.retries == 2  # the seed is the same each time, so every take runs on
    assert 0 < len(speech.samples) / speech.sample_rate < 3


def capped(tmp_path: Path, takes: list[int]) -> tuple[FakeTts, PocketEngine]:
    tts = FakeTts([0.5], takes)
    clips = {"v": (write_clip(tmp_path / "a.wav"), 0.0)}
    return tts, PocketEngine(Path("unused"), clips, tts=tts)


def test_a_long_text_never_asks_for_more_than_the_engines_own_limit(tmp_path: Path) -> None:
    tts, engine = capped(tmp_path, [500, 40])
    assert engine.say("x" * 800, "v").retries == 1  # one sentence that ran to that limit
    assert tts.caps == ["500", "500"]


def test_many_sentences_longer_than_one_may_be_are_not_a_take_that_ran_on(tmp_path: Path) -> None:
    class Sentences(FakeTts):
        def generate(self, text: str, config: Any, callback: Any) -> Any:
            for frames in (300, 300):  # the engine's limit is for each sentence
                self.takes = [frames]
                audio = super().generate(text, config, callback)
            return audio

    tts = Sentences([0.5])
    clips = {"v": (write_clip(tmp_path / "a.wav"), 0.0)}
    engine = PocketEngine(Path("unused"), clips, tts=tts)
    assert engine.say("x" * 800, "v").retries == 0
