"""After the downloads: check that each part runs on this PC, and how fast notes will be.

- speech: the speech worker starts and loads Parakeet (this catches a library that will not
  load, such as another program's onnxruntime.dll found first);
- search: the embedding model turns two short texts into vectors;
- notes: the note model loads at the profile's context and answers a tiny request; how much of
  it Ollama put in graphics memory says how fast a note will be.

The first load is the slow one: Ollama finds the GPUs (up to 90 s while Windows Defender scans
its libraries) and the CUDA 13 libraries are compiled for the card once. Nothing here sends
meeting text anywhere: the requests are fixed sentences.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import structlog

from evra.llm.provider import ChatMessage, LlmError, LlmProvider
from evra.workers.asr import AsrClient

log = structlog.get_logger(__name__)

Place = Literal["gpu", "partial", "cpu"]
FULLY_ON_GPU = 0.99  # Ollama's own "100% GPU"
READY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"ready": {"type": "boolean"}},
    "required": ["ready"],
}
READY_PROMPT = 'This is a check that you run. Reply with the JSON {"ready": true}.'


@dataclass(frozen=True)
class NoteCheck:
    ok: bool
    place: Place | None  # where the model runs: fully on the GPU, partly, or on the processor
    gpu_share: float | None
    load_s: float
    answer_s: float
    tokens_per_s: float  # how fast it wrote the reply: a rough guide, the reply is short

    def to_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "place": self.place,
            "gpu_share": self.gpu_share,
            "load_s": round(self.load_s, 1),
            "answer_s": round(self.answer_s, 1),
            "tokens_per_s": round(self.tokens_per_s, 1),
        }


def check_speech(
    models_dir: Path,
    *,
    asr_factory: Callable[[Path], AsrClient] = AsrClient.for_models,
    timeout_s: float = 180.0,
) -> bool:
    asr = asr_factory(models_dir)
    try:
        asr.warm_up(timeout_s=timeout_s)
    except Exception as exc:  # the worker did not start, or the model did not load
        log.warning("setup_speech_check_failed", error=type(exc).__name__)
        return False
    finally:
        asr.stop()
    return True


def check_embedding(provider: LlmProvider, model: str) -> bool:
    try:
        vectors = provider.embed(model, ["A check of the search model.", "Another sentence."])
    except LlmError as exc:
        log.warning("setup_embedding_check_failed", error=type(exc).__name__)
        return False
    return len(vectors) == 2 and bool(vectors[0])


def check_notes(
    provider: LlmProvider, model: str, *, clock: Callable[[], float] = time.monotonic
) -> NoteCheck:
    started = clock()
    try:
        provider.load(model)
        loaded = clock()
        share = provider.gpu_share(model)
        result = provider.chat_json(
            model, [ChatMessage("user", READY_PROMPT)], READY_SCHEMA, max_output_tokens=64
        )
    except LlmError as exc:
        log.warning("setup_note_check_failed", error=type(exc).__name__)
        return NoteCheck(False, None, None, clock() - started, 0.0, 0.0)
    answered = clock()
    try:
        ok = json.loads(result.content).get("ready") is True
    except (ValueError, AttributeError):
        ok = False
    place: Place | None = None
    if share is not None:
        place = "gpu" if share >= FULLY_ON_GPU else "partial" if share > 0 else "cpu"
    speed = result.tokens_out / result.seconds if result.seconds > 0 else 0.0
    log.info(
        "setup_note_checked",
        ok=ok,
        place=place,
        gpu_share=share,
        load_s=round(loaded - started, 1),
        tokens_per_s=round(speed, 1),
    )
    return NoteCheck(ok, place, share, loaded - started, answered - loaded, speed)
