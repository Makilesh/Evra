"""The tasks in what the owner said (A30, chat tasks design §5): one schema-constrained call, then
code's checks. The form comes from any local model, so `checked` is the trust boundary: it never
raises, and keeps a task only when it rests on the owner's own words. Times stay words here
(`tasks.when` reads them). Logs carry counts and seconds, never text."""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any, Final, Literal

import structlog

from evra.assistant.compose import Turn
from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import ChatMessage, ChatResult, LlmProvider
from evra.notes.context import as_data
from evra.notes.validate import shared_words

log = structlog.get_logger(__name__)

OUTPUT_TOKENS: Final = 400
MOST: Final = 3
BEFORE_CHARS: Final = 1500  # of Evra's last answer, its end: a suggestion is made last
_SAME: Final = 0.85

Action = Literal["add", "change", "remove"]

_FIELDS: dict[str, Any] = {
    "said": {"type": "string"},  # first: a task is written from the words it rests on
    "action": {"type": "string", "enum": ["add", "change", "remove"]},
    "number": {"type": "integer"},
    "who": {"type": "string"},
    "for_whom": {"type": "string"},
    "task": {"type": "string"},
    "due": {"type": "string"},
    "remind": {"type": "string"},
}
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "tasks": {
            "type": "array",
            "maxItems": MOST,
            "items": {"type": "object", "properties": _FIELDS, "required": list(_FIELDS)},
        }
    },
    "required": ["tasks"],
}

_REMIND = re.compile(
    r"(?<!don't )(?<!do not )(?<!need to )\b"
    r"(?:remind me(?! (?:how|what|who|why|where|which)\b)|(?:set|give|send) me (?:a|the) reminder"
    r"|(?:set|add) a reminder"
    r"|(?:don't|do not) let me forget)\b",
    re.IGNORECASE,
)
_YES = re.compile(
    r"^\W*(?:(?:oh|ok|okay|right|well|and)\W+)*(?:yes|yeah|yep|yup|sure|ok|okay|alright|agreed|deal"
    r"|absolutely|definitely|of course|will do|i will|i'll do (?:that|it|so)|let's do (?:that|it)"
    r"|do (?:that|it)|good idea|great idea|sounds good|perfect)\b",
    re.IGNORECASE,
)
_REMINDER = re.compile(r"\b(?:reminders?|remind(?:ing)? me)\b", re.IGNORECASE)
_UNSURE = re.compile(
    r"\b(?:maybe|perhaps|might|possibly|not sure|unsure|i wonder|think about it|one day|some ?day"
    r"|i wish|if i|what if|should i|shall i)\b",
    re.IGNORECASE,
)
_TO_EVRA = re.compile(r"\b(?:can|could|will|would) you\b", re.IGNORECASE)
_OWNER = frozenset({"", "you", "me", "i", "myself", "owner", "the owner", "we", "us"})


@dataclass(frozen=True)
class Found:
    action: Action
    of: int | None  # the saved task it changes or removes, by its place
    who: str | None  # None: the owner
    for_whom: str | None
    task: str
    said: str
    due: str
    remind: str
    asked: bool = False  # "remind me": the owner wants a reminder, and is asked for a time


def asks_to_be_reminded(message: str) -> bool:
    return _REMIND.search(message.replace("\u2019", "'")) is not None


def names_reminder(said: str) -> bool:
    """Whether the words are about a reminder, not the task itself: "forget that reminder"."""
    return _REMINDER.search(said) is not None


def says_yes(message: str) -> bool:
    """A clear yes, with nothing unsure in it."""
    plain = message.replace("\u2019", "'")
    return _YES.match(plain) is not None and _UNSURE.search(plain) is None


def is_unsure(said: str) -> bool:
    return _UNSURE.search(said.replace("\u2019", "'")) is not None


def _flat(text: str) -> str:
    return " ".join(re.findall(r"[\w:']+", text.replace("\u2019", "'").casefold()))


def _within(words: str, text: str) -> bool:
    return f" {_flat(words)} " in f" {_flat(text)} "


def _text(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _heard(name: str, heard: str) -> bool:
    return _within(name, re.sub(r"['\u2019]s\b", "", heard))  # "Arjun's sending me..."


def _named(name: str, heard: str) -> str | None:
    """Someone else's name, when it was really said; None for the owner."""
    return None if name.casefold() in _OWNER or not _heard(name, heard) else name


def _one(
    raw: Mapping[str, Any], message: str, before: str, heard: str, saved: Sequence[str]
) -> Found | None:
    said, task, action = _text(raw.get("said")), _text(raw.get("task")), raw.get("action")
    if not said or not _within(said, message):
        return None
    number = raw.get("number")
    of = number - 1 if type(number) is int and 1 <= number <= len(saved) else None
    if action == "change" and len(saved) == 1:
        of = 0  # "make that 4" gave the number 4
    who = _text(raw.get("who"))
    if who.casefold() not in _OWNER and not _heard(who, heard):
        return None  # a person nobody named
    yes, asked = says_yes(message), asks_to_be_reminded(message)
    times = f"{message}\n{before}" if yes else message

    def copied(key: str) -> str:
        words = _text(raw.get(key))
        return words if words and _within(words, times) else ""

    due, remind = copied("due"), copied("remind") if asked or action == "change" else ""
    if action in ("change", "remove"):
        question = _asks(said, message) and not _TO_EVRA.search(message)
        if of is None or (not asked and (question or _UNSURE.search(said))):
            return None
        if not shared_words(task, times):
            task = ""  # it keeps its words
        return Found(action, of, None, None, task, said, due, remind, asked)
    if action != "add" or not task:
        return None
    if not asked and (_UNSURE.search(said) or _asks(said, message)):
        return None
    if not shared_words(task, times):
        return None  # made up, or Evra's own idea without a yes
    for n, text in enumerate(saved):
        if SequenceMatcher(None, task.casefold(), text.casefold()).ratio() >= _SAME:
            # said before: nothing new, unless it is now to be reminded of
            return Found("change", n, None, None, "", said, due, remind, True) if asked else None
    for_whom = _named(_text(raw.get("for_whom")), heard)
    return Found("add", None, _named(who, heard), for_whom, task, said, due, remind, asked)


def _only_those_asked_for(kept: Sequence[Found], message: str) -> list[Found]:
    """ "I'll send the draft. Remind me to feed the cat.": only the cat's reminder was asked for.
    With a request that belongs to none of them ("Call the bank. Remind me at 3."), all."""
    sentences = [s for s in _sentences(message) if asks_to_be_reminded(s)]
    own = [f for f in kept if asks_to_be_reminded(f.said)] or [
        f for f in kept if any(_within(f.said, s) for s in sentences)
    ]
    return [
        f if not own or f in own or f.remind else dataclasses.replace(f, asked=False) for f in kept
    ]


def _sentences(message: str) -> list[str]:
    return re.split(r"(?<=[.?!])\s+", message)


def _asks(said: str, message: str) -> bool:
    """Whether the sentence it rests on is a question."""
    return any(s.rstrip().endswith("?") and _within(said, s) for s in _sentences(message))


def checked(
    raw: Mapping[str, Any], message: str, before: Turn | None, saved: Sequence[str]
) -> tuple[Found, ...]:
    """The form's tasks that rest on the owner's own words. Never raises."""
    suggested = before.answer if before else ""
    heard = "\n".join([message, suggested, before.question if before else "", *saved])
    try:
        rows = raw.get("tasks")
        kept = [
            _one(row, message, suggested, heard, saved)
            for row in (rows if isinstance(rows, list) else [])[:MOST]
            if isinstance(row, Mapping)
        ]
    except Exception:  # a hostile form must still give no task
        log.warning("tasks_unreadable")
        return ()
    return tuple(_only_those_asked_for([f for f in kept if f is not None], message))


def _asked(message: str, before: Turn | None, saved: Sequence[str]) -> str:
    parts: list[str] = []
    if before is not None:
        told = f"Owner: {as_data(before.question)}\n{APP_NAME}: "
        told += as_data(before.answer[-BEFORE_CHARS:])
        parts.append(f"<before>\n{told}\n</before>")
    if saved:
        rows = "\n".join(f"{n}. {as_data(task)}" for n, task in enumerate(saved, start=1))
        parts.append(f"<saved>\n{rows}\n</saved>")
    parts.append(f"<message>\n{as_data(message)}\n</message>")
    return "\n".join(parts)


def find_tasks(
    provider: LlmProvider,
    *,
    model: str,
    message: str,
    before: Turn | None = None,
    saved: Sequence[str] = (),
    cancel: Cancel,
) -> tuple[tuple[Found, ...], ChatResult]:
    """A30 on the owner's `message`, with the turn `before` it and the texts of the chat's last
    `saved` tasks."""
    result = provider.chat_json(
        model,
        [
            ChatMessage("system", load_part("a30_tasks").render(name=APP_NAME)),
            ChatMessage("user", _asked(message, before, saved)),
        ],
        SCHEMA,
        max_output_tokens=OUTPUT_TOKENS,
        cancel=cancel,
    )
    try:
        data = json.loads(result.content)
    except (ValueError, RecursionError):
        data = None
    found = checked(data, message, before, saved) if isinstance(data, Mapping) else ()
    log.info("tasks_found", count=len(found), seconds=round(result.seconds, 2))
    return found, result
