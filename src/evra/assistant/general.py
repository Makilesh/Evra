"""General mode (A16, or A23 with sources), spec §5.4: the owner's question answered by the local
model from its own knowledge, or from numbered web sources its caller looked up (it fetches
nothing itself), streamed as it is written. It reads no meeting and takes no database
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
from evra.notes.context import as_data
from evra.web.gather import Source
from evra.web.marker import Opening

log = structlog.get_logger(__name__)

Steer = Literal["again", "shorter", "longer"]
STEER_LINES: Mapping[Steer, str] = {
    "again": "",
    "shorter": "Answer again, shorter.",
    "longer": "Answer again, with more detail.",
}
GENERAL_SAMPLING: Sampling = GEMMA_SAMPLING  # spike Q4: no reload, so no JSON sampling needed
GENERAL_OUTPUT_TOKENS = ANSWER_TOKENS  # spike Q3: Stop frees Ollama, so the full room stays
SOURCE_TITLE_CHARS = 200  # titles are not word-capped upstream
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
    asked: bool = False  # for another search, in place of an answer (A23)


NO_MORE_SEARCHES = (
    "(These are all the sources there will be. Answer from them. Say plainly what they do not hold,"
    " then give what you know of it yourself, marked as possibly out of date.)"
)


def source_lines(sources: Sequence[Source], in_full: str) -> list[str]:
    """The question `in_full`, as it was searched for, then each source as `<source n title
    site>` with its text, all through `as_data`."""
    lines = [f"(Asked in full: {as_data(in_full)})"] if in_full else []
    for source in sources:
        title = as_data(source.title[:SOURCE_TITLE_CHARS]).replace('"', "'")
        site = as_data(source.site).replace('"', "'")
        lines.append(f'<source n="{source.n}" title="{title}" site="{site}">')
        lines.append(as_data(source.text))
        lines.append("</source>")
    return lines


def general_user(
    question: str,
    now: datetime,
    steer: Steer | None = None,
    sources: Sequence[Source] = (),
    in_full: str = "",
) -> str:
    """The last message: today and the time, the steer line if any, then the question as typed
    (General's own question is the one thing that is not passed through `as_data`), then the
    sources."""
    lines = [f"Now: {long_date(now.date())}, {now:%H:%M}."]
    line = STEER_LINES[steer] if steer else ""
    if line:
        lines.append(line)
    lines.append(question)
    return "\n".join([*lines, *(source_lines(sources, in_full) if sources else ())])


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
    sources: Sequence[Source] = (),
    web_on: bool = False,
    may_search: bool = False,
    in_full: str = "",
) -> GeneralResult:
    """Stream the answer, calling `on_delta(text, thinking)` for each chunk that carries any. A
    stop gives the text so far (state "stopped", zero counts); an answer cut at its length limit
    is `cut`. Other LlmErrors propagate. `sources` (numbered, looked up by the caller) go in the
    last message; the caller then passes A23's `general_web_system` (or, with `web_on` and no
    sources, A24's `general_no_lookup_system`). With `sources` and no answer in them the model may
    ask for another search instead (`asked`, with no text), unless told it is the last
    (not `may_search`)."""
    part = "a23_general_web" if sources else "a24_general_no_lookup" if web_on else "a16_general"
    version = load_part(part).version
    last = general_user(question, now, steer, sources, in_full)
    if sources and not may_search:
        last += "\n" + NO_MORE_SEARCHES
    messages = compose(system, turns, last).messages
    opening = Opening()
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
            text = opening.feed(chunk.text) if sources else chunk.text
            if opening.asked:
                break
            if text or chunk.thinking:
                written.append(text)
                on_delta(text, chunk.thinking)
            cut = cut or chunk.truncated
            if chunk.done:
                done = chunk
    except LlmCancelled:
        done = None
        state: Literal["answered", "stopped"] = "stopped"
    else:
        state = "answered"
        if sources and (held := opening.end()):
            written.append(held)
            on_delta(held, "")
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
        asked=opening.asked and state == "answered",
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
