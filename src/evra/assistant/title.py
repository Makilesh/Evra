"""Conversation titles (spec §5.3). A chat is called by its first question's own words at once.
After the first answer, one short call (A19) on the conversation as it is stored proposes a
better title, the way a meeting is named from its note (A8), so the next question reuses the
prompt Ollama has just read. Titles are content: logs carry counts and reasons, never a title."""

from __future__ import annotations

from collections.abc import Sequence

import structlog

from evra.assistant.compose import Turn, compose
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import JSON_SAMPLING, LlmProvider
from evra.notes.title import clean_generated_title

log = structlog.get_logger(__name__)

TITLE_CHARS = 60
TITLE_OUTPUT_TOKENS = 16  # A19 asks for six words at most
_ELLIPSIS = "…"


def first_title(question: str) -> str:
    """The question with its spacing collapsed, cut at TITLE_CHARS characters on a word, with
    "…" when cut. A first word longer than that is cut where it must be."""
    text = " ".join(question.split())
    if len(text) <= TITLE_CHARS:
        return text
    head = text[: TITLE_CHARS + 1]  # one more, to see whether the cut falls between two words
    space = head.rfind(" ")
    kept = head[:space] if space > 0 else text[:TITLE_CHARS]
    return kept + _ELLIPSIS


def propose_title(
    provider: LlmProvider,
    *,
    model: str,
    system: str,
    turns: Sequence[Turn],
    cancel: Cancel,
) -> str | None:
    """A19 as plain text on the conversation (`compose(system, turns, A19)`): thinking off,
    temperature 0, at most TITLE_OUTPUT_TOKENS. None for a reply cut off or not a usable title
    (`clean_generated_title`). LlmCancelled and other LlmErrors reach the caller."""
    task = load_part("a19_chat_title")
    messages = compose(system, turns, task.text).messages
    stream = provider.chat_stream(
        model,
        messages,
        sampling=JSON_SAMPLING,
        think=False,
        max_output_tokens=TITLE_OUTPUT_TOKENS,
        cancel=cancel,
    )
    written: list[str] = []
    cut = False
    try:
        for chunk in stream:
            written.append(chunk.text)
            cut = cut or chunk.truncated
    finally:
        close = getattr(stream, "close", None)  # a reader that quits early must free Ollama
        if close is not None:
            close()
    title = None if cut else clean_generated_title("".join(written))
    if title is None:
        log.info("chat_not_titled", reason="cut_off" if cut else "unusable")
    else:
        log.info("chat_titled", words=len(title.split()), prompt=task.version)
    return title
