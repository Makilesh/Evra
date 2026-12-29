"""Pocket TTS via sherpa-onnx, on CPU. It copies a voice from a short clip of someone reading.
Runs inside the voice worker."""

from __future__ import annotations

import math
import wave
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np

from evra.audio.frames import Float32Array, Int16Array

VOICE_RATE: Final = 24_000  # what Pocket speaks at
NUM_STEPS: Final = 5
FRAME_SAMPLES: Final = 1920  # Pocket makes sound 80 ms at a time
ENGINE_FRAMES: Final = 500  # the most the engine makes of one sentence, unless told less
MAX_RETRIES: Final = 2


@dataclass(frozen=True)
class Speech:
    samples: Int16Array  # mono
    sample_rate: int
    retries: int = 0  # takes thrown away because they ran on


def load_pocket(model_dir: Path, num_threads: int) -> Any:
    import sherpa_onnx as so

    pocket = so.OfflineTtsPocketModelConfig(
        lm_flow=str(model_dir / "lm_flow.int8.onnx"),
        lm_main=str(model_dir / "lm_main.int8.onnx"),
        encoder=str(model_dir / "encoder.onnx"),
        decoder=str(model_dir / "decoder.int8.onnx"),
        text_conditioner=str(model_dir / "text_conditioner.onnx"),
        vocab_json=str(model_dir / "vocab.json"),
        token_scores_json=str(model_dir / "token_scores.json"),
    )
    model = so.OfflineTtsModelConfig(
        pocket=pocket,
        num_threads=num_threads,
        debug=False,  # debug output could quote the text being spoken
        provider="cpu",
    )
    return so.OfflineTts(so.OfflineTtsConfig(model=model))


def _read_clip(path: Path) -> tuple[Float32Array, int]:
    with wave.open(str(path)) as clip:
        if clip.getnchannels() != 1 or clip.getsampwidth() != 2:
            raise ValueError(f"{path.name} is not a mono 16-bit clip")
        pcm = np.frombuffer(clip.readframes(clip.getnframes()), dtype="<i2")
        if not len(pcm):
            raise ValueError(f"{path.name} is an empty clip")
        return pcm.astype(np.float32) / np.float32(32768), clip.getframerate()


def _generation_config(clip: Path) -> Any:
    import sherpa_onnx as so

    config = so.GenerationConfig()
    config.reference_audio, config.reference_sample_rate = _read_clip(clip)
    config.num_steps = NUM_STEPS
    return config


def _max_frames(text: str) -> int:
    """The most sound `text` may take: 2 s and an eighth of a second a character, well over what
    any voice needs. The engine applies it to each sentence of the text."""
    return math.ceil((2 + len(text) / 8) * VOICE_RATE / FRAME_SAMPLES)


class PocketEngine:
    """`clips` maps a voice's id to its clip and the gain in dB that evens out its loudness.
    A clip that can't be used stops only its own voice, when that voice is asked for."""

    def __init__(
        self,
        model_dir: Path,
        clips: Mapping[str, tuple[Path, float]],
        num_threads: int = 4,
        *,
        tts: Any = None,
    ) -> None:
        self._voices: dict[str, tuple[Any, float]] = {}
        self._broken: dict[str, str] = {}
        for voice_id, (clip, gain_db) in clips.items():
            try:
                self._voices[voice_id] = (_generation_config(clip), 10 ** (gain_db / 20))
            except (OSError, EOFError, ValueError, wave.Error) as exc:
                self._broken[voice_id] = f"{voice_id} has no usable clip: {exc}"
        self._tts = tts or load_pocket(model_dir, num_threads)

    def say(self, text: str, voice_id: str) -> Speech:
        if voice_id in self._broken:
            raise ValueError(self._broken[voice_id])
        config, gain = self._voices[voice_id]
        max_frames = _max_frames(text)
        config.extra = {"max_frames": str(min(max_frames, ENGINE_FRAMES))}
        retries = 0
        audio, frames = self._take(text, config)
        # exactly the engine's own limit is one sentence that ran to it; more is several sentences
        while (frames >= max_frames or frames == ENGINE_FRAMES) and retries < MAX_RETRIES:
            retries += 1
            audio, frames = self._take(text, config)
        if not audio.samples:
            raise RuntimeError("the voice made no sound")
        scaled = np.rint(np.asarray(audio.samples, dtype=np.float32) * gain * 32768)
        samples = np.clip(scaled, -32768, 32767).astype(np.int16)
        return Speech(samples, audio.sample_rate, retries)

    def _take(self, text: str, config: Any) -> tuple[Any, float]:
        """One reading, and how many frames it ran for. When Pocket finds the end of a very short
        text in its first frame it misses it and babbles on to the limit. The finished sound can't
        show that, since the engine shortens its silences, so the raw frames are counted."""
        raw_samples = 0

        def count(samples: Any, _progress: float) -> int:
            nonlocal raw_samples
            raw_samples += len(samples)
            return 1  # keep going

        audio = self._tts.generate(text, config, count)
        return audio, raw_samples / FRAME_SAMPLES
