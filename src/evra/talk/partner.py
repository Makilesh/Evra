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

from evra.assistant.compose import Turn, compose, newest_turns, summary_data, whole_turns
from evra.assistant.general import GENERAL_SAMPLING, general_user
from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import LlmProvider
from evra.notes.context import as_data
from evra.store.chats import Message

log = structlog.get_logger(__name__)

TALK_TOKENS: Final = 160


@dataclass(frozen=True)
class PartnerResult:
    text: str
    tokens_in: int
    tokens_out: int
    seconds: float
    cut: bool  # ended at TALK_TOKENS, mid-reply; not the message state `cut` (the owner did that)


def partner_turns(messages: Sequence[Message], after: int) -> list[Turn]:
    """What the partner reads of the chat after its `whole` summary's `upto` (`whole_turns`). An
    answer still being made is left out with its question: the caller gives that as `reply`'s
    `said`."""
    return [turn for turn, _ in whole_turns(messages, after)]


def partner_system(summary: str) -> str:
    """A27, filled: the system message every spoken reply shares, and, with no summary, the
    fold's (`fold`). It has no clock, so Ollama reuses it and the turns after it from one
    minute to the next."""
    return load_part("a27_talk").render(name=APP_NAME, summary=summary_data(summary))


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
    """Stream the reply to `said`, calling `on_delta(text)` for each piece of text. `summary` is
    the chat's `whole` one and `turns` those after it, of which the newest that fit go in
    (`newest_turns`): the caller folds old ones, a step at a time (`compose.due_fold`).
    LlmCancelled and other LlmErrors pass through."""
    messages = compose(
        partner_system(summary), newest_turns(turns), general_user(as_data(said), now)
    ).messages
    started = time.perf_counter()
    written: list[str] = []
    tokens_in = tokens_out = 0
    cut = False
    stream = provider.chat_stream(
        model,
        messages,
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
