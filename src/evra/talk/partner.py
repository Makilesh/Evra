"""The thinking partner (A27, Talk design §6.1): what it is told of the chat, and its reply to what
the owner just said, streamed for speaking. The text it writes is what Evra says. Logs carry
counts and seconds, never a word said."""

from __future__ import annotations

import re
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

# What tells a plain question or request from thinking aloud (`asks_for_an_answer`). The words come
# from a recogniser, so a question may have no "?" and is then told by its word order: "how does
# it", but not "how it does".
_LEAD = (
    rf"(?:(?:okay|ok|so|well|right|alright|yes|yeah|no|oh|um|uh|hmm|hey|{re.escape(APP_NAME)}"
    r"|and|but|or|then|now|anyway|actually|honestly|please|just"
    r"|(?:could|can|would|will) you|i(?: want|'d like) you to)\b[\s,.]*)*"
)
_BE_DO = r"(?:is|are|do|does|did|can|could|should|would|will)"
_REQUEST = (
    r"(?:(?:give|tell) (?:me|us)|give an example|explain|remind|sum up|summari[sz]e|send|set"
    r"|put(?! off)|add|write|draft|name|list|pick|choose|suggest|recommend|define|translate"
    r"|find|check)"
)
_QUESTION = (
    rf"(?:(?:what|who|when|where|why|how)(?:'s(?! more)|'re| {_BE_DO})"
    rf"|which (?:one|{_BE_DO})(?! why)"
    rf"|how (?:much|many|long|far|often|old|big) {_BE_DO}"
    r"|(?:is|are|does|will|would|can|could) (?:it|this|that|there|the|he|she|they|you)"
    r"|(?:do|did) (?:you|they|we|i))"
)
_SAID_TOO = (
    r"(?!(?:and |but )?(?:so|now) (?:is|are|do|does|did|can|could|would|will)\b)"  # "so is she"
)
_ASKS = re.compile(rf"{_SAID_TOO}{_LEAD}(?:{_REQUEST}|{_QUESTION})(?![\w'-])", re.IGNORECASE)
_THINKS = re.compile(
    rf"{_LEAD}(?:what if|(?:should|shall) (?:i|we)|am i|are we|(?:would|will) i"
    r"|why (?:am|do|don't|can't) i|do i (?:really|even)|maybe|perhaps|i wonder"
    r"|i(?:'m| am) not sure|i don't know)\b"
    r"|.*\b(?:ask me|you know\?|help me (?:think|decide|work|figure))",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"(?<=[.?!])\s+")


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


def asks_for_an_answer(said: str) -> bool:
    """Whether the owner plainly asks for something in one of their last two sentences. False when
    the last one is thinking aloud in a question's shape ("Should I...?", "What if...?"), for a
    plan ("Do that."), and when unsure: a question back is then the partner's job."""
    sentences = _SENTENCE_END.split(said.replace("\u2019", "'").strip())[-2:]
    if _THINKS.match(sentences[-1]):
        return False
    return any(
        not _THINKS.match(sentence) and (sentence.endswith("?") or bool(_ASKS.match(sentence)))
        for sentence in sentences
    )


def _last_message(said: str, now: datetime) -> str:
    """The clock, the owner's words as data on one line, and, when they plainly ask, the answer
    note as a paragraph of its own: nothing they say can stand as it. The note is only ever
    here: the chat and later replies have the words alone."""
    message = general_user(as_data(" ".join(said.split())), now)
    if asks_for_an_answer(said):
        message += "\n\n" + load_part("a27_talk_answer").text
    return message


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
    A plain question gets a note to answer it and stop (`asks_for_an_answer`).
    LlmCancelled and other LlmErrors pass through."""
    messages = compose(
        partner_system(summary), newest_turns(turns), _last_message(said, now)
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
