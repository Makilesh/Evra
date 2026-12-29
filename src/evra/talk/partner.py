"""The thinking partner (A27, Talk design §6.1): what it is told of the chat, and its reply to what
the owner just said, streamed for speaking. The text it writes is what Evra says. Logs carry
counts and seconds, never a word said."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Final

import structlog

from evra.assistant.compose import (
    NOT_HEARD,
    Turn,
    answer_text,
    answered_questions,
    compose,
    long_date,
)
from evra.assistant.general import GENERAL_SAMPLING
from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import LlmProvider
from evra.notes.context import as_data
from evra.store.chats import Message

log = structlog.get_logger(__name__)

TALK_TOKENS: Final = 160
_UNFINISHED: Final = ("asking", "streaming")
_NOT_HEARD_STATES: Final = ("skipped", "failed", "stopped")


@dataclass(frozen=True)
class PartnerResult:
    text: str
    tokens_in: int
    tokens_out: int
    seconds: float
    cut: bool  # ended at TALK_TOKENS, mid-reply; not the message state `cut` (the owner did that)


def partner_turns(messages: Sequence[Message], after: int) -> list[Turn]:
    """The whole conversation after position `after`, both modes: each question with what was
    answered, a `cut` answer as the part heard. One skipped, failed or stopped, or with no words
    (removed, nothing found), keeps the owner's words with NOT_HEARD. An answer still being made
    is left out with its question: the caller gives that as `reply`'s `said`."""
    turns: list[Turn] = []
    for question, final in answered_questions(messages, after):
        if final.state in _UNFINISHED:
            continue
        heard = "" if final.state in _NOT_HEARD_STATES else answer_text(final).strip()
        turns.append(Turn(question.text, heard or NOT_HEARD))
    return turns


def reply(
    provider: LlmProvider,
    *,
    model: str,
    summary: str,
    turns: Sequence[Turn],
    said: str,
    now: datetime,
    on_delta: Callable[[str], None],
    cancel: Cancel,
) -> PartnerResult:
    """Stream the reply to `said`, calling `on_delta(text)` for each piece of text. The turns go
    in as given: the caller folds old ones (`compose.needs_fold`), as a typed answer's does.
    LlmCancelled and other LlmErrors pass through."""
    system = load_part("a27_talk").render(
        name=APP_NAME,
        now=f"{long_date(now.date())}, {now:%H:%M}",
        summary=as_data(summary) if summary.strip() else "(none)",
    )
    started = time.perf_counter()
    written: list[str] = []
    tokens_in = tokens_out = 0
    cut = False
    stream = provider.chat_stream(
        model,
        compose(system, turns, as_data(said)).messages,
        sampling=GENERAL_SAMPLING,
        think=False,
        max_output_tokens=TALK_TOKENS,
        cancel=cancel,
    )
    try:
        for chunk in stream:
            if chunk.text:
                written.append(chunk.text)
                on_delta(chunk.text)
            cut = cut or chunk.truncated
            if chunk.done:
                tokens_in, tokens_out = chunk.tokens_in, chunk.tokens_out
    finally:
        close = getattr(stream, "close", None)  # a reader that quits early must free Ollama
        if close is not None:
            close()
    result = PartnerResult(
        "".join(written), tokens_in, tokens_out, time.perf_counter() - started, cut
    )
    log.info(
        "partner_replied",
        cut=result.cut,
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
        seconds=round(result.seconds, 2),
    )
    return result
