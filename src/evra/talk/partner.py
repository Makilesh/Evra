"""The thinking partner (A27, Talk design §6.1): what it is told of the chat, and its reply to what
the owner just said, streamed for speaking. The text it writes is what Evra says. Logs carry
counts and seconds, never a word said."""

from __future__ import annotations

import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Final, Literal

import structlog

from evra.assistant.compose import NOT_HEARD, Turn, compose, newest_turns, summary_data, whole_turns
from evra.assistant.general import GENERAL_SAMPLING, general_user, source_lines
from evra.assistant.reply import Outcome
from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import LlmProvider
from evra.notes.context import as_data
from evra.store.chats import Message
from evra.talk.look import LOOKING as LOOKING_HERE
from evra.web.gather import Source
from evra.web.marker import LOOK, MARK, Opening

log = structlog.get_logger(__name__)

TALK_TOKENS: Final = 160
LOOKING: Final = "Let me look that up. "  # said before a search, and stored with the answer

_STRAY = "<channel|>"  # a token of Gemma's own that gets through now and then
# A27's line on the web, with Web answers on and off
_WEB_ON = (
    "You can search the web. When they ask for a fact that changes or that they would want checked"
    " (news, a forecast, a price or a rate, who holds a job now, a date, a figure), or they name a"
    f" link, your whole reply is {MARK}: you then get what was found. Never say that"
    " you can't check or don't have live data. Not for an opinion, an idea, advice, their own"
    " plans, a sum, or how something works."
)
_WEB_OFF = "You cannot search the web: when they need fresher facts than you have, say so."
# and in a talk in My meetings
_LOOK_ON = (
    "You can look things up in their meetings and documents. When they ask what was said,"
    " promised, decided or written there, or about a person or work you could only know from there,"
    f" your whole reply is {LOOK} and then the question in full, with names in place of she, it or"
    f" that, as in: {LOOK} What did Priya agree about the date? Never say what is in their meetings"
    " unless it is in this conversation already, and never say that you can't see them. Not for an"
    " opinion, an idea, advice, their plans as they tell you them, or what anyone could know."
)
# How the search went, after the sources in A27's last message
Found = Literal["found", "last", "nothing", "held_back", "no_search", "not_there"]
_FOUND: Final[dict[Found, str]] = {
    "found": (
        "(You searched the web for this: the sources are above. Answer from them in one or two"
        " short spoken sentences, with no source numbers, links or titles. If they do not"
        f" hold exactly what was asked, your whole reply is {MARK}, to search once more.)"
    ),
    "last": (
        "(You searched the web for this: the sources above are all there will be. Answer from them"
        " in one or two short spoken sentences, with no source numbers, links or titles. If they do"
        " not hold it, say so plainly, then what you know of it yourself, if anything. There is"
        f" no other search, so never reply with {MARK} now.)"
    ),
    "nothing": (
        "(You searched the web for this but could read nothing. Say so in a few words, then answer"
        " from what you know if you can.)"
    ),
    "held_back": (
        "(You did not search the web for this: the search would have held a name or a number from"
        " their meetings, and those never leave this PC. Say so in one sentence, and ask them to"
        " name what to search for.)"
    ),
    "not_there": (
        "(You looked, and their meetings and documents hold nothing on this. If it is about"
        " something only they could know, say that you couldn't find it. Otherwise answer from what"
        " you know, in one to three short spoken sentences.)"
    ),
    "no_search": "(There is nothing to search the web for here: answer from what you know.)",
}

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
    asked: bool = False  # for a web search or a lookup, in place of a reply
    question: str = ""  # the one to look up, in full
    looked: Outcome | None = None  # what My meetings gave, for the page
    web: dict[str, Any] | None = None  # what it was looked up with, for the page


def partner_turns(messages: Sequence[Message], after: int) -> list[Turn]:
    """What the partner reads of the chat after its `whole` summary's `upto` (`whole_turns`). An
    answer still being made is left out with its question: the caller gives that as `reply`'s
    `said`."""
    turns: list[Turn] = []
    for turn, _ in whole_turns(messages, after):
        said = turn.answer
        for begun in (LOOKING, LOOKING_HERE):  # which it would say again in place of asking
            said = said.removeprefix(begun.strip()).strip()
        turns.append(Turn(turn.question, said or NOT_HEARD))
    return turns


def partner_system(summary: str, *, web: bool = False, look: bool = False) -> str:
    """A27, filled: the system message every spoken reply shares, and, with no summary, the
    fold's (`fold`). It has no clock, so Ollama reuses it and the turns after it from one
    minute to the next."""
    able = _LOOK_ON if look else _WEB_ON if web else _WEB_OFF
    return load_part("a27_talk").render(name=APP_NAME, summary=summary_data(summary), web=able)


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


def _last_message(
    said: str,
    now: datetime,
    web: bool,
    look: bool,
    must_look: bool,
    sources: Sequence[Source],
    found: Found | None,
    in_full: str,
) -> str:
    """The clock, the owner's words as data on one line, and, when they plainly ask, the answer
    note as a paragraph of its own: nothing they say can stand as it. The note is only ever
    here: the chat and later replies have the words alone. Once searched for (`found`), the
    sources and how it went stand in the note's place."""
    message = general_user(as_data(" ".join(said.split())), now)
    if found is not None:
        return "\n".join([message, *source_lines(sources, in_full), "", _FOUND[found]])
    if must_look or asks_for_an_answer(said):
        note = "a27_talk_answer_web" if web else "a27_talk_answer"
        if look:
            note = "a27_talk_must_look" if must_look else "a27_talk_answer_look"
        message += "\n\n" + load_part(note).text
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
    web: bool = False,
    look: bool = False,
    must_look: bool = False,
    sources: Sequence[Source] = (),
    found: Found | None = None,
    in_full: str = "",
) -> PartnerResult:
    """Stream the reply to `said`, calling `on_delta(text)` for each piece of text. `summary` is
    the chat's `whole` one and `turns` those after it, of which the newest that fit go in
    (`newest_turns`): the caller folds old ones, a step at a time (`compose.due_fold`).
    A plain question gets a note to answer it and stop (`asks_for_an_answer`).
    With `web` the reply can be a wish to search (`asked`, with no text); `sources` and `found`
    are then given to a second call. With `look` (a talk in My meetings) it can ask for a lookup
    instead, with its `question`; `must_look` tells it to. LlmCancelled and other
    LlmErrors pass through."""
    messages = compose(
        partner_system(summary, web=web, look=look),
        newest_turns(turns),
        _last_message(said, now, web, look, must_look, sources, found, in_full),
    ).messages
    started = time.perf_counter()
    written: list[str] = []
    tokens_in = tokens_out = 0
    cut = False
    marks = web or look
    opening = Opening(LOOK, question=True) if look else Opening()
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
            written_text = chunk.text.replace(_STRAY, "")
            text = opening.feed(written_text) if marks else written_text
            if text:
                written.append(text)
                on_delta(text)
            if not look and (opening.asked or (opening.marked and found is None)):
                break  # shortcut: Ollama's token counts come at the end, so this call counts none
            cut = cut or chunk.truncated
            if chunk.done:
                tokens_in, tokens_out = chunk.tokens_in, chunk.tokens_out
        if marks and (held := opening.end()):
            written.append(held)
            on_delta(held)
    finally:
        close = getattr(stream, "close", None)  # a reader that quits early must free Ollama
        if close is not None:
            close()
    # the first reply may ask after some words of its own; a later one has sources to go by
    asked = opening.asked or (opening.marked and found is None)
    if web and found is None and not "".join(written).strip():
        asked = asked or asks_for_an_answer(said)  # Gemma wrote nothing, as it does now and then
    result = PartnerResult(
        "".join(written), tokens_in, tokens_out, time.perf_counter() - started, cut, asked,
        " ".join(opening.rest.split()).strip("`*] "),
    )  # fmt: skip
    log.info(
        "partner_replied",
        cut=result.cut,
        asked=result.asked,
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
        seconds=round(result.seconds, 2),
    )
    return result
