"""General mode (A16), spec §5.4: the owner's question answered by the local model from its own
knowledge, streamed as it is written. It reads no meeting, runs no search and takes no database
connection. Stop keeps what was written. Logs carry the state, counts and seconds, never the
question or the answer."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import structlog

from evra.assistant.compose import ANSWER_TOKENS, Turn, compose, long_date
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import GEMMA_SAMPLING, LlmCancelled, LlmProvider, Sampling

log = structlog.get_logger(__name__)

Steer = Literal["again", "shorter", "longer"]
STEER_LINES: Mapping[Steer, str] = {
    "again": "",
    "shorter": "Answer again, shorter.",
    "longer": "Answer again, with more detail.",
}
GENERAL_SAMPLING: Sampling = GEMMA_SAMPLING  # spike Q4: no reload, so no JSON sampling needed
GENERAL_OUTPUT_TOKENS = ANSWER_TOKENS  # spike Q3: Stop frees Ollama, so the full room stays
MEETING_WORDS = (
    "promise",
    "promises",
    "promised",
    "decide",
    "decided",
    "decision",
    "decisions",
    "meeting",
    "meetings",
    "last week",
    "1:1",
)


@dataclass(frozen=True)
class GeneralResult:
    text: str
    state: Literal["answered", "stopped"]
    tokens_in: int
    tokens_out: int
    cached_tokens: int
    seconds: float
    load_seconds: float
    prompt_version: str
    cut: bool = False  # ended at GENERAL_OUTPUT_TOKENS, mid-answer


def general_user(question: str, now: datetime, steer: Steer | None = None) -> str:
    """The last message: today and the time, the steer line if any, then the question as typed
    (General's own question is the one thing that is not passed through `as_data`)."""
    lines = [f"Now: {long_date(now.date())}, {now:%H:%M}."]
    line = STEER_LINES[steer] if steer else ""
    if line:
        lines.append(line)
    lines.append(question)
    return "\n".join(lines)


def answer_general(
    provider: LlmProvider,
    *,
    model: str,
    system: str,
    turns: Sequence[Turn],
    question: str,
    now: datetime,
    on_delta: Callable[[str, str], None],
    cancel: Cancel,
    steer: Steer | None = None,
) -> GeneralResult:
    """Stream the answer, calling `on_delta(text, thinking)` for each chunk that carries any. A
    stop gives the text so far (state "stopped", zero counts); an answer cut at its length limit
    is `cut`. Other LlmErrors propagate."""
    version = load_part("a16_general").version
    messages = compose(system, turns, general_user(question, now, steer)).messages
    started = time.perf_counter()
    written: list[str] = []
    done = None
    cut = False
    stream = provider.chat_stream(
        model,
        messages,
        sampling=GENERAL_SAMPLING,
        think=False,
        max_output_tokens=GENERAL_OUTPUT_TOKENS,
        cancel=cancel,
    )
    try:
        for chunk in stream:
            if chunk.text or chunk.thinking:
                written.append(chunk.text)
                on_delta(chunk.text, chunk.thinking)
            cut = cut or chunk.truncated
            if chunk.done:
                done = chunk
    except LlmCancelled:
        done = None
        state: Literal["answered", "stopped"] = "stopped"
    else:
        state = "answered"
    finally:
        close = getattr(stream, "close", None)  # a reader that quits early must free Ollama
        if close is not None:
            close()
    seconds = time.perf_counter() - started
    result = GeneralResult(
        text="".join(written),
        state=state,
        tokens_in=done.tokens_in if done else 0,
        tokens_out=done.tokens_out if done else 0,
        cached_tokens=done.cached_tokens if done else 0,
        seconds=seconds,
        load_seconds=done.load_seconds if done else 0.0,
        prompt_version=version,
        cut=cut and state == "answered",
    )
    log.info(
        "general_answered",
        state=result.state,
        cut=result.cut,
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
        cached_tokens=result.cached_tokens,
        seconds=round(seconds, 2),
    )
    return result


def _whole(phrase: str) -> re.Pattern[str]:
    return re.compile(rf"(?<!\w){re.escape(phrase)}(?!\w)", re.IGNORECASE)


def sounds_like_meetings(question: str, labels: Sequence[str]) -> bool:
    """Whether the question seems to be about the owner's own meetings or people: a whole word of
    a known label's name, or one of MEETING_WORDS as a whole phrase, ignoring case."""
    names = {word for label in labels for word in label.split() if word}
    return any(_whole(p).search(question) for p in (*names, *MEETING_WORDS))
