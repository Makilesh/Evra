"""What the reply tests share: the fixture database, `run` (one `run_reply` with every stage,
delta and fold it reports), stored messages, and the model's replies as JSON."""

import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from evra.assistant.plan import CheckedPlan
from evra.assistant.reply import Deps, Outcome, Request, run_reply
from evra.config import LlmSettings
from evra.documents.search import DocumentSearch
from evra.llm.cancel import Cancel
from evra.notes.semantic import Embedder
from evra.store.chats import Chat, ChatMode, Message, Summary, SummaryKind
from evra.store.db import connect
from evra.store.migrate import migrate
from evra.web.gather import WebSources
from tests.unit.notes.fakes import FakeProvider
from tools.assistant_fixture import FIXTURE, NOW, load_fixture

QUESTIONS = json.loads((FIXTURE.parent / "questions.json").read_text(encoding="utf-8"))
LLM = LlmSettings(model="fake:1b")
Db = tuple[Path, dict[str, str]]


def fixture_db(tmp_path: Path) -> Db:
    """The fixture's eight meetings in a database file, and their ids by fixture key."""
    path = tmp_path / "evra.db"
    conn = connect(path)
    migrate(conn)
    ids = load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))
    conn.close()
    return path, ids


@dataclass
class Seen:
    stages: list[tuple[str, int | None]] = field(default_factory=list)
    deltas: list[str] = field(default_factory=list)
    folds: list[tuple[SummaryKind, str, int]] = field(default_factory=list)


def a_chat(mode: ChatMode = "meetings", summary: str = "", upto: int = -1) -> Chat:
    """A chat with the same summary for both ways of reading it, as migration 0008 leaves one."""
    kept = Summary(summary, upto)
    return Chat("c", 0, 0, "A chat", False, mode, True, {"meetings": kept, "whole": kept})


def run(
    provider: FakeProvider,
    path: Path,
    request: Request,
    *,
    history: Sequence[Message] = (),
    chat: Chat | None = None,
    cancel: Cancel | None = None,
    embedder: Embedder | None = None,
    web: WebSources | None = None,
    documents: DocumentSearch | None = None,
) -> tuple[Outcome, Seen]:
    seen = Seen()
    deps = Deps(
        provider=provider,
        connect=lambda: connect(path),
        llm=LLM,
        embedder=embedder,
        now=lambda: NOW,
        web=web,
        documents=documents,
    )
    outcome = run_reply(
        deps,
        chat or a_chat(request.mode),
        history,
        request,
        on_stage=lambda stage, n, kind: seen.stages.append((stage, n)),
        on_delta=lambda text, thinking: seen.deltas.append(text),
        on_fold=lambda kind, text, upto: seen.folds.append((kind, text, upto)),
        cancel=cancel or Cancel(),
    )
    return outcome, seen


def ask(text: str, **fields: Any) -> Request:
    return Request(mode="meetings", text=text, **fields)


def a_plan(**fields: Any) -> CheckedPlan:
    """A checked plan as code makes one (a list of nothing in particular), with `fields`."""
    base: dict[str, Any] = {
        "kind": "list",
        "standalone": "",
        "dates": None,
        "date_words": "",
        "person_ids": (),
        "meeting_ids": (),
        "lookups": (),
        "side": "both",
        "overdue": False,
        "ask": "none",
        "decline": "none",
        "action": "none",
        "row_refs": (),
        "dropped_numbers": 0,
        "prompt_version": "",
        "seconds": 0.0,
        "tokens_in": 0,
        "cached_tokens": 0,
    }
    return CheckedPlan(**{**base, **fields})


def plan_reply(**fields: Any) -> str:
    return json.dumps({"kind": "list", **fields})


def points_reply(*points: tuple[str, list[str]], found: bool = True) -> str:
    return json.dumps({"found": found, "points": [{"text": t, "citations": c} for t, c in points]})


def brief_reply(*points: tuple[str, list[str]]) -> str:
    return json.dumps({"points": [{"text": t, "citations": c} for t, c in points]})


def rows(question: str, ids: dict[str, str]) -> set[str]:
    """The database ids of the rows questions.json expects for `question`."""
    for q in QUESTIONS:
        if q["question"] == question:
            return {ids[key] for key in q["expect"]["rows"]}
    raise AssertionError(question)


def message(position: int, role: str, text: str = "", **fields: Any) -> Message:
    base: dict[str, Any] = {
        "id": f"x{position}",
        "chat_id": "c",
        "position": position,
        "created_at": position,
        "role": role,
        "mode": "meetings",
        "kind": None,
        "state": "sent" if role == "user" else "answered",
        "text": text,
        "answer": None,
        "coverage": None,
        "action": None,
        "reason": None,
        "model": None,
        "prompt_version": None,
        "tokens_in": None,
        "tokens_out": None,
        "cached_tokens": None,
        "seconds": None,
        "dropped": 0,
        "meeting_ids": (),
    }
    return Message(**{**base, **fields})


def stored(position: int, outcome: Outcome) -> Message:
    """An outcome as the service stores it: a General answer ("answer") in General's mode."""
    return message(
        position,
        "assistant",
        outcome.text,
        mode="general" if outcome.kind == "answer" else "meetings",
        kind=outcome.kind,
        state=outcome.state,
        answer=outcome.answer,
        coverage=outcome.coverage,
        action=outcome.action,
        reason=outcome.reason,
        meeting_ids=outcome.meeting_ids,
    )
