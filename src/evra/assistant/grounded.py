"""Topic, detail and catch-up answers in My meetings (A15, spec §5.5). A topic is answered from the
owner's notes, each read as the prep brief reads one; a detail from the lines of the one to three
meetings whose notes best match the question; "catch me up" is the prep brief (A13 v3) unchanged.
Code finds the evidence before any model call, so a topic no note covers gives None and no call is
made. Passages found in the owner's documents may join that evidence as one <passages> block
(A25), each cited as d:k; with some found, a topic the notes miss as a whole is looked for by
its parts, and the part that passes brings its notes and its lines (`part_evidence`). Every
point of an answer is checked against the notes, lines or passages it cites, as a note's points
are against their lines. Logs carry sources, states, counts and seconds, never a question, a
note, a line, a passage, a file name, a title, a name or an answer."""

from __future__ import annotations

import json
import re
import sqlite3
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

import structlog

from evra.assistant.compose import EVIDENCE_TOKENS, Turn, compose, long_date
from evra.config import LlmSettings
from evra.documents.passages import place
from evra.documents.search import Hit
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import ChatMessage, LlmError, LlmProvider
from evra.llm.schemas import AssistantAnswer
from evra.notes.ask import AnswerState, excerpt_ids
from evra.notes.bm25 import QUESTION_WORDS, Bm25, tokenize
from evra.notes.brief import brief_settings, write_brief
from evra.notes.brief_sources import brief_sources, note_with_records
from evra.notes.context import ELLIPSIS, as_data, estimate_tokens
from evra.notes.semantic import Embedder, as_query, cosine
from evra.notes.structured import chat_structured
from evra.notes.validate import NEARBY, CheckedBullet, Grounder
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore, Utterance
from evra.store.notes import NoteStore
from evra.store.people import Person
from evra.transcribe.cli import format_ms
from evra.transcribe.labels import speaker_label

log = structlog.get_logger(__name__)

TOPIC_TASK = "Given a question about meetings, retrieve the note points that answer it"
# A note line's score is the share of the question its words cover, plus its cosine to the question
# when the embedder runs (DECISIONS "The Assistant, step 1 measured"): on the fixture, over each
# plan's scope, absent topics scored at most 0.81 and present ones at least 0.87. Words alone
# (embedding failed) keep 0.5.
TOPIC_MIN_SCORE = 0.85
TOPIC_MIN_WORDS = 0.5
DETAIL_MEETINGS = 3
DETAIL_WINDOW_TOKENS = 3000
ANSWER_OUTPUT_TOKENS = 1024
PASSAGE_TOKENS = 2400  # of EVIDENCE_TOKENS, the most the <passages> block may take
# and the most the <lines> blocks may take beside passages, unless a detail's notes reach the bar
PART_LINES_TOKENS = 2400
# A question's parts end at a sentence's end, or before an "and" or "but" that starts another
# question. Lower case only: "Sam and Will" is not two questions.
_PART_END = re.compile(
    r"(?<=[.?!])\s+|,?\s+(?:and|but)\s+(?=(?:what|which|who|whom|whose|when|where|why|how"
    r"|do|does|did|is|are|was|were|has|have|had|can|could|will|would|should)\b)"
)
PART_WORDS = 3  # a shorter part names nothing to look for


@dataclass(frozen=True)
class Evidence:
    source: Literal["notes", "lines", "passages"]  # "passages": no meeting gave any
    text: str  # the <notes>, then the <lines>, then any <passages> blocks, made inert
    aliases: Mapping[str, str]  # "m:k" → meeting id, "u:k" → utterance id, "d:k" → chunk id
    texts: Mapping[str, str]  # alias → its note, line or passage text, as the check reads it
    meeting_of: Mapping[str, str]  # alias → meeting id (no d: alias has one)
    read: int  # the notes read, or the meetings whose lines were read
    searched: int  # the meetings searched
    passages: Mapping[str, Hit] = field(default_factory=dict)  # "d:k" → the passage, d:1 the best
    documents: int = 0  # the documents searched


@dataclass(frozen=True)
class CitedPassage:
    """A document passage a point cites, as its chip shows it (`place`)."""

    document_id: str
    chunk_id: str
    name: str
    ext: str
    page: int | None
    heading: str
    part: int


@dataclass(frozen=True)
class Point:
    text: str
    meeting_ids: tuple[str, ...]
    utterance_ids: tuple[str, ...]
    passages: tuple[CitedPassage, ...] = ()


@dataclass(frozen=True)
class GroundedResult:
    state: AnswerState  # "answered", "not_found" or "unchecked" (no point passed the check)
    points: tuple[Point, ...]
    read: int
    searched: int
    source: str
    dropped: int  # the points the check removed
    prompt_version: str  # "" when no call was made
    tokens_in: int
    tokens_out: int
    cached_tokens: int
    seconds: float


@dataclass(frozen=True)
class _Note:
    meeting: Mapping[str, Any]
    text: str  # as the brief reads it: the note's points, then its records still open
    lines: tuple[str, ...]  # each point and record line, without its "- "


@dataclass(frozen=True)
class _Lines:
    """The lines read from one meeting: `chosen`, by id, of its `utterances`."""

    meeting: Mapping[str, Any]
    utterances: Sequence[Utterance]
    chosen: set[str]


def _one_line(text: str) -> str:
    return " ".join(as_data(text).split())


def _head(alias: str, meeting: Mapping[str, Any]) -> str:
    """A block's head: "[m:k] {title} · {date}", then " · with {name}" when the owner has said
    who the meeting was with, so a "Them: …" line in one of several 1:1s has a name."""
    day = datetime.fromtimestamp(_started(meeting) / 1000).date().isoformat()
    head = f"[{alias}] {_one_line(str(meeting['title']))} · {day}"
    name = meeting.get("with_name")
    return f"{head} · with {_one_line(str(name))}" if name else head


def _started(meeting: Mapping[str, Any]) -> int:
    return int(meeting["started_at"])


def _notes(conn: sqlite3.Connection, meetings: Sequence[Mapping[str, Any]]) -> list[_Note]:
    """The meetings' current notes in the meetings' order, each read as the brief reads one; a
    meeting with no note, or a note with nothing in it, is left out."""
    store, items = NoteStore(conn), ItemStore(conn)
    found: list[_Note] = []
    for meeting in meetings:
        note = store.current_note(str(meeting["id"]))
        if note is None:
            continue
        text = note_with_records(note, items.for_generation(note.generation_id))
        if text:
            lines = tuple(line.removeprefix("- ") for line in text.split("\n"))
            found.append(_Note(meeting, text, lines))
    return found


def _coverage(lines: Sequence[str], question: str) -> list[float]:
    """How much of the question each line covers: its BM25 over every line given, divided by
    what an average-length line holding each of the question's terms once would score (at tf 1
    and the average length, a term's BM25 is its IDF), capped at 1. A term no line holds counts
    at the highest IDF there is, so a line matching one word of a two-word topic no note covers
    ("office move") stays well short. Words that only frame a question are left out of it."""
    terms = [t for t in dict.fromkeys(tokenize(question)) if t not in QUESTION_WORDS]
    bm25 = Bm25([tokenize(line) for line in lines])
    most = sum(bm25.idf(t) for t in terms)
    if not most:
        return [0.0] * len(lines)
    return [min(1.0, score / most) for score in bm25.scores(terms)]


def _meaning(
    lines: Sequence[str], questions: Sequence[str], embedder: Embedder
) -> list[list[float]] | None:
    """For each question, each line's cosine to it as a query (never below 0), all embedded in
    one request; None when embedding fails."""
    try:
        vectors = embedder.vectors([*(as_query(q, TOPIC_TASK) for q in questions), *lines])
    except LlmError as exc:  # still answered, by words alone
        log.info("semantic_check_skipped", error=type(exc).__name__)
        return None
    queries, said = vectors[: len(questions)], vectors[len(questions) :]
    return [[max(0.0, cosine(query, v)) for v in said] for query in queries]


def _scores(
    notes: Sequence[_Note], questions: Sequence[str], embedder: Embedder | None
) -> tuple[list[list[float]], float]:
    """For each question, each note's score, the best among its point and record lines (the words
    a line covers, plus its meaning); and the bar a topic's must reach: TOPIC_MIN_SCORE with the
    meaning added, TOPIC_MIN_WORDS by words alone."""
    lines = [line for note in notes for line in note.lines]
    scores, bar = [_coverage(lines, q) for q in questions], TOPIC_MIN_WORDS
    meant = None if embedder is None else _meaning(lines, questions, embedder)
    if meant is not None:
        bar = TOPIC_MIN_SCORE
        scores = [
            [word + near for word, near in zip(*pair, strict=True)]
            for pair in zip(scores, meant, strict=True)
        ]
    return [_best_by_note(notes, one) for one in scores], bar


def _note_scores(
    notes: Sequence[_Note], question: str, embedder: Embedder | None
) -> tuple[list[float], float]:
    """`_scores` for one question."""
    [scores], bar = _scores(notes, [question], embedder)
    return scores, bar


def _best_by_note(notes: Sequence[_Note], scores: Sequence[float]) -> list[float]:
    best: list[float] = []
    start = 0
    for note in notes:
        best.append(max(scores[start : start + len(note.lines)], default=0.0))
        start += len(note.lines)
    return best


def _notes_block(alias: str, note: _Note) -> str:
    return f"<notes>\n{_head(alias, note.meeting)}\n{as_data(note.text)}\n</notes>"


def note_evidence(
    conn: sqlite3.Connection,
    meetings: Sequence[Mapping[str, Any]],
    question: str,
    embedder: Embedder | None,
    budget: int = EVIDENCE_TOKENS,
) -> Evidence | None:
    """The notes of `meetings` that answer a topic question, as <notes> blocks headed "[m:k]
    {title} · {date} · with {name}" (`_head`), m:1 the newest. None when no point or record line
    reaches its bar (`_note_scores`): no note covers the topic, and no model call follows. All
    the notes are read when they fit `budget` (less than EVIDENCE_TOKENS when passages take some
    of it); otherwise the best ones, best first, each whole, while they fit (a note that would
    not fit is passed over)."""
    notes = _notes(conn, meetings)
    scores, bar = _note_scores(notes, question, embedder)
    if max(scores, default=0.0) < bar:
        log.info("evidence_read", source="notes", searched=len(meetings), read=0, found=False)
        return None
    evidence = _read_notes(notes, scores, budget, searched=len(meetings))
    log.info(
        "evidence_read", source="notes", searched=len(meetings), read=evidence.read, found=True
    )
    return evidence


def _read_notes(
    notes: Sequence[_Note], scores: Sequence[float], budget: int, *, searched: int
) -> Evidence:
    """The best notes, best first, each whole, while they fit `budget`, numbered m:1 the
    newest."""
    widest = f"m:{len(notes)}"  # a block's size is counted before its number is known
    used = 0
    chosen: list[int] = []
    for i in sorted(range(len(notes)), key=lambda i: -scores[i]):  # ties: in the given order
        cost = estimate_tokens(_notes_block(widest, notes[i])) + 1  # and the blank line after
        if used + cost <= budget:
            chosen.append(i)
            used += cost
    chosen.sort(key=lambda i: (-_started(notes[i].meeting), i))
    aliases: dict[str, str] = {}
    texts: dict[str, str] = {}
    blocks: list[str] = []
    for k, i in enumerate(chosen, start=1):
        alias = f"m:{k}"
        aliases[alias] = str(notes[i].meeting["id"])
        texts[alias] = notes[i].text
        blocks.append(_notes_block(alias, notes[i]))
    return Evidence(
        source="notes",
        text="\n\n".join(blocks),
        aliases=aliases,
        texts=texts,
        meeting_of=dict(aliases),
        read=len(chosen),
        searched=searched,
    )


def _lines_block(
    alias: str,
    meeting: Mapping[str, Any],
    utterances: Sequence[Utterance],
    chosen: set[str],
    first: int,
) -> tuple[str, list[tuple[str, Utterance]]]:
    """A meeting's chosen lines as a <lines> block under its head (`_head`), in time order,
    numbered from u:{first}, with an ellipsis where lines are left out between them; and each
    line's alias. The numbering skips NEARBY at each ellipsis, so the nearby check, which goes by
    number, never reaches across left-out lines."""
    rows = [_head(alias, meeting)]
    numbered: list[tuple[str, Utterance]] = []
    skipped = False
    number = first
    for u in sorted(utterances, key=lambda u: (u.start_ms, u.seq)):
        if u.id not in chosen:
            skipped = bool(numbered)
            continue
        if skipped:
            rows.append(ELLIPSIS)
            skipped = False
            number += NEARBY
        line_alias = f"u:{number}"
        number += 1
        numbered.append((line_alias, u))
        label = speaker_label(u.channel, u.origin)
        rows.append(f"[{line_alias}] [{format_ms(u.start_ms)}] {label}: {_one_line(u.text)}")
    return "<lines>\n" + "\n".join(rows) + "\n</lines>", numbered


def _utterances(store: MeetingStore, meeting_id: str) -> list[Utterance]:
    version = store.current_transcript_version(meeting_id)
    # what Evra said in a talk is no evidence of anything
    return [u for u in store.utterances(version) if u.origin != "evra"] if version else []


def _pick_lines(
    conn: sqlite3.Connection,
    meetings: Sequence[Mapping[str, Any]],
    score_of: Mapping[str, float],
    question: str,
    embedder: Embedder | None,
    budget: int,
    within: int | None,
) -> list[_Lines]:
    """The lines that best match the question (A12's window search) in the DETAIL_MEETINGS
    meetings with the best `score_of` (ties go to the given order), newest first; a meeting with
    none is left out. Each has DETAIL_WINDOW_TOKENS of lines, or a DETAIL_MEETINGS share of
    `budget` when that is less. With `within` (beside passages) the meetings picked share that,
    or `budget` when that is less, with their heads and tags counted, so the blocks never take
    more; still at most DETAIL_WINDOW_TOKENS of lines each."""
    ranked = sorted(range(len(meetings)), key=lambda i: -score_of.get(str(meetings[i]["id"]), 0.0))
    picked = sorted(ranked[:DETAIL_MEETINGS], key=lambda i: (-_started(meetings[i]), i))
    store = MeetingStore(conn)
    found: list[_Lines] = []
    window = min(DETAIL_WINDOW_TOKENS, budget // DETAIL_MEETINGS)
    for i in picked:
        utterances = _utterances(store, str(meetings[i]["id"]))
        if within is not None:
            bare, _ = _lines_block("m:100", meetings[i], (), set(), 1)  # with no line in it
            room = min(within, budget) // len(picked)
            room -= estimate_tokens(bare) + 1  # and the blank line after
            window = min(DETAIL_WINDOW_TOKENS, room)
        chosen = excerpt_ids(utterances, question, window, embedder=embedder)
        if chosen:
            found.append(_Lines(meetings[i], utterances, chosen))
    return found


def _read_lines(picked: Sequence[_Lines], heads: Mapping[str, str], *, searched: int) -> Evidence:
    """The picked lines as <lines> blocks, each headed with its meeting's number in `heads`, the
    lines numbered from u:1 across all of them, skipping NEARBY at each ellipsis and each new
    block (`_lines_block`)."""
    aliases: dict[str, str] = {}
    texts: dict[str, str] = {}
    meeting_of: dict[str, str] = {}
    blocks: list[str] = []
    first = 1
    for lines in picked:
        meeting_id = str(lines.meeting["id"])
        block, numbered = _lines_block(
            heads[meeting_id], lines.meeting, lines.utterances, lines.chosen, first
        )
        first = int(numbered[-1][0][2:]) + 1 + NEARBY
        blocks.append(block)
        for alias, u in numbered:
            aliases[alias] = u.id
            texts[alias] = u.text
            meeting_of[alias] = meeting_id
    return Evidence(
        source="lines",
        text="\n\n".join(blocks),
        aliases=aliases,
        texts=texts,
        meeting_of=meeting_of,
        read=len(blocks),
        searched=searched,
    )


def _numbered(picked: Sequence[_Lines], taken: Mapping[str, str]) -> dict[str, str]:
    """Each picked meeting's number, by its id: the one in `taken` when it has one there,
    otherwise the next free one."""
    heads = dict(taken)
    for lines in picked:
        heads.setdefault(str(lines.meeting["id"]), f"m:{len(heads) + 1}")
    return heads


def _score_of(notes: Sequence[_Note], scores: Sequence[float]) -> dict[str, float]:
    return {str(n.meeting["id"]): score for n, score in zip(notes, scores, strict=True)}


def line_evidence(
    conn: sqlite3.Connection,
    meetings: Sequence[Mapping[str, Any]],
    question: str,
    embedder: Embedder | None,
    budget: int = EVIDENCE_TOKENS,
    *,
    within: int | None = None,
) -> Evidence | None:
    """The lines that answer a detail question, from the meetings whose notes score best for it
    (a meeting with no note scores 0), within `budget` (`_pick_lines`). `within`, given beside
    passages, is the most they may take when no note reaches the topic bar: the question is then
    hardly about a meeting. When one does, the lines get all of `budget`. <lines> blocks headed
    as notes are (`_head`), m:1 the newest (`_read_lines`). None when no window scores above 0."""
    notes = _notes(conn, meetings)
    scores, bar = _note_scores(notes, question, embedder)
    if within is not None and max(scores, default=0.0) >= bar:
        within = budget
    score_of = _score_of(notes, scores)
    picked = _pick_lines(conn, meetings, score_of, question, embedder, budget, within)
    read, found = len(picked), bool(picked)
    log.info("evidence_read", source="lines", searched=len(meetings), read=read, found=found)
    if not found:
        return None
    return _read_lines(picked, _numbered(picked, {}), searched=len(meetings))


def question_parts(question: str) -> list[str]:
    """The parts of a question that asks more than one thing ("How long did the outage last, and
    what credit does the agreement give?"), in order, without those under PART_WORDS words; none
    when that leaves fewer than two: the question is not split."""
    parts = [p for p in _PART_END.split(question) if len(p.split()) >= PART_WORDS]
    return parts if len(parts) > 1 else []


def part_evidence(
    conn: sqlite3.Connection,
    meetings: Sequence[Mapping[str, Any]],
    question: str,
    embedder: Embedder | None,
    budget: int,
    *,
    wider: Sequence[Mapping[str, Any]] | None = None,
) -> Evidence | None:
    """The meeting half of a question whose passages were found but which misses the topic bar
    as a whole, because its other half is about a document. The parts (`question_parts`) are held
    to the same bar over `meetings`, and the best that passes gives the evidence: its notes and
    its best lines (`_part_read`). When none does, the whole question and then its best part are
    held to it over the `wider` meetings, if given. None when nothing passes."""
    parts = question_parts(question)
    looks: list[tuple[Sequence[Mapping[str, Any]], list[str]]] = [(meetings, [])]
    if wider is not None:
        looks.append((wider, [question]))
    for scope, whole in looks:
        asked = [*whole, *parts]
        notes = _notes(conn, scope) if asked else []
        if not notes:
            continue
        scored, bar = _scores(notes, asked, embedder)
        ranked = list(zip(asked, scored, strict=True))
        first = len(whole)
        ranked[first:] = sorted(ranked[first:], key=lambda r: -max(r[1]))  # ties: in order
        for part, scores in ranked:
            if max(scores) >= bar:
                return _part_read(conn, scope, notes, scores, part, embedder, budget)
    return None


def _part_read(
    conn: sqlite3.Connection,
    meetings: Sequence[Mapping[str, Any]],
    notes: Sequence[_Note],
    scores: Sequence[float],
    part: str,
    embedder: Embedder | None,
    budget: int,
) -> Evidence | None:
    """The best notes for `part` and, after them, its best lines, so a fact only a transcript
    holds is there; a meeting has one number in both. The lines take PART_LINES_TOKENS at most
    and the notes the rest of `budget`. When no note fits beside the lines the notes come alone,
    and when none fits at all the lines do; None when there are none either."""
    searched, score_of = len(meetings), _score_of(notes, scores)
    picked = _pick_lines(conn, meetings, score_of, part, embedder, budget, PART_LINES_TOKENS)
    lines = _read_lines(picked, _numbered(picked, {}), searched=searched)
    # with the blank line before them, and a token a block for a longer number than m:1
    cost = estimate_tokens(lines.text) + 1 + len(picked)
    evidence = _read_notes(notes, scores, budget - cost, searched=searched)
    if evidence.read and picked:
        numbers = {meeting_id: alias for alias, meeting_id in evidence.aliases.items()}
        lines = _read_lines(picked, _numbered(picked, numbers), searched=searched)
        evidence = replace(
            evidence,
            text=f"{evidence.text}\n\n{lines.text}",
            aliases={**evidence.aliases, **lines.aliases},
            texts={**evidence.texts, **lines.texts},
            meeting_of={**evidence.meeting_of, **lines.meeting_of},
        )
    elif not evidence.read:
        evidence = _read_notes(notes, scores, budget, searched=searched)
        evidence = evidence if evidence.read else lines
    found = evidence.read > 0
    log.info(
        "evidence_read",
        source=evidence.source,
        searched=searched,
        read=evidence.read,
        lines=len({m for a, m in evidence.meeting_of.items() if a.startswith("u:")}),
        found=found,
    )
    return evidence if found else None


def _passages_block(hits: Sequence[Hit]) -> str:
    """The <passages> block: each hit headed "[d:k] {name} · {place}", d:1 the best, then its
    text, made inert as all evidence is."""
    passages = [
        f"[d:{k}] {_one_line(h.name)} · {_one_line(place(h.ext, h.page, h.heading, h.part))}\n"
        f"{as_data(h.text)}"
        for k, h in enumerate(hits, start=1)
    ]
    return "<passages>\n" + "\n\n".join(passages) + "\n</passages>"


def fit_passages(hits: Sequence[Hit]) -> list[Hit]:
    """The hits, best first, whose block fits PASSAGE_TOKENS: the lowest-ranked go first."""
    for n in range(len(hits), 0, -1):
        if estimate_tokens(_passages_block(hits[:n])) + 1 <= PASSAGE_TOKENS:
            return list(hits[:n])
    return []


def passage_cost(hits: Sequence[Hit]) -> int:
    """The tokens the <passages> block of `hits` takes from EVIDENCE_TOKENS (with the blank line
    before it), once fitted: at most PASSAGE_TOKENS, 0 with no hit."""
    fitted = fit_passages(hits)
    return estimate_tokens(_passages_block(fitted)) + 1 if fitted else 0


def _title(hit: Hit) -> str:
    """What the check is told a passage is called: its file's name without the extension, and its
    heading. A point citing the passage may name it so; the title backs nothing it says. The
    extension is told apart (`Hit.ext`): it backs a name ("the Handbook PDF"), never a number."""
    return f"{Path(hit.name).stem} · {hit.heading}"


def with_passages(
    evidence: Evidence | None, hits: Sequence[Hit], *, searched: int, documents: int
) -> Evidence | None:
    """The meetings' evidence with the passages found in `documents` documents after it, as one
    <passages> block (`_passages_block`, cut to fit PASSAGE_TOKENS); None when the meetings gave
    none and no passage was found. Passages alone are source "passages", with `searched` the
    meetings searched. A passage's text is checked as a note's is; it has no meeting."""
    fitted = fit_passages(hits)
    if evidence is None and not fitted:
        return None
    passages = {f"d:{k}": h for k, h in enumerate(fitted, start=1)}
    found = {alias: h.chunk_id for alias, h in passages.items()}
    texts = {alias: h.text for alias, h in passages.items()}
    if evidence is None:
        return Evidence(
            source="passages",
            text=_passages_block(fitted),
            aliases=found,
            texts=texts,
            meeting_of={},
            read=0,
            searched=searched,
            passages=passages,
            documents=documents,
        )
    if not fitted:
        return replace(evidence, documents=documents)
    return replace(
        evidence,
        text=f"{evidence.text}\n\n{_passages_block(fitted)}",
        aliases={**evidence.aliases, **found},
        texts={**evidence.texts, **texts},
        passages=passages,
        documents=documents,
    )


def _now(now: datetime) -> str:
    """<now> as the plan call reads it (A14): "2026-11-27 Fri 17:00"."""
    weekday = long_date(now.date())[:3]  # the long date starts with the weekday's name
    return f"<now>{now:%Y-%m-%d} {weekday} {now:%H:%M}</now>"


def _messages(
    system: str, turns: Sequence[Turn], evidence: Evidence, question: str, now: datetime
) -> tuple[list[ChatMessage], str]:
    """The system block, the earlier turns, then one user message: the evidence, the time now,
    A15's task with its schema, A25's when the evidence has passages, and the question. With no
    passage the messages are exactly those before documents (a pinned test holds them). Only the
    last message changes between two questions on the same turns, so Ollama reuses the rest."""
    a15 = load_part("a15_answer")
    parts = [
        evidence.text,
        _now(now),
        "",
        a15.render(schema=json.dumps(AssistantAnswer.model_json_schema(), separators=(",", ":"))),
        "",
    ]
    version = f"{load_part('a20_meetings').version}+{a15.version}"
    if evidence.passages:
        a25 = load_part("a25_passages")
        parts += [a25.render(), ""]
        version = f"{version}+{a25.version}"
    last = "\n".join([*parts, f"<question>\n{as_data(question)}\n</question>"])
    return compose(system, turns, last).messages, version


def _point(checked: CheckedBullet, evidence: Evidence) -> Point:
    """A kept point with the meetings, the lines and the passages it cites: each once, in
    order. A passage has no meeting, and a note's alias is no line."""
    cited = checked.citations  # aliases, as the check was given them
    meetings = tuple(
        dict.fromkeys(evidence.meeting_of[a] for a in cited if a in evidence.meeting_of)
    )
    lines = tuple(dict.fromkeys(evidence.aliases[a] for a in cited if a.startswith("u:")))
    passages = tuple(
        dict.fromkeys(_cited(evidence.passages[a]) for a in cited if a in evidence.passages)
    )
    return Point(checked.text, meetings, lines, passages)


def _cited(hit: Hit) -> CitedPassage:
    return CitedPassage(
        hit.document_id, hit.chunk_id, hit.name, hit.ext, hit.page, hit.heading, hit.part
    )


def answer_grounded(
    provider: LlmProvider,
    *,
    model: str,
    system: str,
    turns: Sequence[Turn],
    evidence: Evidence,
    question: str,
    now: datetime,
    people: Sequence[str],
    cancel: Cancel,
) -> GroundedResult:
    """One A15 JSON call on the evidence (with A25 when it has passages), then every point
    checked against the notes, lines or passages it cites (`people`, the names of who the
    meetings were with, may be said without a line saying them). Notes and passages stand
    alone, so a name or number in another never counts (nearby=0 with no lines); a line's
    neighbours do, and only lines are ever a line's neighbours (near_prefix "u:"). A point may
    cite meetings and passages together, and may name a document it cites (`_title`).
    "not_found" when the model finds nothing, "unchecked" when no point passes. A cut-off reply
    raises NoteCutOff, invalid JSON gets one A9 repair, and a stop raises LlmCancelled."""
    messages, version = _messages(system, turns, evidence, question, now)
    reply = chat_structured(
        provider,
        model,
        messages,
        AssistantAnswer,
        max_output_tokens=ANSWER_OUTPUT_TOKENS,
        invalid_event="assistant_json_invalid",
        reply_tokens=ANSWER_OUTPUT_TOKENS,
        cancel=cancel,
    )
    if reply.repair_version:
        version = f"{version}+{reply.repair_version}"
    answer = reply.value
    points: list[Point] = []
    dropped: Counter[str] = Counter()
    state: AnswerState = "not_found"
    if answer.found and answer.points:
        grounder = Grounder(
            aliases={alias: alias for alias in evidence.texts},
            utterance_text=evidence.texts,
            people=people,
            nearby=NEARBY if any(a.startswith("u:") for a in evidence.texts) else 0,
            near_prefix="u:",
            titles={alias: _title(hit) for alias, hit in evidence.passages.items()},
            kinds={alias: hit.ext for alias, hit in evidence.passages.items()},
        )
        for checked, reason in grounder.check_all(answer.points):
            if checked is None:
                dropped[reason] += 1
            else:
                points.append(_point(checked, evidence))
        state = "answered" if points else "unchecked"
    removed = sum(dropped.values())
    log.info(
        "grounded_answered",
        source=evidence.source,
        state=state,
        kept=len(points),
        dropped=removed,
        reasons=dict(dropped),
        read=evidence.read,
        searched=evidence.searched,
        passages=len(evidence.passages),
        documents=evidence.documents,
        seconds=round(reply.seconds, 2),
        cached_tokens=reply.cached_tokens,
    )
    return GroundedResult(
        state=state,
        points=tuple(points),
        read=evidence.read,
        searched=evidence.searched,
        source=evidence.source,
        dropped=removed,
        prompt_version=version,
        tokens_in=reply.tokens_in,
        tokens_out=reply.tokens_out,
        cached_tokens=reply.cached_tokens,
        seconds=reply.seconds,
    )


def catch_up(
    provider: LlmProvider,
    conn: sqlite3.Connection,
    *,
    model: str,
    person: Person,
    llm: LlmSettings,
    cancel: Cancel,
) -> GroundedResult:
    """Catch me up on `person`: the prep brief (A13 v3) unchanged, over the notes of their newest
    1:1s that have one, its points citing those meetings. Someone with no note yet gives
    "not_found" with nothing searched, and no call is made."""
    sources = brief_sources(conn, person)
    if not sources:
        log.info("catch_up_answered", state="not_found", notes=0)
        return GroundedResult(
            state="not_found",
            points=(),
            read=0,
            searched=0,
            source="notes",
            dropped=0,
            prompt_version="",
            tokens_in=0,
            tokens_out=0,
            cached_tokens=0,
            seconds=0.0,
        )
    brief = write_brief(
        provider,
        model=model,
        person=person.name,
        sources=sources,
        settings=brief_settings(llm),
        cancel=cancel,
    )
    meeting_of = {source.alias: source.meeting_id for source in brief.sources}
    points = tuple(
        Point(p.text, tuple(dict.fromkeys(meeting_of[a] for a in p.citations)), ())
        for p in brief.points
    )
    state: AnswerState = "answered" if brief.state == "written" else "unchecked"
    log.info("catch_up_answered", state=state, notes=len(sources), kept=len(points))
    return GroundedResult(
        state=state,
        points=points,
        read=len(sources),
        searched=len(sources),
        source="notes",
        dropped=brief.dropped,
        prompt_version=brief.prompt_version,
        tokens_in=brief.tokens_in,
        tokens_out=brief.tokens_out,
        cached_tokens=brief.cached_tokens,
        seconds=brief.seconds,
    )
