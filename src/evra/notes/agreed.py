"""Whose idea each point of a talk's note was (Talk design §8.4). Evra's suggestions are not the
owner's decisions: a decision or a next step stays one only when the owner said it themself, or
clearly said yes to it after Evra brought it up (A29, one call for each such idea). What is left
resting on Evra's lines alone stands in "Evra's suggestions". A check that fails is a no. Logs carry
counts, never a word."""

from __future__ import annotations

import dataclasses
import json
import re
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Final

import structlog

from evra.constants import APP_NAME
from evra.llm.prompt_files import load_part
from evra.llm.provider import ChatMessage, LlmError, LlmProvider
from evra.notes.context import as_data
from evra.notes.extract import CheckedItem, Extraction, is_repeat
from evra.notes.templates import Template
from evra.notes.validate import CheckedBullet, CheckedSection, content_words, shared_words
from evra.notes.writer import NoteResult
from evra.store.meetings import Utterance
from evra.store.notes import SUGGESTIONS
from evra.tasks.find import is_unsure

log = structlog.get_logger(__name__)

SAYS: Final = 0.5  # of an idea's words: a line with these has brought it up
NEXT_TURNS: Final = 3  # the owner's, after Evra's line: where a yes is looked for
ASKED_OF: Final = 2  # of the messages where Evra brought it up, the most that are asked about
OUTPUT_TOKENS: Final = 200
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "words": {"type": "string"},  # first: the answer is given from the words it rests on
        "answer": {"type": "string", "enum": ["yes", "no"]},
    },
    "required": ["words", "answer"],
}
_AGAINST = re.compile(r"\b(?:no|not|never|without|cannot)\b|n't\b", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?])\s+")
Point = CheckedBullet | CheckedItem


def _flat(text: str) -> str:
    return " ".join(re.findall(r"[\w']+", text.replace("\u2019", "'").casefold()))


def _brings_up(idea: str, text: str) -> bool:
    words = content_words(idea)
    return words > 0 and shared_words(idea, text) / words >= SAYS


def _firmly(idea: str, line: Utterance) -> bool:
    """Whether the owner's line says the idea outright: no maybe, no question, not its opposite."""
    return any(
        _brings_up(idea, sentence)
        and not is_unsure(sentence)
        and not sentence.endswith("?")
        and _against(sentence) == _against(idea)
        for sentence in _SENTENCE.split(line.text.strip())
    )


def _against(text: str) -> bool:
    return _AGAINST.search(text.replace("\u2019", "'")) is not None


class _Talk:
    """The transcript, and whose each line is."""

    def __init__(self, utterances: Sequence[Utterance]) -> None:
        self.lines = sorted(utterances, key=lambda u: (u.start_ms, u.seq))
        self.at = {u.id: n for n, u in enumerate(self.lines)}

    def cited(self, point: Point, *, evra: bool) -> list[int]:
        found = [self.at[c] for c in point.citations if c in self.at]
        return sorted(n for n in found if (self.lines[n].origin == "evra") is evra)

    def evras_alone(self, point: Point) -> bool:
        return (
            "user" not in point.citations
            and not self.cited(point, evra=False)
            and bool(self.cited(point, evra=True))
        )

    def brought_up(self, item: CheckedItem) -> list[int]:
        """Evra's lines with the idea: those cited, and those that say it."""
        evras = [n for n, u in enumerate(self.lines) if u.origin == "evra"]
        said = {n for n in evras if _brings_up(item.text, self.lines[n].text)}
        return sorted({*self.cited(item, evra=True), *said})

    def own(self, item: CheckedItem, brought_up: Sequence[int]) -> bool:
        """The owner said it outright, and before Evra did; or typed it in their notes."""
        firm = [n for n in self.cited(item, evra=False) if _firmly(item.text, self.lines[n])]
        return "user" in item.citations or not brought_up or any(n < brought_up[0] for n in firm)

    def ruled_out(self, item: CheckedItem, brought_up: Sequence[int]) -> bool:
        """It is the owner's no to what Evra brought up: "Don't offer a discount"."""
        return _against(item.text) and not any(
            _brings_up(item.text, s) and _against(s)
            for n in brought_up
            for s in _SENTENCE.split(self.lines[n].text)
        )

    def after(self, line: int) -> tuple[list[Utterance], list[Utterance]]:
        """From the message of Evra's `line` on, to the end of the owner's NEXT_TURNS turns after
        it: all the lines, and the owner's."""
        message = self.lines[line].message_id
        first = next(n for n, u in enumerate(self.lines) if u.message_id == message)
        shown: list[Utterance] = []
        owners: list[str | None] = []
        for u in self.lines[first:]:
            if u.origin != "evra" and u.message_id not in owners:
                if len(owners) == NEXT_TURNS:
                    break
                owners.append(u.message_id)
            shown.append(u)
        return shown, [u for u in shown if u.origin != "evra"]


def _said_yes(provider: LlmProvider, model: str, idea: str, talk: _Talk, line: int) -> bool:
    """A29. The words it gives must be the owner's, with nothing unsure in their sentence."""
    shown, owners = talk.after(line)
    if not owners:
        return False
    told = "\n".join(
        f"{APP_NAME if u.origin == 'evra' else 'Owner'}: {' '.join(as_data(u.text).split())}"
        for u in shown
    )
    user = f"<idea>\n{as_data(idea)}\n</idea>\n<conversation>\n{told}\n</conversation>"
    try:
        reply = provider.chat_json(
            model,
            [
                ChatMessage("system", load_part("a29_said_yes").render(name=APP_NAME)),
                ChatMessage("user", user),
            ],
            SCHEMA,
            max_output_tokens=OUTPUT_TOKENS,
        )
        form = json.loads(reply.content)
    except (LlmError, ValueError, RecursionError) as exc:
        log.info("yes_not_checked", error=type(exc).__name__)
        return False
    if not isinstance(form, Mapping) or form.get("answer") != "yes":
        return False
    words = _flat(str(form.get("words", "")))
    sentences = [s for u in owners for s in _SENTENCE.split(u.text)]
    whole = f" {_flat(' '.join(u.text for u in owners))} "
    unsure = any(is_unsure(s) and (_flat(s) in words or words in _flat(s)) for s in sentences)
    return bool(words) and f" {words} " in whole and not unsure


def _agreed(provider: LlmProvider, model: str, item: CheckedItem, talk: _Talk) -> bool:
    if "user" not in item.citations and not talk.cited(item, evra=False):
        return False
    brought_up = talk.brought_up(item)
    if talk.own(item, brought_up):
        return True
    if talk.ruled_out(item, brought_up) and any(
        _firmly(item.text, talk.lines[n]) for n in talk.cited(item, evra=False)
    ):
        return True
    last: dict[str | None, int] = {talk.lines[n].message_id: n for n in brought_up}
    newest = sorted(last.values(), reverse=True)[:ASKED_OF]
    return any(_said_yes(provider, model, item.text, talk, n) for n in newest)


def sort_points(
    provider: LlmProvider,
    *,
    model: str,
    utterances: Sequence[Utterance],
    template: Template,
    result: NoteResult,
    extraction: Extraction,
    saved: Callable[[Sequence[CheckedItem]], Sequence[CheckedItem | None]] = lambda steps: steps,
) -> tuple[NoteResult, Extraction]:
    """The note with every point where it belongs. `saved` links the next steps to the chat's tasks
    that they are (a `task_id`: the owner has agreed to that), and gives None for one taken back."""
    talk = _Talk(utterances)
    kept: list[CheckedItem] = []
    evras: list[CheckedBullet] = []
    gone = 0
    steps = [i for i in extraction.items if i.kind == "action_item"]
    for linked in (*saved(steps), *(i for i in extraction.items if i.kind != "action_item")):
        if linked is None or linked.owner == APP_NAME:
            gone += 1
            continue
        if linked.kind == "open_question":
            agreed = not talk.evras_alone(linked)
        else:
            agreed = linked.task_id is not None or _agreed(provider, model, linked, talk)
        if agreed:
            kept.append(linked)
        elif talk.ruled_out(linked, talk.brought_up(linked)):
            gone += 1  # an unclear no is neither a decision nor what Evra suggested
        else:
            evras.append(CheckedBullet(linked.text, linked.citations))
    turned_down = tuple(evras)

    def owners(points: Sequence[CheckedBullet]) -> tuple[CheckedBullet, ...]:
        """Without Evra's, which move, and without those that say what was not agreed to."""
        left: list[CheckedBullet] = []
        for point in points:
            if talk.evras_alone(point):
                evras.append(point)
            elif not any(_repeats(point, other) for other in turned_down):
                left.append(point)
        return tuple(left)

    note = result.note
    summary = owners(note.summary)
    sections = {
        s.section_id: owners(s.bullets) for s in note.sections if s.section_id != SUGGESTIONS
    }
    given = [b for s in note.sections if s.section_id == SUGGESTIONS for b in s.bullets]
    suggestions: list[CheckedBullet] = []
    for point in (*evras, *given):
        if point.text.endswith("?") or any(_same_idea(point, k) for k in kept):
            continue
        if not any(_repeats(point, other) for other in suggestions):
            suggestions.append(point)
    sections[SUGGESTIONS] = tuple(suggestions)
    titles = {s.id: s.title for s in template.sections}
    titles = {**{s.section_id: s.title for s in note.sections}, **titles}
    placed = tuple(
        CheckedSection(sid, title, sections[sid])
        for sid, title in titles.items()
        if sections.get(sid)
    )
    log.info(
        "points_sorted",
        owners=len(kept),
        not_agreed=len(turned_down),
        suggestions=len(suggestions),
        left_out=gone,
    )
    count = len(summary) + sum(len(s.bullets) for s in placed)
    note = dataclasses.replace(note, summary=summary, sections=placed, kept=count)
    return (
        dataclasses.replace(result, note=note),
        dataclasses.replace(extraction, items=tuple(kept)),
    )


def _same_idea(a: Point, b: Point) -> bool:
    return _repeats(a, b) or _brings_up(a.text, b.text) or _brings_up(b.text, a.text)


def _repeats(a: Point, b: Point) -> bool:
    return is_repeat(a.text, a.citations, b.text, b.citations)
