"""The plan call (A14) on the My meetings system block (A20), spec §5.5. One JSON call picks
what kind of answer a question needs and which typed lookups it takes, from numbered lists code
supplies (the owner's labels L1…, the newest meetings M1…, rows from the conversation R1…). With
documents Ready it is also given their file names (A26), as data. The plan is made before any
meeting or document text is read, so nothing said in one can add a lookup or an action. Code keeps
a number only if it is on its list and reads the owner's date words itself (`evra.assistant.dates`).
Logs carry the kind, counts and seconds, never text."""

from __future__ import annotations

import dataclasses
import json
import re
import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any, Literal

import structlog

from evra.assistant.compose import Turn as Turn
from evra.assistant.compose import compose, long_date
from evra.assistant.dates import DateRange, resolve_range
from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import ChatMessage, LlmProvider
from evra.llm.schemas import AssistantPlan, PlanAction, PlanKind, PlanLookup
from evra.notes.context import as_data, estimate_tokens
from evra.notes.structured import chat_structured
from evra.store.meetings import MeetingStore
from evra.store.people import PersonStore
from evra.store.speakers import SpeakerStore

log = structlog.get_logger(__name__)

RECENT_MEETINGS = 10
PLAN_OUTPUT_TOKENS = 256
DOCUMENT_NAMES_TOKENS = 600  # the document names' lines, the count of those left out included
DOCUMENT_NAME_CHARS = 80
_WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
_ROW_WORDS = {
    "promise": "promise",
    "decision": "decision",
    "question": "open question",
    "meeting": "meeting",
}
# Whose promises, in the owner's own words (final review W1): these say the owner's, but only in a
# question with no one else in it (re-review R1): any of `_OTHER`, or a label's name, leaves the
# plan's side. Promises "with" a label and no side words are that 1:1's, both ways.
_MINE = re.compile(
    r"\bmy (?:own )?(?:open |overdue )?(?:promises?|commitments?|tasks?|action items?)\b"
    r"|\bmine\b|\bi(?:'ve| have)? (?:still )?(?:promised|owe|committed)\b"
    r"|\b(?:did|do) i (?:still )?(?:promise|owe)\b",
    re.IGNORECASE,
)
_OTHER = re.compile(
    r"\bowes? me\b|\bpromised? me\b|\b(?:they|them|their|theirs|he|she|him|her|his|hers)\b"
    r"|\b(?!(?:what|it|that|let|there|here|who|where|when|how|he|she)'s\b)\w+'s\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Label:
    number: int
    person_id: str
    name: str


@dataclass(frozen=True)
class RecentMeeting:
    number: int
    meeting_id: str
    title: str
    started_at: int
    with_name: str | None


@dataclass(frozen=True)
class Row:
    number: int
    ref: str  # "promise:<id>" | "decision:<id>" | "question:<id>" | "meeting:<id>"
    text: str


@dataclass(frozen=True)
class PlanLists:
    labels: tuple[Label, ...]
    meetings: tuple[RecentMeeting, ...]
    rows: tuple[Row, ...]
    documents: tuple[str, ...] = ()  # the Ready documents' file names, newest first


@dataclass(frozen=True)
class CheckedPlan:
    kind: PlanKind
    standalone: str
    dates: DateRange | None
    date_words: str
    person_ids: tuple[str, ...]
    meeting_ids: tuple[str, ...]
    lookups: tuple[PlanLookup, ...]
    side: Literal["you", "them", "both"]
    overdue: bool
    ask: str
    decline: str
    action: PlanAction
    row_refs: tuple[str, ...]
    dropped_numbers: int
    prompt_version: str
    seconds: float
    tokens_in: int
    cached_tokens: int
    tokens_out: int = 0  # 0 for a plan code made


def plan_to_json(plan: CheckedPlan) -> dict[str, Any]:
    """The plan as plain JSON, kept with its answer so a choice or a chip can run it again with
    no plan call. Its dates are ISO days; `plan_from_json` reads it back."""
    data: dict[str, Any] = {}
    for field in dataclasses.fields(plan):
        value = getattr(plan, field.name)
        data[field.name] = list(value) if isinstance(value, tuple) else value
    if plan.dates is not None:
        data["dates"] = {"start": plan.dates.start.isoformat(), "end": plan.dates.end.isoformat()}
    return data


def plan_from_json(data: Mapping[str, Any]) -> CheckedPlan:
    """The plan `plan_to_json` wrote."""
    dates = data["dates"]
    return CheckedPlan(
        kind=data["kind"],
        standalone=str(data["standalone"]),
        dates=None
        if dates is None
        else DateRange(date.fromisoformat(dates["start"]), date.fromisoformat(dates["end"])),
        date_words=str(data["date_words"]),
        person_ids=tuple(data["person_ids"]),
        meeting_ids=tuple(data["meeting_ids"]),
        lookups=tuple(data["lookups"]),
        side=data["side"],
        overdue=bool(data["overdue"]),
        ask=data["ask"],
        decline=data["decline"],
        action=data["action"],
        row_refs=tuple(data["row_refs"]),
        dropped_numbers=int(data["dropped_numbers"]),
        prompt_version=str(data["prompt_version"]),
        seconds=float(data["seconds"]),
        tokens_in=int(data["tokens_in"]),
        cached_tokens=int(data["cached_tokens"]),
        tokens_out=int(data["tokens_out"]),
    )


def meetings_system(*, today: date, instructions: Sequence[str] = (), summary: str = "") -> str:
    """A20, filled: the system message every My meetings call shares, so Ollama keeps it read."""
    told = "\n".join(as_data(i) for i in instructions if i.strip())
    return load_part("a20_meetings").render(
        name=APP_NAME,
        today=long_date(today),
        instructions=told or "(none)",
        summary=as_data(summary) if summary.strip() else "(none)",
    )


def plan_lists(conn: sqlite3.Connection, rows: Sequence[Row] = ()) -> PlanLists:
    """The owner's labels by name (L1…) and the newest meetings, newest first (M1…), each with who
    the 1:1 was with, or None."""
    people = PersonStore(conn).list_people()
    labels = tuple(Label(n, p.id, p.name) for n, p in enumerate(people, start=1))
    named = SpeakerStore(conn).people_by_meeting()
    newest = MeetingStore(conn).list_meetings()[:RECENT_MEETINGS]
    meetings = tuple(
        RecentMeeting(
            n,
            str(m["id"]),
            str(m["title"]),
            int(m["started_at"]),
            named[m["id"]].name if m["id"] in named else None,
        )
        for n, m in enumerate(newest, start=1)
    )
    return PlanLists(labels, meetings, tuple(rows))


def _one_line(text: str) -> str:
    return " ".join(as_data(text).split())


def _meeting_line(m: RecentMeeting) -> str:
    day = datetime.fromtimestamp(m.started_at / 1000).date()
    line = f"M{m.number} {day.isoformat()} {_WEEKDAYS[day.weekday()][:3]} · {_one_line(m.title)}"
    return line if m.with_name is None else f"{line} · with {_one_line(m.with_name)}"


def _row_line(row: Row) -> str:
    word = _ROW_WORDS.get(row.ref.split(":", 1)[0], "row")
    return f"R{row.number} {word} · {_one_line(row.text)}"


def _block(tag: str, lines: Sequence[str]) -> str:
    return f"<{tag}>\n" + ("\n".join(lines) or "(none)") + f"\n</{tag}>"


def _document_lines(names: Sequence[str]) -> list[str]:
    """One inert line a name, cut short; past DOCUMENT_NAMES_TOKENS in all, the rest are counted
    in a last line."""
    lines = [_one_line(name)[:DOCUMENT_NAME_CHARS] for name in names]
    kept = len(lines)
    shown = lines
    while estimate_tokens("\n".join(shown)) > DOCUMENT_NAMES_TOKENS:
        kept -= 1
        shown = [*lines[:kept], f"… and {len(lines) - kept} more"]
    return shown


def plan_messages(
    system: str, turns: Sequence[Turn], lists: PlanLists, question: str, now: datetime
) -> tuple[list[ChatMessage], str]:
    """The system block, the earlier turns (questions and final answers), then one user message:
    the lists, the time, A14's task and the question; with a document Ready, the documents' names
    after the rows and A26 after A14. Only the last message changes between two questions on the
    same turns, so Ollama reuses the rest."""
    a14 = load_part("a14_plan")
    a26 = load_part("a26_documents") if lists.documents else None
    documents = [_block("documents", _document_lines(lists.documents))] if a26 else []
    when = f"{now:%Y-%m-%d} {_WEEKDAYS[now.weekday()][:3]} {now:%H:%M}"
    last = "\n".join(
        [
            _block(
                "labels", [f"L{label.number} {_one_line(label.name)}" for label in lists.labels]
            ),
            _block("meetings", [_meeting_line(m) for m in lists.meetings]),
            _block("rows", [_row_line(r) for r in lists.rows]),
            *documents,
            f"<now>{when}</now>",
            "",
            a14.render(schema=json.dumps(AssistantPlan.model_json_schema(), separators=(",", ":"))),
            "",
            *([a26.render(), ""] if a26 else []),
            f"<question>\n{as_data(question)}\n</question>",
        ]
    )
    version = f"{load_part('a20_meetings').version}+{a14.version}"
    if a26:
        version = f"{version}+{a26.version}"
    return compose(system, turns, last).messages, version


def _kept(numbers: Sequence[int], known: dict[int, str]) -> tuple[tuple[str, ...], int]:
    """The ids of the numbers on their list, in order and once each, and how many weren't."""
    kept: list[str] = []
    dropped = 0
    for n in numbers:
        if n not in known:
            dropped += 1
        elif known[n] not in kept:
            kept.append(known[n])
    return tuple(kept), dropped


def side_in_words(
    question: str, planned: Literal["you", "them", "both"], names: Sequence[str]
) -> Literal["you", "them", "both"]:
    """`you` for the owner's words (`_MINE`) with no one else in the question (`_OTHER`, or one
    of `names`, a label whole or by one of its words); else "both" for promises "with" a label and
    no other side words; else the plan's."""
    text = question.replace("\u2019", "'")
    words = {w for name in names for w in [name, *name.split()] if len(w) > 1}
    label = "|".join(map(re.escape, sorted(words, key=len, reverse=True)))
    other = bool(_OTHER.search(text))
    if _MINE.search(text):
        named = bool(label) and re.search(rf"\b(?:{label})\b", text, re.IGNORECASE) is not None
        return planned if other or named else "you"
    if not other and label and re.search(rf"\bwith (?:{label})\b", text, re.IGNORECASE):
        return "both"
    return planned


def make_plan(
    provider: LlmProvider,
    *,
    model: str,
    system: str,
    turns: Sequence[Turn],
    lists: PlanLists,
    question: str,
    now: datetime,
    cancel: Cancel | None = None,
) -> CheckedPlan:
    """A14 → a checked plan. Invalid JSON gets one A9 repair, then NoteInvalid; a cut-off reply
    raises NoteCutOff. `cancel` lets another thread stop the call (LlmCancelled)."""
    messages, version = plan_messages(system, turns, lists, question, now)
    structured = chat_structured(
        provider,
        model,
        messages,
        AssistantPlan,
        max_output_tokens=PLAN_OUTPUT_TOKENS,
        invalid_event="plan_json_invalid",
        reply_tokens=PLAN_OUTPUT_TOKENS,
        cancel=cancel,
    )
    plan = structured.value
    if structured.repair_version is not None:
        version = f"{version}+{structured.repair_version}"
    person_ids, dropped_l = _kept(plan.labels, {x.number: x.person_id for x in lists.labels})
    meeting_ids, dropped_m = _kept(plan.meetings, {x.number: x.meeting_id for x in lists.meetings})
    row_refs, dropped_r = _kept(plan.rows, {x.number: x.ref for x in lists.rows})
    seconds = sum(c.seconds for c in structured.calls)
    checked = CheckedPlan(
        kind=plan.kind,
        standalone=plan.standalone,
        dates=resolve_range(plan.dates, now) if plan.dates.strip() else None,
        date_words=plan.dates,
        person_ids=person_ids,
        meeting_ids=meeting_ids,
        lookups=tuple(dict.fromkeys(plan.lookups)),
        side=side_in_words(question, plan.side, [x.name for x in lists.labels]),
        overdue=plan.overdue,
        ask=plan.ask,
        decline=plan.decline,
        action=plan.action,
        row_refs=row_refs,
        dropped_numbers=dropped_l + dropped_m + dropped_r,
        prompt_version=version,
        seconds=seconds,
        tokens_in=sum(c.tokens_in for c in structured.calls),
        cached_tokens=sum(c.cached_tokens for c in structured.calls),
        tokens_out=sum(c.tokens_out for c in structured.calls),
    )
    log.info(
        "assistant_planned",
        kind=checked.kind,
        lookups=len(checked.lookups),
        dropped_numbers=checked.dropped_numbers,
        seconds=round(seconds, 2),
    )
    return checked
