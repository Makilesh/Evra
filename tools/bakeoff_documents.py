"""Document search's bake-off (Phase 2, task 13). It builds four made-up documents
(tools/documents_specs.py) with tools/document_files.py, reads them as the app does, and asks the
forty questions. Each run works in a folder of its own under private/scratch/documents/bakeoff/,
laid out as a data folder. Scores are counts, never percentages.

    uv run python tools/bakeoff_documents.py --check                          (no Ollama)
    uv run python tools/bakeoff_documents.py --retrieval [--size 1600 1000]   (embedding model)
    uv run python tools/bakeoff_documents.py --answers gemma4:12b             (needs Ollama)
        [--only c02 c04] [--save private/scratch/documents/answers.json]
    uv run python tools/bakeoff_documents.py --speed                          (embedding model)

--answers prints each point the check dropped, with its reason and what it cites. --save also
writes each question's plan, evidence, note scores (and those of the part of it that gave the
evidence, if one did) and the model's points before the check; its file must be under private/.
"""

from __future__ import annotations

import argparse
import functools
import json
import logging
import statistics
import sys
import textwrap
import time
from collections import Counter
from collections.abc import Iterator, Mapping, Sequence
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import structlog

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # `tools` when run as a script

from evra.assistant import grounded as grounded_module
from evra.assistant import reply as reply_module
from evra.assistant.grounded import Evidence, GroundedResult, fit_passages
from evra.assistant.plan import CheckedPlan, plan_to_json
from evra.assistant.reply import Deps, Outcome, Request, run_reply
from evra.config import LlmSettings
from evra.console import safe_console
from evra.documents import reader as reader_module
from evra.documents import search as search_module
from evra.documents.extract import Section, extract
from evra.documents.passages import PASSAGE_CHARS, cut, place
from evra.llm.cancel import Cancel
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import LlmError, LlmProvider
from evra.llm.schemas import AssistantAnswer, NoteBullet
from evra.notes.semantic import Embedder
from evra.notes.structured import Structured
from evra.notes.validate import CheckedBullet, Grounder
from evra.paths import AppPaths
from evra.services.assistant_reply import assistant_settings
from evra.services.documents import DocumentService
from evra.store.chats import MemoryChats
from evra.store.db import connect
from evra.store.documents import DocumentStore
from evra.store.migrate import migrate
from tools.assistant_fixture import FIXTURE, NOW, load_fixture, shares_keywords
from tools.document_files import make_docx, make_pdf, make_pptx
from tools.documents_specs import (
    CONTRACT,
    CONTRACT_PAGES,
    DECK,
    DECK_SLIDES,
    HANDBOOK,
    HANDBOOK_TEXT,
    QUESTIONS,
    SPEC,
    SPEC_BLOCKS,
    Question,
)

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "private"
RUNS = PRIVATE / "scratch" / "documents" / "bakeoff"
DOCUMENTS = (CONTRACT, DECK, SPEC, HANDBOOK)
SIZES = (PASSAGE_CHARS, 1000)
COUNTS = {"document": 25, "meetings": 10, "absent": 5}
PDF_LINE = 80  # make_pdf cuts a page's text every 80 characters
FLOORS = tuple(n / 100 for n in range(20, 81))
HITS_TARGET = 22  # of 25 (the plan's targets)
EMPTY_TARGET = 4  # of 5


def flat(text: str) -> str:
    return " ".join(text.split())


def _pdf_page(text: str) -> str:
    """The page wrapped between words, each line padded to make_pdf's line length, so that its
    cut every 80 characters falls between lines and never inside a word."""
    lines = textwrap.wrap(flat(text), PDF_LINE, break_long_words=False, break_on_hyphens=False)
    return "".join(line.ljust(PDF_LINE) for line in lines)


def build_documents(folder: Path) -> list[Path]:
    """The four made-up documents, written into `folder`, in DOCUMENTS' order."""
    folder.mkdir(parents=True, exist_ok=True)
    handbook = folder / HANDBOOK
    handbook.write_text(HANDBOOK_TEXT, encoding="utf-8", newline="\n")
    return [
        make_pdf(folder / CONTRACT, [_pdf_page(page) for page in CONTRACT_PAGES]),
        make_pptx(folder / DECK, DECK_SLIDES),
        make_docx(folder / SPEC, SPEC_BLOCKS),
        handbook,
    ]


def _fixture_words() -> dict[str, str]:
    """Each fixture meeting's lines, note and records, as one text by its key."""
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    out: dict[str, str] = {}
    for m in fixture["meetings"]:
        note = m["note"]
        bullets = [*note["summary"], *(p for s in note["sections"] for p in s["points"])]
        parts = [*m["utterances"], *bullets, *m["items"]]
        out[m["key"]] = " ".join(str(p["text"]) for p in parts)
    return out


def check(folder: Path, questions: Sequence[Question] = QUESTIONS) -> list[str]:
    """What is wrong with the specs; empty when they are well formed. Builds the documents in
    `folder` and reads them back as the app would, so an answer must survive that."""
    problems: list[str] = []
    sections: dict[str, list[Section]] = {}
    for path in build_documents(folder):
        sections[path.name] = extract(path, path.suffix[1:]).sections
    for name, want in ((CONTRACT, 12), (DECK, 15)):
        got = len(sections[name])
        if got != want:
            problems.append(f"{name}: {got} pages, not {want}")

    counts = Counter(str(q.group) for q in questions)
    for group, want in COUNTS.items():
        if counts[group] != want:
            problems.append(f"{counts[group]} {group} questions, not {want}")
    for key, n in Counter(q.key for q in questions).items():
        if n > 1:
            problems.append(f"{key}: used {n} times")

    meetings = _fixture_words()
    everything = " ".join(
        flat(f"{s.heading} {s.text}") for found in sections.values() for s in found
    ).lower()
    for q in questions:
        if q.group == "document" and (q.document is None or q.answer is None):
            problems.append(f"{q.key}: needs a document and an answer")
        if q.group == "absent" and (q.document or q.answer or q.meetings):
            problems.append(f"{q.key}: an absent question names nothing")
        if q.group == "absent" and not q.never:
            problems.append(f"{q.key}: needs phrases no document holds")
        for phrase in q.never:
            if phrase.lower() in everything:
                problems.append(f"{q.key}: a document holds {phrase!r}")
        if q.group == "meetings":
            if not q.meetings or not q.keywords:
                problems.append(f"{q.key}: needs meetings and keywords")
            elif unknown := [m for m in q.meetings if m not in meetings]:
                problems.append(f"{q.key}: no meeting {', '.join(unknown)}")
            elif not shares_keywords(" ".join(meetings[m] for m in q.meetings), q.keywords):
                problems.append(f"{q.key}: its meetings don't hold its keywords")
        if (q.document is None) != (q.answer is None):
            problems.append(f"{q.key}: a document and an answer go together")
        if q.document is None or q.answer is None:
            continue
        if q.document not in sections:
            problems.append(f"{q.key}: no document {q.document}")
            continue
        for size in SIZES:  # whole in one passage, at each size measured
            passages = cut(sections[q.document], size=size)
            if not any(q.answer in flat(p.text) for p in passages):
                problems.append(f"{q.key}: {q.answer!r} is in no {size}-character passage")
    return problems


@contextmanager
def passage_size(size: int) -> Iterator[None]:
    """The reader cutting passages of `size` characters; PASSAGE_CHARS itself is not changed."""
    names = vars(reader_module)  # the reader calls its own `cut` with no size
    real = names["cut"]
    names["cut"] = functools.partial(real, size=size)
    try:
        yield
    finally:
        names["cut"] = real


@contextmanager
def floor_at(floor: float) -> Iterator[None]:
    """Search keeping only passages of at least this cosine."""
    real = search_module.PASSAGE_MIN_COSINE
    search_module.PASSAGE_MIN_COSINE = floor
    try:
        yield
    finally:
        search_module.PASSAGE_MIN_COSINE = real


def open_library(
    root: Path, llm: LlmSettings, provider: LlmProvider, *, size: int = PASSAGE_CHARS
) -> DocumentService:
    """A data folder at `root` with the four documents added and read, as the app does it, on
    this thread. Every document must be embedded: words alone would not measure the search."""
    paths = AppPaths.under(root)
    paths.ensure()
    with closing(connect(paths.db_path)) as conn:
        migrate(conn)
    service = DocumentService(
        paths=paths,
        emit=lambda event, payload: None,
        llm=lambda: llm,
        recording_busy=lambda: False,
        note_busy=lambda: False,
        provider_factory=lambda settings: provider,
        start_reader=False,
    )
    added = service.add([str(p) for p in build_documents(root / "files")])
    if added["refused"]:
        raise RuntimeError(f"documents refused: {added['refused']}")
    with passage_size(size):
        for doc_id in added["added"]:
            with closing(connect(paths.db_path)) as conn:
                doc = DocumentStore(conn).get(doc_id)
            assert doc is not None
            service.reader.read_one(doc)
    with closing(connect(paths.db_path)) as conn:
        unread = [
            d.name
            for d in DocumentStore(conn).list()
            if d.state != "ready" or d.embed_model != llm.embedding_model
        ]
    if unread:
        raise RuntimeError(f"not read and embedded (is Ollama up?): {', '.join(unread)}")
    return service


def _new_run(name: str) -> Path:
    return RUNS / f"{time.strftime('%Y%m%d-%H%M%S')}-{name}"


@dataclass(frozen=True)
class FloorScore:
    floor: float
    hits: int  # document questions whose right passage is kept
    empties: int  # absent questions with no passage kept


def best_floor(scores: Sequence[FloorScore]) -> tuple[FloorScore, bool]:
    """The floor to use, and whether it meets the targets: among the floors that do, the most
    empties and then the most hits; with none, the most of both together. Of equal floors, the
    middle one, which has the most room on either side."""
    meeting = [s for s in scores if s.hits >= HITS_TARGET and s.empties >= EMPTY_TARGET]

    def rank(s: FloorScore) -> tuple[int, int]:
        return (s.empties, s.hits) if meeting else (s.hits + s.empties, s.empties)

    pool = meeting or list(scores)
    top = max(rank(s) for s in pool)
    tied = [s for s in pool if rank(s) == top]
    return tied[len(tied) // 2], bool(meeting)


def is_right(question: Question, name: str, text: str) -> bool:
    return name == question.document and str(question.answer) in flat(text)


def measure_floor(
    service: DocumentService, embedder: Embedder, floor: float
) -> tuple[FloorScore, list[str]]:
    """The score at one floor, over the passages an answer would be given (fit_passages), and
    the keys of the questions it gets wrong."""
    hits = empties = 0
    misses: list[str] = []
    with floor_at(floor):
        for q in QUESTIONS:
            if q.group == "meetings":
                continue
            kept = fit_passages(service.index.search(q.text, embedder))
            # a failed embed falls back to words with only an info line, which is hidden here
            if any(h.cosine is None for h in kept):
                raise RuntimeError(f"{q.key}: the question was not embedded (is Ollama up?)")
            if q.group == "absent":
                right = not kept
                empties += right
            else:
                right = any(is_right(q, h.name, h.text) for h in kept)
                hits += right
            if not right:
                misses.append(q.key)
    return FloorScore(floor, hits, empties), misses


def run_retrieval(
    sizes: Sequence[int], base: LlmSettings, provider: LlmProvider | None = None
) -> int:
    llm = assistant_settings(base)
    provider = provider or OllamaProvider(llm)
    current = search_module.PASSAGE_MIN_COSINE
    for size in sizes:
        root = _new_run(f"retrieval-{size}")
        service = open_library(root, llm, provider, size=size)
        embedder = Embedder(provider, llm.embedding_model)
        measured = [measure_floor(service, embedder, f) for f in FLOORS]
        best, met = best_floor([score for score, _ in measured])
        with closing(connect(AppPaths.under(root).db_path)) as conn:
            passages = len(DocumentStore(conn).vectors(llm.embedding_model)[0])
        print(f"== passages of {size} characters ({passages}), {llm.embedding_model}")
        for title, (score, misses) in (
            (f"current floor {current:.2f}", measure_floor(service, embedder, current)),
            (f"best floor {best.floor:.2f}", measured[FLOORS.index(best.floor)]),
        ):
            print(f"{title}: hits {score.hits}/25, empties {score.empties}/5")
            print(f"  wrong: {' '.join(misses) or 'none'}")
        if not met:
            print(f"  no floor gives hits >= {HITS_TARGET}/25 with empties >= {EMPTY_TARGET}/5")
        for score, _ in measured[::5]:
            print(f"  floor {score.floor:.2f}: hits {score.hits}, empties {score.empties}")
        with floor_at(-1.0):
            for q in QUESTIONS:
                if q.group == "meetings":
                    continue
                found = service.index.search(q.text, embedder)
                if q.group == "absent":
                    cosines = [h.cosine for h in found if h.cosine is not None]
                    label = "nearest of those found"
                else:
                    cosines = [
                        h.cosine
                        for h in found
                        if h.cosine is not None and is_right(q, h.name, h.text)
                    ]
                    label = "right passage"
                print(f"  {q.key} {label} {f'{max(cosines):.3f}' if cosines else '-'}")
    return 0


@dataclass
class Watched:
    """What one reply did on the way to its outcome; None or empty for a step it never took."""

    plan: CheckedPlan | None = None
    note_scores: dict[str, float] | None = None  # by meeting id
    note_bar: float = 0.0  # what a topic's best note must reach, and the part's below
    part: str | None = None  # the part of the question that gave the evidence, when one did
    part_scores: dict[str, float] | None = None  # and its note scores, by meeting id
    evidence: Evidence | None = None
    reply: AssistantAnswer | None = None  # as the model wrote it, before the check
    repaired: bool = False  # its first reply was not valid JSON (a point with no citation, say)
    verdicts: list[tuple[NoteBullet, CheckedBullet | None, str]] = field(default_factory=list)


@contextmanager
def watching() -> Iterator[Watched]:
    """A reply watched from here, by standing in front of the functions it calls and passing
    everything through unchanged: the app itself neither keeps nor logs a dropped point."""
    seen = Watched()
    reply_names, grounded_names = vars(reply_module), vars(grounded_module)
    real_plan, real_answer = reply_names["make_plan"], reply_names["answer_grounded"]
    real_scores, real_call = grounded_names["_note_scores"], grounded_names["chat_structured"]
    real_part = grounded_names["_part_read"]

    def by_meeting(notes: Sequence[Any], scores: Sequence[float]) -> dict[str, float]:
        return {str(n.meeting["id"]): score for n, score in zip(notes, scores, strict=True)}

    def make_plan(*args: Any, **kw: Any) -> CheckedPlan:
        plan: CheckedPlan = real_plan(*args, **kw)
        seen.plan = plan
        return plan

    def note_scores(notes: Sequence[Any], *args: Any) -> tuple[list[float], float]:
        scores: list[float]
        scores, seen.note_bar = real_scores(notes, *args)
        seen.note_scores = by_meeting(notes, scores)
        return scores, seen.note_bar

    def part_read(
        conn: Any, meetings: Any, notes: Any, scores: Any, part: str, *args: Any
    ) -> Evidence | None:
        evidence: Evidence | None = real_part(conn, meetings, notes, scores, part, *args)
        if evidence is not None:
            seen.part, seen.part_scores = part, by_meeting(notes, scores)
        return evidence

    def answer_grounded(*args: Any, **kw: Any) -> GroundedResult:
        seen.evidence = kw["evidence"]
        result: GroundedResult = real_answer(*args, **kw)
        return result

    def chat_structured(*args: Any, **kw: Any) -> Structured[AssistantAnswer]:
        reply: Structured[AssistantAnswer] = real_call(*args, **kw)
        seen.reply, seen.repaired = reply.value, reply.repaired
        return reply

    class WatchedGrounder(Grounder):
        def check_all(
            self, bullets: Sequence[NoteBullet]
        ) -> list[tuple[CheckedBullet | None, str]]:
            verdicts = super().check_all(bullets)
            seen.verdicts = [(b, *v) for b, v in zip(bullets, verdicts, strict=True)]
            return verdicts

    reply_names.update(make_plan=make_plan, answer_grounded=answer_grounded)
    grounded_names.update(
        _note_scores=note_scores,
        _part_read=part_read,
        chat_structured=chat_structured,
        Grounder=WatchedGrounder,
    )
    try:
        yield seen
    finally:
        reply_names.update(make_plan=real_plan, answer_grounded=real_answer)
        grounded_names.update(
            _note_scores=real_scores,
            _part_read=real_part,
            chat_structured=real_call,
            Grounder=Grounder,
        )


def _cited_as(citation: str, evidence: Evidence | None, keys: Mapping[str, str]) -> str:
    """A citation as the model gave it, then what it names; alone when it names nothing."""
    if evidence is not None and (hit := evidence.passages.get(citation)) is not None:
        return f"{citation} {hit.name} · {place(hit.ext, hit.page, hit.heading, hit.part)}"
    if evidence is not None and (meeting := evidence.meeting_of.get(citation)) is not None:
        return f"{citation} {keys.get(meeting, meeting)}"
    return citation


def _record(
    outcome: Outcome, seconds: float, seen: Watched, keys: Mapping[str, str]
) -> dict[str, Any]:
    """One reply as --save writes it, meetings and people by their fixture keys."""

    def named(ids: Sequence[str]) -> list[str]:
        return [keys.get(i, i) for i in ids]

    def scored(scores: Mapping[str, float]) -> dict[str, float]:
        return {keys.get(m, m): round(score, 3) for m, score in scores.items()}

    plan = evidence = notes = part = None
    if seen.plan is not None:
        plan = plan_to_json(seen.plan)
        plan["labels"] = named(plan.pop("person_ids"))
        plan["meetings"] = named(plan.pop("meeting_ids"))
    if seen.note_scores is not None:
        if seen.part_scores is not None:
            part = {"text": seen.part, "scores": scored(seen.part_scores)}
        notes = {"bar": seen.note_bar, "scores": scored(seen.note_scores), "part": part}
    if (found := seen.evidence) is not None:
        evidence = {
            "source": found.source,
            "searched": found.searched,
            "read": found.read,
            "meetings": named(list(dict.fromkeys(found.meeting_of.values()))),
            "passages": [
                {
                    "alias": alias,
                    "name": hit.name,
                    "place": place(hit.ext, hit.page, hit.heading, hit.part),
                    "cosine": None if hit.cosine is None else round(hit.cosine, 3),
                }
                for alias, hit in found.passages.items()
            ],
            "text": found.text,
        }
    return {
        "kind": outcome.kind,
        "state": outcome.state,
        "reason": outcome.reason,
        "seconds": round(seconds, 2),
        "plan": plan,
        "notes": notes,
        "evidence": evidence,
        "reply": None if seen.reply is None else seen.reply.model_dump(),
        "repaired": seen.repaired,
        "kept": [
            {"text": kept.text, "citations": list(kept.citations)}
            for _, kept, _ in seen.verdicts
            if kept is not None
        ],
        "dropped": [
            {"text": bullet.text, "citations": bullet.citations, "reason": reason}
            for bullet, kept, reason in seen.verdicts
            if kept is None
        ],
    }


def _ask(
    service: DocumentService | None,
    db: Path,
    llm: LlmSettings,
    provider: LlmProvider,
    embedder: Embedder,
    question: str,
) -> tuple[Outcome, float, Watched]:
    """One My meetings question in a chat of its own, the seconds until its answer, and what it
    did on the way."""
    chats = MemoryChats()
    chat = chats.create(mode="meetings", title="Bake-off")
    deps = Deps(
        provider=provider,
        connect=lambda: connect(db),
        llm=llm,
        embedder=embedder,
        now=lambda: NOW,
        documents=None if service is None else service.index,
    )
    started = time.perf_counter()
    with watching() as seen:
        outcome = run_reply(
            deps,
            chat,
            [],
            Request(mode="meetings", text=question),
            on_stage=lambda stage, n, kind: None,
            on_delta=lambda text, thinking: None,
            on_fold=lambda kind, text, upto: None,
            cancel=Cancel(),
        )
    return outcome, time.perf_counter() - started, seen


def _print_answer(
    q: Question,
    outcome: Outcome,
    seconds: float,
    seen: Watched,
    keys: dict[str, str],
    without: float,
) -> None:
    print(
        f"\n{q.key} {q.text}\n  expect: {q.answer or '-'}"
        f"{f' [{q.document}]' if q.document else ''}"
        f"{f' meetings {chr(44).join(q.meetings)}' if q.meetings else ''}"
        f"\n  got: {outcome.kind} {outcome.state} {outcome.reason or ''}"
        f" {seconds:.2f} s (without documents {without:.2f} s), dropped {outcome.dropped}"
    )
    for point in (outcome.answer or {}).get("points") or []:
        cites = [keys.get(m, m) for m in point["meeting_ids"]]
        cites += [
            f"{p['name']} · {place(p['ext'], p['page'], p['heading'], p['part'])}"
            for p in point.get("passages", [])
        ]
        print(f"  - {point['text']}  <{' | '.join(cites) or 'no citation'}>")
    for bullet, kept, reason in seen.verdicts:
        if kept is None:
            cites = [_cited_as(c, seen.evidence, keys) for c in bullet.citations]
            print(f"  x dropped, {reason}: {bullet.text}  <{' | '.join(cites)}>")


def run_answers(
    model: str,
    base: LlmSettings,
    provider: LlmProvider | None = None,
    *,
    only: Sequence[str] | None = None,
    save: Path | None = None,
) -> int:
    """Every question (or those keyed `only`) through run_reply: first with no documents, for
    the time, then with them. A grounded answer is not streamed, so its first word comes when
    the whole answer does. `save` is written after each question, so a stopped run keeps what
    it had."""
    questions = [q for q in QUESTIONS if only is None or q.key in only]
    llm = assistant_settings(base.model_copy(update={"model": model}))
    provider = provider or OllamaProvider(llm)
    root = _new_run("answers")
    paths = AppPaths.under(root)
    paths.ensure()
    with closing(connect(paths.db_path)) as conn:
        migrate(conn)
        ids = load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))
    keys = {value: key for key, value in ids.items()}
    service = open_library(root, llm, provider)

    seconds: dict[bool, list[float]] = {}
    outcomes: list[Outcome] = []
    records: dict[str, dict[str, Any]] = {
        q.key: {"key": q.key, "group": q.group, "text": q.text, "document": q.document}
        | {"answer": q.answer, "expected_meetings": list(q.meetings)}
        for q in questions
    }
    for with_documents in (False, True):
        # an embedder of its own for each pass, so neither gets the other's vectors for free
        embedder = Embedder(provider, llm.embedding_model)
        library = service if with_documents else None
        _ask(library, paths.db_path, llm, provider, embedder, "Hello")  # warm, not counted
        seconds[with_documents] = []
        for q in questions:
            outcome, took, seen = _ask(library, paths.db_path, llm, provider, embedder, q.text)
            seconds[with_documents].append(took)
            if with_documents:
                outcomes.append(outcome)
                _print_answer(q, outcome, took, seen, keys, seconds[False][len(outcomes) - 1])
            else:
                print(f"without documents: {q.key} {outcome.state} {took:.2f} s")
            if save is not None:
                half = "with_documents" if with_documents else "without_documents"
                records[q.key][half] = _record(outcome, took, seen, keys)
                _save(save, model, list(records.values()))
    print(f"\n== {model}, floor {search_module.PASSAGE_MIN_COSINE:.2f}, now = {NOW:%Y-%m-%d %H:%M}")
    print("judge by hand: does each kept point say what it cites?")
    print(f"states: {dict(Counter(o.state for o in outcomes))}")
    for with_documents, label in ((False, "without documents"), (True, "with documents")):
        took_all = seconds[with_documents]
        print(
            f"first-word seconds {label}: median {statistics.median(took_all):.2f},"
            f" worst {max(took_all):.2f} ({len(took_all)})"
        )
    return 1 if any(o.state == "failed" for o in outcomes) else 0


def _save(path: Path, model: str, questions: Sequence[Mapping[str, Any]]) -> None:
    """The record so far, written beside `path` and then put in its place: a run killed while
    writing keeps the last whole one."""
    record = {
        "model": model,
        "floor": search_module.PASSAGE_MIN_COSINE,
        "now": f"{NOW:%Y-%m-%d %H:%M}",
        "questions": questions,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(record, ensure_ascii=False, indent=2)
    beside = path.with_name(f"{path.name}.tmp")
    beside.write_text(text + "\n", encoding="utf-8", newline="\n")
    beside.replace(path)


def run_speed(base: LlmSettings, provider: LlmProvider | None = None) -> int:
    """Pages a minute reading the made-up PDF: the text alone, then as the app reads it, with
    its passages embedded."""
    root = _new_run("speed")
    pdf = build_documents(root / "files")[0]
    times = []
    for _ in range(5):
        started = time.perf_counter()
        pages = extract(pdf, "pdf").pages
        times.append(time.perf_counter() - started)
    text_s = statistics.median(times)
    print(f"text alone: {pages} pages in {text_s:.3f} s, {pages * 60 / text_s:,.0f} pages a minute")
    llm = assistant_settings(base)
    provider = provider or OllamaProvider(llm)
    try:
        provider.embed(llm.embedding_model, ["Hello"])  # load the model first
    except LlmError as exc:
        print(f"with embedding: not measured ({type(exc).__name__})")
        return 1
    paths = AppPaths.under(root)
    paths.ensure()
    with closing(connect(paths.db_path)) as conn:
        migrate(conn)
    service = DocumentService(
        paths=paths,
        emit=lambda event, payload: None,
        llm=lambda: llm,
        recording_busy=lambda: False,
        note_busy=lambda: False,
        provider_factory=lambda settings: provider,
        start_reader=False,
    )
    (doc_id,) = service.add([str(pdf)])["added"]
    with closing(connect(paths.db_path)) as conn:
        doc = DocumentStore(conn).get(doc_id)
    assert doc is not None
    started = time.perf_counter()
    service.reader.read_one(doc)
    took = time.perf_counter() - started
    with closing(connect(paths.db_path)) as conn:
        done = DocumentStore(conn).get(doc_id)
    if done is None or done.embed_model != llm.embedding_model:
        print("with embedding: not measured (the passages were not embedded)")
        return 1
    print(f"with embedding: {pages} pages in {took:.2f} s, {pages * 60 / took:,.0f} pages a minute")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    safe_console()
    parser = argparse.ArgumentParser(description="Document search's bake-off")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="check the specs; no Ollama")
    mode.add_argument("--retrieval", action="store_true", help="is the right passage kept?")
    mode.add_argument("--answers", metavar="MODEL", help="answer every question with this model")
    mode.add_argument("--speed", action="store_true", help="pages a minute reading the PDF")
    parser.add_argument(
        "--size", type=int, nargs="+", default=[PASSAGE_CHARS], help="passage characters"
    )
    parser.add_argument("--only", nargs="+", metavar="KEY", help="--answers: just these questions")
    parser.add_argument(
        "--save", type=Path, metavar="FILE", help="--answers: the full record, under private/"
    )
    parser.add_argument("--ollama-url", default=LlmSettings().ollama_url, help="another Ollama")
    args = parser.parse_args(argv)
    if not args.answers and (args.only or args.save):
        parser.error("--only and --save go with --answers")
    if args.save and not args.save.resolve().is_relative_to(PRIVATE.resolve()):
        parser.error(f"--save: the file must be under {PRIVATE}, which git ignores")
    if unknown := set(args.only or ()) - {q.key for q in QUESTIONS}:
        parser.error(f"--only: no question {', '.join(sorted(unknown))}")
    base = LlmSettings(ollama_url=args.ollama_url)
    if args.check:
        problems = check(_new_run("check") / "files")
        counts = Counter(q.group for q in QUESTIONS)
        print(f"{len(QUESTIONS)} questions: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
        print(f"{len(DOCUMENTS)} documents built and read")
        for problem in problems:
            print(f"  {problem}")
        return 1 if problems else 0
    if args.retrieval:
        return run_retrieval(args.size, base)
    if args.answers:
        return run_answers(args.answers, base, only=args.only, save=args.save)
    return run_speed(base)


if __name__ == "__main__":
    # one `documents_searched` line a search would bury the results: warnings and up only
    structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(logging.WARNING))
    sys.exit(main())
