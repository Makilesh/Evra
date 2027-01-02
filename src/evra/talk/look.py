"""What Evra says of a lookup in the owner's meetings (Talk design §6.2). The lookup is a typed
question's own (`assistant.reply.run_reply`); here its outcome is put into spoken words: checked
points by A28, whose names and numbers are then checked against them, and all else by code. Logs
carry counts and codes, never a word said."""

from __future__ import annotations

import re
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Final

import structlog

from evra.assistant.compose import LIST_NOUNS, long_date
from evra.assistant.general import GENERAL_SAMPLING
from evra.assistant.lookup import names_and_numbers
from evra.assistant.reply import Outcome
from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import ChatMessage, LlmProvider
from evra.notes.context import as_data
from evra.notes.validate import claim_numbers
from evra.tasks.when import read_iso

log = structlog.get_logger(__name__)

LOOKING: Final = "Let me look. "  # said before a lookup, and stored with the answer
SAY_TOKENS: Final = 120
ROWS: Final = 3  # of a list, or of the choices of a question back
SHORT: Final = 160  # characters: one point this long is said as it is, which is quicker
POINTS: Final = 2  # spoken as they are, when A28's words don't hold
FAILED: Final = "Something went wrong while I looked. Ask me again in a moment."
UNCHECKED: Final = "I found something, but I couldn't check it, so I'd rather not say."
_DECLINED: Final = {
    "mood": "I don't judge moods or feelings. Ask me what was said instead.",
    "performance": "I don't rate how people perform. Ask me what was said instead.",
}
_ASKS: Final = {
    "who": "Who do you mean",
    "when": "Which days do you mean",
    "which_meeting": "Which meeting do you mean",
}
_WHEN: Final = {"this_week": "this week", "last_week": "last week", "this_month": "this month"}
_ASK_ON = "End with one short question, only if it moves their thinking on."
_NO_QUESTION = "They asked you for this: end with a statement. No question."
# The start of a reply that owns up to not knowing, in place of asking for the lookup
_OWNS_UP = re.compile(
    r"\s*(?:(?:sorry|hmm|well|honestly)\W+)?(?:but\s+)?i(?:['\u2019]m not sure|(?: am)? not sure"
    r"| (?:do not|don['\u2019]t|cannot|can['\u2019]t|can not)(?: actually| really)?"
    r" (?:know|have|see|find|recall|remember|tell|access))\b",
    re.IGNORECASE,
)
OWNS_UP_IN: Final = 40  # characters within which it shows
_I = re.compile(r"\bI['\u2019](?:m|ll|d|ve)\b")
_SENTENCE = re.compile(r"(?<=[.?!])\s+")
_ISO = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")


@dataclass(frozen=True)
class Said:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    seconds: float = 0.0


def owns_up(text: str) -> bool:
    return _OWNS_UP.match(text) is not None


def _joined(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} or {names[-1]}"


def _aloud(line: str) -> str:
    """A list's row without brackets, its dates in words."""
    plain = re.sub(r"\s*\(([^()]*)\)", r", \1", line)
    return _ISO.sub(lambda m: day_aloud(m.group()), plain).rstrip(" .")


def day_aloud(iso: str) -> str:
    day = read_iso(iso)
    return iso if day is None else long_date(day).rsplit(" ", 1)[0]  # without the year


def list_said(lists: Sequence[Mapping[str, Any]]) -> str:
    """How many, then the first rows."""
    parts: list[str] = []
    for entry in lists:
        count, what = int(entry.get("count") or 0), str(entry.get("what", ""))
        one, many = LIST_NOUNS.get(what, (what, what))
        kind = ("overdue " if entry.get("overdue") else "open ") if what == "promises" else ""
        noun = f"{kind}{one if count == 1 else many}"
        if count == 0:
            parts.append(f"I found no {noun}.")
            continue
        rows = [_aloud(str(line)) for line in list(entry.get("lines") or [])[:ROWS]]
        parts.append(f"I found {count} {noun}. " + " ".join(f"{row}." for row in rows if row))
        if count > len(rows):
            parts.append("The rest are in the chat.")
    return " ".join(parts)


def asked_back(answer: Mapping[str, Any]) -> str:
    names = [
        str(c.get("name") or c.get("title") or _WHEN.get(str(c.get("when")), ""))
        for c in answer.get("choices") or []
    ]
    names = [name for name in names if name][:ROWS]
    asks = _ASKS.get(str(answer.get("ask")), _ASKS["who"])
    return f"{asks}: {_joined(names)}?" if names else f"{asks}?"


def holds(spoken: str, points: Sequence[str], known: str, people: Sequence[str]) -> bool:
    """Whether every name and number said is in the points or in what the owner asked. A sentence's
    first word has a capital anyway, so it counts only when it names someone Evra knows."""
    source = "\n".join([*points, known])
    plain = _I.sub("I", spoken)
    inside, first = [], []
    for sentence in _SENTENCE.split(plain):
        head, _, rest = sentence.strip().partition(" ")
        first.append(head)
        inside.append(rest)
    knows = names_and_numbers(source)
    named = {word for person in people for word in names_and_numbers(person)}
    said = names_and_numbers("\n".join(inside)) | (names_and_numbers(" . ".join(first)) & named)
    return said <= knows and claim_numbers(spoken) <= claim_numbers(source)


def points_said(
    provider: LlmProvider,
    *,
    model: str,
    points: Sequence[str],
    question: str,
    plainly_asked: bool,
    people: Sequence[str],
    cancel: Cancel,
) -> Said:
    """The points in one or two spoken sentences; the first of them as they are when what the
    model wrote names anything they don't. One short point that answers a plain question is said
    as it is. LlmErrors pass through."""
    if plainly_asked and len(points) == 1 and len(points[0]) <= SHORT:
        return Said(f"{points[0].rstrip(' .')}.")
    found = "\n".join(f"- {as_data(point)}" for point in points)
    system = load_part("a28_talk_points").render(
        name=APP_NAME, question=_NO_QUESTION if plainly_asked else _ASK_ON
    )
    asked = f"<found>\n{found}\n</found>\n<asked>\n{as_data(question)}\n</asked>"
    written: list[str] = []
    tokens_in = tokens_out = 0
    cut, started = False, time.perf_counter()
    stream = provider.chat_stream(
        model,
        [ChatMessage("system", system), ChatMessage("user", asked)],
        sampling=GENERAL_SAMPLING,
        think=False,
        max_output_tokens=SAY_TOKENS,
        cancel=cancel,
    )
    try:
        for chunk in stream:
            written.append(chunk.text)
            cut = cut or chunk.truncated
            if chunk.done:
                tokens_in, tokens_out = chunk.tokens_in, chunk.tokens_out
    finally:
        close = getattr(stream, "close", None)  # a reader that quits early must free Ollama
        if close is not None:
            close()
    text = " ".join("".join(written).split())
    held = bool(text) and not cut and holds(text, points, question, people)
    log.info("talk_points_said", points=len(points), held=held)
    if not held:
        text = " ".join(f"{point.rstrip(' .')}." for point in points[:POINTS])
    return Said(text, tokens_in, tokens_out, time.perf_counter() - started)


def not_found(outcome: Outcome) -> str:
    places = "meetings or documents" if (outcome.coverage or {}).get("documents") else "meetings"
    return f"I couldn't find that in your {places}."


def by_code(outcome: Outcome) -> str | None:
    """What is said of an outcome that needs no model; None for checked points."""
    answer = outcome.answer or {}
    if outcome.state == "failed":
        return FAILED
    if outcome.state == "not_found":
        return not_found(outcome)
    if outcome.kind == "decline":
        return _DECLINED.get(outcome.reason or "", "I can't answer that.")
    if outcome.kind == "ask_back":
        return asked_back(answer)
    if outcome.kind == "list":
        return list_said(answer.get("lists") or [])
    return None if answer.get("points") else UNCHECKED
