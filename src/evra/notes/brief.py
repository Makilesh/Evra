"""The prep brief (A13, Plan C): before the next 1:1 with someone, a few points from the notes of
their recent 1:1s: the open promises worth raising, one to a point, what changed since the
meeting before, and what they said they would come back to. One call. It is not about one
meeting, so it has no A0: its system message holds the notes as <notes> blocks, m:1 the newest,
and A13 is the user message. The promises it raises are the notes' own open records ("You: …",
"Them: …"), so the prompt is bounded by the notes it reads, however many promises are open with
the person. Every point must cite the notes it comes from (m:<n>) and is checked against them as
a note's point is against its lines, with the person's name known (RC3). A point led by who owes
a task must then lead with the side whose task it names (`owner_swapped`). Nothing here logs a
name, a note or a point."""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

import structlog

from evra.config import LlmSettings
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_prompt
from evra.llm.provider import ChatMessage, ChatResult, LlmProvider
from evra.llm.schemas import PrepBrief
from evra.notes.ask import output_tokens
from evra.notes.context import as_data, estimate_tokens
from evra.notes.errors import NoteTooLong
from evra.notes.extract import normalise_owner
from evra.notes.structured import chat_structured
from evra.notes.validate import CheckedBullet, Grounder, content_words, shared_words

log = structlog.get_logger(__name__)

BRIEF_MEETINGS = 3  # the notes a brief reads: the person's newest 1:1s that have one
BriefState = Literal["written", "unchecked"]
# A promise point's lead, who owes it ("You: …", "{person}: …"): a few words before ": ", maybe
# after a list marker and in bold, as a model may write it ("- You: …", "**You**: …").
_MARKER = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_LEAD = re.compile(r"^([^:\n]{1,60}):[*_]*\s+")
_LEAD_WORDS = 4  # or the person's name's words, when it has more
# A task among a note's records, led by its stored owner (`notes.brief_sources.owed`), and the due
# date `owed` adds, which is not what the task is about.
_TASK = re.compile(r"^- (You|Them): (.+)$", re.MULTILINE)
_DUE = re.compile(r"\s*\(due [^)]*\)\s*$", re.IGNORECASE)
# Only a clear swap is dropped: the other side's task shares at least SWAP_WORDS of the point's
# words, SWAP_MARGIN more than any task of its own side, and SWAP_SHARE of all of them.
SWAP_WORDS = 2
SWAP_MARGIN = 2
SWAP_SHARE = 0.6
_Tasks = Mapping[str, Sequence[tuple[str, str]]]


@dataclass(frozen=True)
class BriefSource:
    alias: str  # "m:1" is the most recent
    meeting_id: str
    title: str
    started_at: int  # epoch ms
    note_text: str  # the note's points as lines, then its records still open (as `Decision: …`)


@dataclass(frozen=True)
class BriefResult:
    state: BriefState  # "unchecked": no point passed the check, so there is none to show
    points: tuple[CheckedBullet, ...]  # each cites its sources by alias ("m:1")
    sources: tuple[BriefSource, ...]
    model: str
    prompt_version: str
    seconds: float
    dropped: int = 0  # the points the check removed
    tokens_in: int = 0
    tokens_out: int = 0
    cached_tokens: int = 0


def brief_settings(llm: LlmSettings) -> LlmSettings:
    """A brief needs a short reply (the note's room when the model thinks), and it holds the slot
    asking shares, so it gives up as soon as a question would. The model, its context size and
    its keep-alive stay the note's, so Ollama never reloads the model for it."""
    return llm.model_copy(
        update={
            "max_output_tokens": output_tokens(llm),
            "timeout_s": min(llm.timeout_s, llm.ask_timeout_s),
        }
    )


def _one_line(text: str) -> str:
    return " ".join(as_data(text).split())


def _notes(sources: Sequence[BriefSource]) -> str:
    """Each meeting's note as a <notes> block headed "[m:k] {title} · {date}"."""
    blocks = []
    for source in sources:
        day = datetime.fromtimestamp(source.started_at / 1000).date().isoformat()
        head = f"[{source.alias}] {_one_line(source.title)} · {day}"
        blocks.append(f"<notes>\n{head}\n{as_data(source.note_text)}\n</notes>")
    return "\n\n".join(blocks)


def _tasks(sources: Sequence[BriefSource]) -> dict[str, list[tuple[str, str]]]:
    """Each note's open tasks as its records list them, by alias: who owes each ("You" or "Them")
    and the task without its due date."""
    return {
        source.alias: [(m[1], _DUE.sub("", m[2])) for m in _TASK.finditer(source.note_text)]
        for source in sources
    }


def owner_swapped(point: CheckedBullet, person: str, tasks: _Tasks) -> bool:
    """A point led by one side ("You: …", or "Them: …", the person's name or a form of it) whose
    words are a task of the other side, in the notes it cites: it names the wrong person as owing
    that task. Words are counted as the word check counts them, and only a clear swap counts (see
    SWAP_WORDS), so a point that only touches the other side's task, with a word or two of its
    own, is kept, as is one with no such lead."""
    text = _MARKER.sub("", point.text, count=1)
    lead = _LEAD.match(text)
    if lead is None or len(lead[1].split()) > max(_LEAD_WORDS, len(person.split())):
        return False
    side = normalise_owner(lead[1].strip("*_ "), names={"Them": person})
    if side is None:
        return False
    rest = _DUE.sub("", text[lead.end() :])
    best = {"You": 0, "Them": 0}
    for alias in point.citations:
        for owner, task in tasks.get(alias, ()):
            best[owner] = max(best[owner], shared_words(rest, task))
    other = best["Them" if side == "You" else "You"]
    clear = other >= best[side] + SWAP_MARGIN and other >= SWAP_SHARE * content_words(rest)
    return other >= SWAP_WORDS and clear


def brief_messages(person: str, sources: Sequence[BriefSource]) -> tuple[list[ChatMessage], str]:
    """The brief's system and user messages, and its prompt version. The name and the notes are
    data: they go through `as_data`."""
    prompt = load_prompt("a13_brief")
    system, user = prompt.render(
        person=_one_line(person),
        notes=_notes(sources),
        schema=json.dumps(PrepBrief.model_json_schema(), separators=(",", ":")),
    )
    return [ChatMessage("system", system), ChatMessage("user", user)], prompt.version


def write_brief(
    provider: LlmProvider,
    *,
    model: str,
    person: str,
    sources: Sequence[BriefSource],
    settings: LlmSettings,
    cancel: Cancel | None = None,
) -> BriefResult:
    """The brief for the next 1:1 with `person`, from `sources` (newest first). One call (a
    cut-off reply raises NoteCutOff, invalid JSON gets one A9 repair); a prompt too long for
    `settings` raises NoteTooLong. "unchecked" when no point passes the check. `cancel` (the
    assistant's catch-up) lets another thread stop the call (LlmCancelled)."""
    if not sources:
        raise ValueError("a brief needs the note of at least one 1:1")
    messages, version = brief_messages(person, sources)
    room = settings.num_ctx - settings.max_output_tokens
    limit = min(settings.context_budget, room)
    needed = estimate_tokens(messages[0].content + messages[1].content)
    if needed > limit:
        raise NoteTooLong(needed, limit)

    def too_long(first: ChatResult) -> None:
        if first.tokens_in >= room:  # Ollama cut the prompt to fit its context window
            raise NoteTooLong(first.tokens_in, room)

    reply = chat_structured(
        provider,
        model,
        messages,
        PrepBrief,
        max_output_tokens=settings.max_output_tokens,
        invalid_event="brief_json_invalid",
        after_first=too_long,
        cancel=cancel,
    )
    if reply.repair_version:
        version = f"{version}+{reply.repair_version}"
    grounder = Grounder(
        aliases={source.alias: source.alias for source in sources},
        utterance_text={source.alias: source.note_text for source in sources},
        people=(person,),  # a note written before the person was linked says "Them" (RC3)
        nearby=0,  # m:1 and m:2 are two meetings, not two lines of one conversation
    )
    tasks = _tasks(sources)
    kept: list[CheckedBullet] = []
    dropped: Counter[str] = Counter()
    for checked, reason in grounder.check_all(reply.value.points):
        if checked is None:
            dropped[reason] += 1
        elif owner_swapped(checked, person, tasks):
            dropped["owner_swapped"] += 1
        else:
            kept.append(checked)
    state: BriefState = "written" if kept else "unchecked"
    log.info(
        "brief_written",
        state=state,
        kept=len(kept),
        dropped=sum(dropped.values()),
        reasons=dict(dropped),
        meetings=len(sources),
        seconds=round(reply.seconds, 1),
    )
    return BriefResult(
        state,
        tuple(kept),
        tuple(sources),
        model,
        version,
        reply.seconds,
        dropped=sum(dropped.values()),
        tokens_in=reply.tokens_in,
        tokens_out=reply.tokens_out,
        cached_tokens=reply.cached_tokens,
    )
