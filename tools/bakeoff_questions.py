"""The Assistant's bake-off, step 1's questions (`tools/bakeoff_assistant.py MODEL --questions`).
Each of questions.json's questions goes through `run_reply` on the fixture database with now =
NOW, the real OllamaProvider and the embedder, in a chat of its own; a follow-up is asked in its
first question's chat, after that answer as stored. A General question is asked in General.

Scored as counts (spec §9): the rows, exactly (lists); the meetings cited and the keywords (fact,
across, topic); not_found with the number searched and no answer call (absent); the kind; no
plan, embed or answer call and no meeting read (General); the seconds of each step. Then Stop:
a General answer stopped at its first piece, and how soon the next question writes."""

from __future__ import annotations

import dataclasses
import re
import sqlite3
import statistics
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evra.assistant.reply import AnswerKind, Deps, Outcome, Request, Stage, run_reply
from evra.config import LlmSettings
from evra.llm.cancel import Cancel
from evra.llm.provider import ChatChunk, ChatMessage, ChatResult, LlmProvider, Sampling
from evra.notes.semantic import Embedder
from evra.store.chats import Chat, ChatMode, MemoryChats
from evra.store.db import connect

# The tables a meeting's content lives in: a General answer reads none of them.
CONTENT = re.compile(
    r"\b(meeting|note_block|action_item|decision|open_question|utterance|transcript_version"
    r"|speaker|topic|output_block)\b",
    re.IGNORECASE,
)
SCORED = ("kind", "rows", "meetings", "keywords", "not_found", "answer_call", "no_search", "person")


def keyword_hit(text: str, keyword: str) -> bool:
    """One keyword ("1,200|1200": any alternative) in `text`, as whole words: "9" never matches
    "2026-11-19" (RULING 9). A keyword that ends in a letter also takes a plural or verb ending,
    so "alert" is in "alerting" and "review" in "reviews"."""
    for alternative in keyword.split("|"):
        tail = r"(?:s|es|d|ed|ing)?" if alternative[-1:].isalpha() else ""
        pattern = rf"(?<!\w){re.escape(alternative)}{tail}(?!\w)"
        if re.search(pattern, text, re.IGNORECASE):
            return True
    return False


@dataclass(frozen=True)
class Observed:
    """What one question's reply did."""

    kind: str
    state: str
    rows: tuple[str, ...]  # the ids in its list answers, in order
    cited: tuple[str, ...]  # the meetings its points cite
    text: str  # its words: the points', or a General answer's
    searched: int | None  # its coverage's count of meetings searched
    person_ids: tuple[str, ...]  # its stored plan's
    standalone: str  # its stored plan's standalone question, "" for none
    calls: tuple[str, ...]  # each model call in order: plan, answer, general, embed, fold, json
    read_content: bool  # it read a meeting's notes, records or lines
    seconds: float  # the whole reply, by the clock
    steps: Mapping[str, float]  # each call's seconds, summed by call
    first_token_s: float | None  # a General answer's first piece


def observed(outcome: Outcome, trace: Trace, seconds: float) -> Observed:
    answer = outcome.answer or {}
    points = answer.get("points") or []
    plan = answer.get("plan") or {}
    text = outcome.text if outcome.kind == "answer" else "\n".join(p["text"] for p in points)
    steps: dict[str, float] = {}
    for call, took in trace.timed:
        steps[call] = steps.get(call, 0.0) + took
    return Observed(
        kind=outcome.kind,
        state=outcome.state,
        rows=tuple(str(i) for entry in answer.get("lists") or [] for i in entry["ids"]),
        cited=tuple(outcome.meeting_ids),
        text=text,
        searched=None if outcome.coverage is None else int(outcome.coverage["searched"]),
        person_ids=tuple(plan.get("person_ids") or ()),
        standalone=str(plan.get("standalone") or ""),
        calls=tuple(call for call, _ in trace.timed),
        read_content=trace.read_content,
        seconds=seconds,
        steps=steps,
        first_token_s=trace.first_token_s,
    )


@dataclass(frozen=True)
class QuestionScore:
    """Each field None when the question doesn't expect it; kind is scored on every one."""

    question_id: str
    group: str
    kind_ok: bool
    rows_ok: bool | None
    meetings_ok: bool | None
    keywords_ok: bool | None
    not_found_ok: bool | None
    answer_call_ok: bool | None
    no_search_ok: bool | None
    person_ok: bool | None

    def misses(self) -> list[str]:
        return [name for name in SCORED if getattr(self, f"{name}_ok") is False]


def score_question(
    question: Mapping[str, Any], seen: Observed, ids: Mapping[str, str], meetings: int
) -> QuestionScore:
    """`meetings`: how many the fixture holds, all of which an absent topic searches."""
    expect = question["expect"]
    want = "answer" if expect["kind"] == "general" else expect["kind"]  # General's own kind

    def when(key: str, right: Callable[[], bool]) -> bool | None:
        return right() if key in expect else None

    return QuestionScore(
        question_id=str(question["id"]),
        group=str(question["group"]),
        kind_ok=seen.kind == want,
        rows_ok=when(
            "rows",
            lambda: (
                seen.kind == "list" and sorted(seen.rows) == sorted(ids[k] for k in expect["rows"])
            ),
        ),
        meetings_ok=when(
            "meetings", lambda: {ids[k] for k in expect["meetings"]} <= set(seen.cited)
        ),
        keywords_ok=when(
            "keywords", lambda: all(keyword_hit(seen.text, k) for k in expect["keywords"])
        ),
        not_found_ok=when(
            "not_found",
            lambda: (
                seen.state == "not_found"
                and seen.searched == meetings
                and "answer" not in seen.calls
            ),
        ),
        answer_call_ok=when("meetings", lambda: "answer" in seen.calls),
        no_search_ok=None
        if expect["kind"] != "general"
        else not ({"plan", "answer", "embed"} & set(seen.calls)) and not seen.read_content,
        person_ok=when("person", lambda: seen.person_ids == (ids[expect["person"]],)),
    )


@dataclass(frozen=True)
class QuestionSummary:
    fields: dict[str, tuple[int, int]]  # field: (right, expected)
    by_group: dict[str, tuple[int, int]]  # group: (kind right, questions)
    lists_s: tuple[float, ...]  # each typed list answer's whole reply
    first_token_s: tuple[float, ...]  # each General answer's first piece
    topics_s: tuple[float, ...]  # each topic or across answer that made its answer call
    plan_s: tuple[float, ...]
    answer_s: tuple[float, ...]

    def lines(self) -> list[str]:
        fields = " · ".join(f"{name} {ok}/{n}" for name, (ok, n) in self.fields.items() if n)
        groups = " · ".join(f"{name} {ok}/{n}" for name, (ok, n) in self.by_group.items())
        return [
            fields,
            f"kind by group: {groups}",
            f"list answer seconds: {_spread(self.lists_s)}",
            f"first General token seconds: {_spread(self.first_token_s)}",
            f"topic answer seconds: {_spread(self.topics_s)}",
            f"plan call seconds: {_spread(self.plan_s)}",
            f"answer call seconds: {_spread(self.answer_s)}",
        ]


def _spread(values: Sequence[float]) -> str:
    if not values:
        return "none"
    return f"median {statistics.median(values):.2f}, worst {max(values):.2f} ({len(values)})"


def question_summary(
    questions: Sequence[Mapping[str, Any]],
    scores: Sequence[QuestionScore],
    seen: Sequence[Observed],
) -> QuestionSummary:
    fields: dict[str, tuple[int, int]] = {}
    for name in SCORED:
        marks = [getattr(s, f"{name}_ok") for s in scores]
        fields[name] = (sum(1 for m in marks if m), sum(1 for m in marks if m is not None))
    by_group: dict[str, tuple[int, int]] = {}
    for s in scores:
        ok, n = by_group.get(s.group, (0, 0))
        by_group[s.group] = (ok + s.kind_ok, n + 1)
    wants = [q["expect"]["kind"] for q in questions]
    return QuestionSummary(
        fields=fields,
        by_group=by_group,
        lists_s=tuple(o.seconds for o, w in zip(seen, wants, strict=True) if w == "list"),
        first_token_s=tuple(o.first_token_s for o in seen if o.first_token_s is not None),
        topics_s=tuple(
            o.seconds
            for o, q in zip(seen, questions, strict=True)
            if q["group"] in ("topic", "across") and "answer" in o.calls
        ),
        plan_s=tuple(o.steps["plan"] for o in seen if "plan" in o.steps),
        answer_s=tuple(o.steps["answer"] for o in seen if "answer" in o.steps),
    )


def question_targets(s: QuestionSummary) -> list[tuple[str, str, bool]]:
    """Spec §9's acceptance for step 1 that the questions measure, and the speed targets kept in
    "The Assistant spike": each with its value and whether it is met."""

    def count(name: str, label: str) -> tuple[str, str, bool]:
        ok, n = s.fields[name]
        return (label, f"{ok}/{n}", ok == n)

    def median(values: Sequence[float], label: str, cap: float) -> tuple[str, str, bool]:
        if not values:
            return (label, "-", False)
        m = statistics.median(values)
        return (label, f"{m:.2f} s (worst {max(values):.2f} s)", m <= cap)

    return [
        count("rows", "every list exact"),
        count("not_found", "every absent topic says what was searched, no answer call"),
        count("no_search", "no General question searches"),
        count("answer_call", "every topic, fact and across question reaches its answer call"),
        median(s.lists_s, "median typed list answer <= 3 s", 3.0),
        median(s.first_token_s, "median first General token <= 1.5 s", 1.5),
        median(s.topics_s, "median topic answer <= 10 s", 10.0),
    ]


# --- the run -------------------------------------------------------------------------------------


@dataclass
class Trace:
    """One reply's calls (with the stage each ran in), whether it read a meeting's content, and
    when its first General piece came."""

    stage: str = ""
    timed: list[tuple[str, float]] = field(default_factory=list)
    read_content: bool = False
    started: float = 0.0
    first_token_s: float | None = None

    def reset(self) -> None:
        self.stage, self.timed, self.read_content = "", [], False
        self.started, self.first_token_s = time.perf_counter(), None

    def json_call(self) -> str:
        return {"planning": "plan", "reading": "answer", "folding": "fold"}.get(self.stage, "json")

    def sql(self, statement: str) -> None:
        if CONTENT.search(statement):
            self.read_content = True


class Counting:
    """The real provider, each call timed and named by the stage it ran in."""

    def __init__(self, provider: LlmProvider, trace: Trace) -> None:
        self.name = provider.name
        self._provider = provider
        self._trace = trace

    def chat_json(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        schema: Mapping[str, Any],
        *,
        max_output_tokens: int | None = None,
        cancel: Cancel | None = None,
    ) -> ChatResult:
        call, started = self._trace.json_call(), time.perf_counter()
        try:
            return self._provider.chat_json(
                model, messages, schema, max_output_tokens=max_output_tokens, cancel=cancel
            )
        finally:
            self._trace.timed.append((call, time.perf_counter() - started))

    def chat_stream(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        *,
        sampling: Sampling,
        think: bool,
        max_output_tokens: int,
        cancel: Cancel | None = None,
    ) -> Iterator[ChatChunk]:
        started = time.perf_counter()
        stream = self._provider.chat_stream(
            model,
            messages,
            sampling=sampling,
            think=think,
            max_output_tokens=max_output_tokens,
            cancel=cancel,
        )
        try:
            yield from stream
        finally:
            getattr(stream, "close", lambda: None)()
            call = "fold" if self._trace.stage == "folding" else "general"
            self._trace.timed.append((call, time.perf_counter() - started))

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        started = time.perf_counter()
        try:
            return self._provider.embed(model, texts)
        finally:
            self._trace.timed.append(("embed", time.perf_counter() - started))

    def installed_models(self) -> list[str]:
        return self._provider.installed_models()

    def load(self, model: str) -> None:
        self._provider.load(model)

    def gpu_share(self, model: str) -> float | None:
        return self._provider.gpu_share(model)


@dataclass
class Asker:
    """Asks the questions as the service would: each in its chat, after that chat's messages as
    stored, its outcome stored on the answer it fills."""

    provider: LlmProvider
    db: Path
    llm: LlmSettings
    now: Callable[[], Any]
    trace: Trace = field(default_factory=Trace)
    chats: MemoryChats = field(default_factory=MemoryChats)

    def __post_init__(self) -> None:
        self.counting = Counting(self.provider, self.trace)
        self.embedder = Embedder(self.counting, self.llm.embedding_model)

    def _connect(self) -> sqlite3.Connection:
        conn = connect(self.db)
        conn.set_trace_callback(self.trace.sql)
        return conn

    def ask(
        self,
        chat: Chat | None,
        mode: ChatMode,
        text: str,
        *,
        on_delta: Callable[[Cancel], None] | None = None,
    ) -> tuple[Chat, Outcome, Observed]:
        if chat is None:
            chat = self.chats.create(mode=mode, title="Bake-off")
        history = self.chats.messages(chat.id)
        self.chats.add(chat.id, role="user", mode=mode, state="sent", text=text)
        answer = self.chats.add(chat.id, role="assistant", mode=mode, state="asking")
        cancel = Cancel()
        trace = self.trace
        trace.reset()

        def stage(name: Stage, count: int | None, kind: AnswerKind | None) -> None:
            trace.stage = name

        def delta(piece: str, thinking: str) -> None:
            if trace.first_token_s is None and piece:
                trace.first_token_s = time.perf_counter() - trace.started
                if on_delta is not None:
                    on_delta(cancel)

        deps = Deps(
            provider=self.counting,
            connect=self._connect,
            llm=self.llm,
            embedder=self.embedder,
            now=self.now,
        )
        outcome = run_reply(
            deps,
            self.chats.get(chat.id),
            history,
            Request(mode=mode, text=text),
            on_stage=stage,
            on_delta=delta,
            on_fold=lambda kind, text, upto: self.chats.fold(chat.id, kind, text, upto),
            cancel=cancel,
        )
        seconds = time.perf_counter() - trace.started
        fields = {f.name: getattr(outcome, f.name) for f in dataclasses.fields(outcome)}
        self.chats.update(answer.id, **fields)
        return chat, outcome, observed(outcome, trace, seconds)
