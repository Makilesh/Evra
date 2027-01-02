"""The one place every assistant call composes its prompt (spec §5.1, §5.4): the system block, the
earlier turns, then the message that changes. Only the last message differs between two questions
on the same turns, so Ollama reuses the prefix it has already read. Also the context budget (S20):
which old turns fold into the chat's summary, and the fold call (A21). Logs nothing."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import JSON_SAMPLING, ChatMessage, LlmProvider
from evra.notes.context import CHARS_PER_TOKEN, as_data, estimate_tokens
from evra.store.chats import ChatMode, Message, Summary, SummaryKind

SYSTEM_TOKENS = 1000
INSTRUCTIONS_TOKENS = 500
SUMMARY_TOKENS = 800
RECENT_MIN_TOKENS = 2000
RECENT_MAX_TOKENS = 3000
FOLD_TOKENS = 8000  # the turns one fold takes in, well inside the context (32,768)
CARRIED_TOKENS = 5000  # the most of a summary a prompt holds, and what "Continue" carries
TURNS_TOKENS = 6000  # the most earlier turns an answer reads; past it the oldest are left out,
TURNS_STEP_TOKENS = 3000  # this much at a time, so two prompts in a row begin the same
EVIDENCE_TOKENS = 10_000
ANSWER_TOKENS = 2000
METER_FROM = 0.75

_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_MONTHS = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
)  # fmt: skip
_DASH = "\u2013"
_KEPT_STATES = ("answered", "unchecked")
# what `whole_turns` gives for an answer with no words to read
NOT_HEARD = "(no answer was heard)"  # only ever put in a prompt, never stored or shown
NOT_FOUND = "(nothing was found in the meetings)"
REMOVED = "(that answer was removed)"
_UNFINISHED = ("asking", "streaming")
_UNHEARD_STATES = ("skipped", "failed", "stopped")
LIST_NOUNS = {
    "promises": ("promise", "promises"),
    "decisions": ("decision", "decisions"),
    "open_questions": ("open question", "open questions"),
    "meetings": ("meeting", "meetings"),
}
_ASK_WORDS = {
    "who": "who it is about",
    "when": "which dates",
    "which_meeting": "which meeting",
}
_DECLINE_WORDS = {
    "mood": "it does not judge moods or feelings",
    "performance": "it does not rate how people perform",
}


@dataclass(frozen=True)
class Turn:
    question: str
    answer: str  # a final answer only (spec §5.1), or NOT_HEARD, NOT_FOUND, REMOVED


@dataclass(frozen=True)
class Due:
    """One step of a fold: the turns to fold now and the position the new summary then runs to
    (`Summary.upto`). `more`: turns that are due already are left for another step."""

    turns: list[Turn]
    upto: int
    more: bool


@dataclass(frozen=True)
class Composed:
    messages: list[ChatMessage]
    tokens: int


def long_date(day: date) -> str:
    """ "Friday 27 November 2026", whatever the PC's locale."""
    return f"{_WEEKDAYS[day.weekday()]} {day.day} {_MONTHS[day.month - 1]} {day.year}"


def newest_text(text: str, room: int) -> str:
    """`text`, or its end when it is over `room` tokens."""
    if estimate_tokens(text) <= room:
        return text
    return text[-int(room * CHARS_PER_TOKEN) :]


def summary_data(summary: str) -> str:
    """A chat's summary as every prompt holds it: inert, at most CARRIED_TOKENS, or "(none)"."""
    return as_data(newest_text(summary, CARRIED_TOKENS)) if summary.strip() else "(none)"


def general_system(*, today: date, instructions: Sequence[str] = (), summary: str = "") -> str:
    """A16, filled: the system message every General call shares."""
    told = "\n".join(as_data(i) for i in instructions if i.strip())
    return load_part("a16_general").render(
        name=APP_NAME,
        today=long_date(today),
        instructions=told or "(none)",
        summary=summary_data(summary),
    )


_NOT_LOOKED_UP = "No web lookup was made for this question, so answer from your own knowledge."
_READ_NOTHING = (
    "You tried to look this up on the web but could read nothing; the window shows the reason"
    " under your answer, so do not repeat it. Start with one short sentence of your own, such as"
    ' "I couldn\'t read that.", then answer from your own knowledge if you can.'
)
_HELD_BACK = (
    "No web lookup was made: the search would have held a name or a number that is only in the"
    " owner's meetings, and those never leave this PC. Say so in one short sentence, tell the owner"
    " to name what to search for, then answer from your own knowledge if you can."
)


def general_no_lookup_system(
    *, today: date, summary: str = "", tried: bool = False, held_back: bool = False
) -> str:
    """A24, filled: General's system message when Web answers is on but there is no source:
    nothing was looked up (`held_back`: for what the search held), or (`tried`) it read nothing."""
    return load_part("a24_general_no_lookup").render(
        name=APP_NAME,
        lookup=_READ_NOTHING if tried else _HELD_BACK if held_back else _NOT_LOOKED_UP,
        today=long_date(today),
        instructions="(none)",
        summary=summary_data(summary),
    )


def general_web_system(*, today: date, summary: str = "") -> str:
    """A23, filled: General's system message when sources were looked up."""
    return load_part("a23_general_web").render(
        name=APP_NAME,
        today=long_date(today),
        instructions="(none)",
        summary=summary_data(summary),
    )


def compose(system: str, turns: Sequence[Turn], last_user: str) -> Composed:
    """The system message, each turn as a user and an assistant message (inert data), then
    `last_user`, which the caller builds. `system` and `last_user` are used exactly as given."""
    messages = [ChatMessage("system", system)]
    for turn in turns:
        messages += [
            ChatMessage("user", as_data(turn.question)),
            ChatMessage("assistant", as_data(turn.answer)),
        ]
    messages.append(ChatMessage("user", last_user))
    return Composed(messages, sum(estimate_tokens(m.content) for m in messages))


def _short_date(day: str) -> tuple[int, str, str]:
    year, month, dom = day.split("-")
    return int(dom), _MONTHS[int(month) - 1][:3], year


def _dates_phrase(first: str | None, last: str | None) -> str:
    if first and last:
        d1, m1, y1 = _short_date(first)
        d2, m2, y2 = _short_date(last)
        if (d1, m1, y1) == (d2, m2, y2):
            return f"{d1} {m1}"
        if y1 != y2:
            return f"{d1} {m1} {y1}{_DASH}{d2} {m2} {y2}"
        return f"{d1}{_DASH}{d2} {m1}" if m1 == m2 else f"{d1} {m1}{_DASH}{d2} {m2}"
    if first:
        d1, m1, _ = _short_date(first)
        return f"from {d1} {m1}"
    if last:
        d2, m2, _ = _short_date(last)
        return f"to {d2} {m2}"
    return ""


def _list_text(entry: dict[str, Any]) -> str:
    count = int(entry.get("count") or 0)
    what = str(entry.get("what", ""))
    one, many = LIST_NOUNS.get(what, (what, what))
    noun = one if count == 1 else many
    if what == "promises":
        noun = f"{'overdue' if entry.get('overdue') else 'open'} {noun}"
    head = f"{count} {noun}"
    side = entry.get("side")
    if side == "you":
        head += " (yours)"
    elif side == "them":
        head += " (theirs)"
    meetings = int(entry.get("meetings") or 0)
    if what != "meetings" and meetings:
        head += f" from {meetings} meeting{'' if meetings == 1 else 's'}"
    dates = _dates_phrase(entry.get("from"), entry.get("to"))
    if dates:
        head += f", {dates}" if meetings and what != "meetings" else f" {dates}"
    lines = [head + ":"] + [f"- {line}" for line in entry.get("lines", [])]
    return "\n".join(lines)


def answer_text(message: Message) -> str:
    """What an earlier answer says in the history: prompt text, not window text. Lists are read
    from the lines stored with them, never from the database. A `cut` answer is what was heard."""
    if message.mode == "general" or message.state == "cut":
        return message.text
    answer = message.answer or {}
    if message.kind == "decline":
        return f"Declined: {_DECLINE_WORDS.get(message.reason or '', 'it will not answer that')}"
    if message.kind == "general":
        return "Offered to answer this in General."
    if answer.get("lists"):
        return "\n".join(_list_text(entry) for entry in answer["lists"])
    if answer.get("points"):
        return "\n".join(str(p.get("text", "")) for p in answer["points"])
    if answer.get("ask"):
        return f"Asked back: {_ASK_WORDS.get(str(answer['ask']), str(answer['ask']))}"
    return message.text


def history_turns(messages: Sequence[Message], *, mode: ChatMode, after: int) -> list[Turn]:
    """Each question after position `after` with its final answer: the last assistant message
    before the next question. A question whose final answer is not answered or unchecked (or, in
    My meetings, is a General answer, which is not evidence) is left out with it. General also
    reads a talk: a `cut` answer as what was heard, and the owner's words of a `skipped` one."""
    return [turn for turn, _ in positioned_turns(messages, mode=mode, after=after)]


def _found_nothing(message: Message) -> bool:
    return (message.answer or {}).get("points") == [] and message.kind in ("topic", "detail")


def positioned_turns(
    messages: Sequence[Message], *, mode: ChatMode, after: int
) -> list[tuple[Turn, int]]:
    """`history_turns`' turns, each with the position of its final answer: where a fold that
    takes it in ends (`Summary.upto`)."""
    turns: list[tuple[Turn, int]] = []
    for question, final in answered_questions(messages, after):
        if mode == "meetings" and final.mode == "general":
            continue
        if mode == "meetings" and final.spoken_ms is not None and _found_nothing(final):
            continue  # a talk stores the words it said of it
        if final.state in _KEPT_STATES or (mode == "general" and final.state == "cut"):
            turns.append((Turn(question.text, answer_text(final)), final.position))
        elif mode == "general" and final.state == "skipped":
            turns.append((Turn(question.text, NOT_HEARD), final.position))
    return turns


def whole_turns(messages: Sequence[Message], after: int) -> list[tuple[Turn, int]]:
    """The whole conversation after position `after`, both modes, as the talk's partner reads it
    and the `whole` summary folds it, each turn with its final answer's position. An answer with
    no words to read keeps the owner's words, with NOT_HEARD (skipped, failed or stopped),
    NOT_FOUND or REMOVED. One still being made is left out."""
    turns: list[tuple[Turn, int]] = []
    for question, final in answered_questions(messages, after):
        if final.state in _UNFINISHED:
            continue
        if final.state in _UNHEARD_STATES:
            answer = NOT_HEARD
        elif final.state == "not_found":
            answer = NOT_FOUND
        elif final.state == "removed":
            answer = REMOVED
        else:
            # of a lookup in a talk, the words said
            said = final.text if final.spoken_ms is not None else ""
            answer = (said or answer_text(final)).strip() or NOT_HEARD
        turns.append((Turn(question.text, answer), final.position))
    return turns


def summary_kind(mode: ChatMode) -> SummaryKind:
    """The summary a question asked in `mode` reads and folds."""
    return "meetings" if mode == "meetings" else "whole"


def summary_turns(
    messages: Sequence[Message], kind: SummaryKind, after: int
) -> list[tuple[Turn, int]]:
    """The turns after position `after` that belong in the `kind` summary, with positions."""
    if kind == "meetings":
        return positioned_turns(messages, mode="meetings", after=after)
    return whole_turns(messages, after)


def due_fold(messages: Sequence[Message], kind: SummaryKind, kept: Summary) -> Due | None:
    """What to fold next (`fold`) into the chat's `kind` summary, now `kept`: the fewest oldest
    turns that bring it within its budget (S20), none when only the summary is over. At most
    FOLD_TOKENS of them, a longer turn cut to that: the caller stores each step and asks again
    until None, when all of it fits. Everything any reader of that summary reads up to `Due.upto`
    is in the turns."""
    pairs = summary_turns(messages, kind, kept.upto)
    turns = [turn for turn, _ in pairs]
    if not needs_fold(kept.text, turns):
        return None
    count = to_fold(turns)
    if count == 0:
        return Due([], kept.upto, more=False)
    step = used = 0
    while step < count and (used := used + _told_tokens(turns[step])) <= FOLD_TOKENS:
        step += 1
    now = turns[:step] or [_cut(turns[0], FOLD_TOKENS)]
    return Due(now, pairs[len(now) - 1][1], more=len(now) < count)


def newest_turns(
    turns: Sequence[Turn], room: int = TURNS_TOKENS, step: int = TURNS_STEP_TOKENS
) -> list[Turn]:
    """The newest turns that fit in `room` tokens, always the last one (cut if it is longer). The
    oldest go `step` tokens at a time, so as turns are added the first one kept stays the same
    for a while and Ollama reuses what it has read."""
    over = sum(_told_tokens(t) for t in turns) - room
    if over <= 0:
        return list(turns)
    drop = math.ceil(over / step) * step
    first = 0
    while drop > 0 and first < len(turns) - 1:
        drop -= _told_tokens(turns[first])
        first += 1
    kept = list(turns[first:])
    return [_cut(kept[0], room)] if len(kept) == 1 else kept


def told(turns: Sequence[Turn]) -> list[str]:
    """Each turn as a summary takes it in. One nobody heard an answer to keeps the owner's words
    alone, so NOT_HEARD is never stored."""
    return [
        f"The owner said: {t.question}"
        if t.answer == NOT_HEARD
        else f"Question: {t.question}\nAnswer: {t.answer}"
        for t in turns
    ]


def carried_summary(summary: str, turns: Sequence[Turn]) -> str:
    """What "Continue in a new chat" hands on: the summary, then as many of the newest turns not
    in it yet as fit CARRIED_TOKENS with it."""
    head = newest_text(summary.strip(), CARRIED_TOKENS // 2 if turns else CARRIED_TOKENS)
    room = CARRIED_TOKENS - estimate_tokens(head + "\n\n")
    parts = told(newest_turns(turns, room, step=1)) if turns else []
    while len(parts) > 1 and estimate_tokens("\n\n".join((head, *parts))) > CARRIED_TOKENS:
        parts.pop(0)  # the blank lines between them took it over
    return "\n\n".join(part for part in (head, *parts) if part)


def answered_questions(messages: Sequence[Message], after: int) -> list[tuple[Message, Message]]:
    """Each question after position `after` with the last assistant message before the next
    question, whatever its state; a question with none is left out."""
    pairs: list[tuple[Message, Message]] = []
    question: Message | None = None
    final: Message | None = None

    def close() -> None:
        if question is not None and final is not None and question.position > after:
            pairs.append((question, final))

    for message in sorted(messages, key=lambda m: m.position):
        if message.role == "user":
            close()
            question, final = message, None
        elif question is not None:
            final = message
    close()
    return pairs


def _told_tokens(turn: Turn) -> int:
    """A turn's tokens with the words that mark its two sides, near enough for its messages too."""
    return estimate_tokens(told([turn])[0] + "\n")


def _cut(turn: Turn, room: int) -> Turn:
    """`turn` with the ends of its question and answer cut so that it fits `room` tokens."""
    if _told_tokens(turn) <= room:
        return turn
    left = room - _told_tokens(Turn("", "")) - 1
    question = turn.question[: int(left * CHARS_PER_TOKEN / 2)]
    answer = turn.answer[: int(left * CHARS_PER_TOKEN) - len(question)]
    return Turn(question, answer)


def _turn_tokens(turn: Turn) -> int:
    return estimate_tokens(turn.question) + estimate_tokens(turn.answer)


def to_fold(turns: Sequence[Turn]) -> int:
    """0 while the turns fit RECENT_MAX_TOKENS; past that, the fewest oldest turns whose folding
    leaves at most RECENT_MIN_TOKENS."""
    left = sum(_turn_tokens(t) for t in turns)
    if left <= RECENT_MAX_TOKENS:
        return 0
    count = 0
    for turn in turns:
        if left <= RECENT_MIN_TOKENS:
            break
        left -= _turn_tokens(turn)
        count += 1
    return count


def needs_fold(summary: str, turns: Sequence[Turn]) -> bool:
    return to_fold(turns) > 0 or estimate_tokens(summary) > SUMMARY_TOKENS


def _within_budget(text: str) -> str:
    """`text` cut at its last sentence end that fits SUMMARY_TOKENS, else at the budget."""
    text = text.strip()
    if estimate_tokens(text) <= SUMMARY_TOKENS:
        return text
    head = text
    while estimate_tokens(head) > SUMMARY_TOKENS:
        head = head[:-1]
    end = max(head.rfind(mark) for mark in ".!?")
    return (head[: end + 1] if end >= 0 else head).strip()


def fold(
    provider: LlmProvider,
    *,
    model: str,
    system: str,
    summary: str,
    turns: Sequence[Turn],
    cancel: Cancel | None,
) -> str:
    """A21: the summary and the turns, folded into a new summary within SUMMARY_TOKENS. `system`
    is the answers' own system message with no summary in it: the summary goes in once, in A21.
    LlmCancelled and LlmError pass through."""
    user = load_part("a21_fold").render(
        name=APP_NAME,
        earlier=summary_data(summary),
        turns=as_data("\n".join(told(turns))) if turns else "(none)",
    )
    composed = compose(system, (), user)
    stream = provider.chat_stream(
        model,
        composed.messages,
        sampling=JSON_SAMPLING,
        think=False,
        max_output_tokens=SUMMARY_TOKENS,
        cancel=cancel,
    )
    try:
        text = "".join(chunk.text for chunk in stream)
    finally:
        close = getattr(stream, "close", None)
        if close is not None:
            close()
    return _within_budget(text)


def meter(summary: str) -> float | None:
    """The summary's share of SUMMARY_TOKENS once at least METER_FROM, else None. Never above 1:
    a continued chat's summary can be over until its first reply folds it."""
    share = estimate_tokens(summary) / SUMMARY_TOKENS
    return min(share, 1.0) if share >= METER_FROM else None
