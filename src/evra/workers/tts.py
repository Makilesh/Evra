"""The voice worker (BUILD.md §4): Pocket TTS runs in its own process."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import structlog

from evra.modelstore import VoiceCatalog
from evra.speech.pocket import VOICE_RATE, PocketEngine, Speech
from evra.speech.spoken import spoken
from evra.workers.protocol import Handler
from evra.workers.supervisor import Worker

log = structlog.get_logger(__name__)


def make_tts_handler(
    model_dir: str, clips: Mapping[str, tuple[str, float]], num_threads: int = 4
) -> Handler:
    """Runs inside the worker process: load the model once, then answer requests."""
    paths = {voice_id: (Path(clip), gain_db) for voice_id, (clip, gain_db) in clips.items()}
    engine = PocketEngine(Path(model_dir), paths, num_threads)

    def handle(op: str, payload: Any) -> Any:
        if op == "ping":
            return "pong"
        if op == "say":
            speech = engine.say(payload["text"], payload["voice_id"])
            return {
                "pcm": speech.samples.astype("<i2").tobytes(),
                "sample_rate": speech.sample_rate,
                "retries": speech.retries,
            }
        raise ValueError(f"unknown op {op!r}")

    return handle


class Synthesizer(Protocol):
    def say(self, text: str, voice_id: str, *, timeout_s: float = 30.0) -> Speech: ...


class TtsClient:
    """App-side handle to the voice worker."""

    def __init__(self, worker: Worker) -> None:
        self._worker = worker

    @classmethod
    def for_models(
        cls,
        models_dir: Path,
        catalog: VoiceCatalog,
        *,
        num_threads: int = 4,
        idle_timeout_s: float = 300.0,
    ) -> TtsClient:
        clips = {
            v.id: (str(v.clip.directory(models_dir) / v.clip.files[0].name), v.gain_db)
            for v in catalog.voices
        }
        config = {
            "model_dir": str(catalog.engine.directory(models_dir)),
            "clips": clips,
            "num_threads": num_threads,
        }
        worker = Worker(
            "tts", "evra.workers.tts:make_tts_handler", config, idle_timeout_s=idle_timeout_s
        )
        return cls(worker)

    def warm_up(self, timeout_s: float = 60.0) -> None:
        """Start the worker and load the model before there is anything to say."""
        self._worker.call("ping", None, timeout_s)

    def say(self, text: str, voice_id: str, *, timeout_s: float = 30.0) -> Speech:
        """`text` read aloud; no samples when nothing in it can be said."""
        words = spoken(text)
        if not words:
            return Speech(np.zeros(0, dtype=np.int16), VOICE_RATE)
        answer = self._worker.call("say", {"text": words, "voice_id": voice_id}, timeout_s)
        pcm = np.frombuffer(answer["pcm"], dtype="<i2").astype(np.int16)
        speech = Speech(pcm, answer["sample_rate"], answer["retries"])
        if speech.retries:  # logged here: the worker process has no log file
            seconds = round(len(pcm) / speech.sample_rate, 2)
            log.info("speech_retried", tries=speech.retries + 1, seconds=seconds)
        return speech

    def stop_if_idle(self) -> bool:
        return self._worker.stop_if_idle()

    def stop(self) -> None:
        self._worker.stop()
