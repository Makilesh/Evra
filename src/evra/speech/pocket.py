"""Pocket TTS via sherpa-onnx, on CPU. It copies a voice from a short clip of someone reading.
Runs inside the voice worker."""

from __future__ import annotations

import wave
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import numpy as np

from evra.audio.frames import Float32Array, Int16Array

VOICE_RATE: Final = 24_000  # what Pocket speaks at
NUM_STEPS: Final = 5


@dataclass(frozen=True)
class Speech:
    samples: Int16Array  # mono
    sample_rate: int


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
        return pcm.astype(np.float32) / np.float32(32768), clip.getframerate()


def _generation_config(clip: Path) -> Any:
    import sherpa_onnx as so

    config = so.GenerationConfig()
    config.reference_audio, config.reference_sample_rate = _read_clip(clip)
    config.num_steps = NUM_STEPS
    return config


class PocketEngine:
    """`clips` maps a voice's id to its clip and the gain in dB that evens out its loudness."""

    def __init__(
        self,
        model_dir: Path,
        clips: Mapping[str, tuple[Path, float]],
        num_threads: int = 4,
        *,
        tts: Any = None,
    ) -> None:
        self._voices = {
            voice_id: (_generation_config(clip), 10 ** (gain_db / 20))
            for voice_id, (clip, gain_db) in clips.items()
        }
        self._tts = tts or load_pocket(model_dir, num_threads)

    def say(self, text: str, voice_id: str) -> Speech:
        config, gain = self._voices[voice_id]
        audio = self._tts.generate(text, config)
        scaled = np.rint(np.asarray(audio.samples, dtype=np.float32) * gain * 32768)
        return Speech(np.clip(scaled, -32768, 32767).astype(np.int16), audio.sample_rate)
