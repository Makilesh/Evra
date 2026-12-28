"""My meetings with the owner's documents (spec §7): a topic or a detail searches every Ready
document alongside the meetings in scope, the passages taking their share of the evidence budget
first; a list, a catch-up, an ask-back and General never search them; with none Ready the reply
is today's. A stored answer's passages are shown from the database while they last, and as
removed once their document is gone."""

import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from evra.assistant import reply as reply_module
from evra.assistant.compose import EVIDENCE_TOKENS
from evra.assistant.grounded import fit_passages, line_evidence, note_evidence, passage_cost
from evra.assistant.lookups import Scope, meetings_in
from evra.assistant.reply import Request
from evra.assistant.views import message_view
from evra.documents.search import Hit
from evra.notes.semantic import Embedder
from evra.store.chats import Message
from evra.store.db import connect
from evra.store.documents import ChunkIn, DocumentStore
from evra.store.meetings import MeetingStore
from tests.unit.assistant.reply_harness import (
    Db,
    ask,
    brief_reply,
    fixture_db,
    plan_reply,
    points_reply,
    run,
    stored,
)
from tests.unit.notes.fakes import FakeProvider

PAYMENTS = "What did we discuss about the payments API?"
OUTAGE = "How long did the outage last?"
REFUNDS = "How many days do customers have to ask for a refund on an annual plan?"
RATE = "The payments API allows 300 requests a minute for each client."
WINDOW = "Annual plans can be refunded within 45 days of purchase."


def hit(k: int, text: str, **over: Any) -> Hit:
    base: dict[str, Any] = {
        "chunk_id": f"c-{k}",
        "document_id": f"doc-{k}",
        "name": "Payments handbook.pdf",
        "ext": "pdf",
        "page": 4,
        "heading": "",
        "part": 1,
        "text": text,
        "cosine": None,
    }
    return Hit(**{**base, **over})


@dataclass
class FakeDocs:
    """A DocumentSearch with `count` documents Ready, finding `hits`; it records each search."""

    count: int
    hits: list[Hit] = field(default_factory=list)
    forbid: bool = False  # a search fails the test
    asked: list[tuple[str, Embedder | None]] = field(default_factory=list)

    def ready(self) -> int:
        return self.count

    def search(self, question: str, embedder: Embedder | None) -> list[Hit]:
        if self.forbid or self.count == 0:
            raise AssertionError("documents searched")
        self.asked.append((question, embedder))
        return list(self.hits)


@pytest.fixture
def db(tmp_path: Path) -> Db:
    return fixture_db(tmp_path)


def _sent(provider: FakeProvider) -> list[list[tuple[str, str]]]:
    return [[(m.role, m.content) for m in call] for call in provider.calls]


def test_no_documents_means_no_search_and_todays_reply(db: Db) -> None:
    path, _ = db
    for kind, question in (("topic", PAYMENTS), ("detail", OUTAGE)):
        replies = [plan_reply(kind=kind, standalone=question), points_reply(found=False)]
        today, none = FakeProvider(list(replies)), FakeProvider(list(replies))
        before, _ = run(today, path, ask(question))
        after, _ = run(none, path, ask(question), documents=FakeDocs(0))
        assert _sent(none) == _sent(today)
        assert "<passages>" not in _sent(none)[1][-1][1]
        assert (after.answer, after.coverage, after.prompt_version) == (
            before.answer,
            before.coverage,
            before.prompt_version,
        )
        assert after.coverage is not None and "documents" not in after.coverage


def test_topic_answer_cites_a_passage(db: Db) -> None:
    path, _ = db
    docs = FakeDocs(2, [hit(7, RATE)])
    provider = FakeProvider(
        [plan_reply(kind="topic", standalone=PAYMENTS), points_reply((RATE, ["d:1"]))]
    )
    outcome, _ = run(provider, path, ask(PAYMENTS), documents=docs)
    assert docs.asked == [(PAYMENTS, None)]
    assert (outcome.state, outcome.kind) == ("answered", "topic")
    assert outcome.answer is not None
    assert outcome.answer["points"] == [
        {
            "text": RATE,
            "meeting_ids": [],
            "utterance_ids": [],
            "passages": [
                {
                    "document_id": "doc-7",
                    "chunk_id": "c-7",
                    "name": "Payments handbook.pdf",
                    "ext": "pdf",
                    "page": 4,
                    "heading": "",
                    "part": 1,
                }
            ],
        }
    ]
    assert outcome.coverage is not None
    assert (outcome.coverage["source"], outcome.coverage["documents"]) == ("notes", 2)
    last = provider.calls[1][-1].content
    assert last.index("<notes>") < last.index("<passages>\n[d:1] Payments handbook.pdf · p. 4")
    assert outcome.prompt_version.endswith("+a25-v1")


def test_detail_searches_documents_too(db: Db) -> None:
    path, ids = db
    conn = connect(path)
    try:
        evidence = line_evidence(conn, meetings_in(conn, Scope()), OUTAGE, None)
        store = MeetingStore(conn)
        version = store.current_transcript_version(ids["m5"])
        assert evidence is not None and version is not None
        said = next(u for u in store.utterances(version) if "47 minutes" in u.text)
    finally:
        conn.close()
    fact = next(alias for alias, uid in evidence.aliases.items() if uid == said.id)
    docs = FakeDocs(1, [hit(3, "An outage over 30 minutes needs a written review.")])
    text = "The outage lasted 47 minutes, and one over 30 minutes needs a written review."
    provider = FakeProvider(
        [
            plan_reply(kind="detail", standalone=OUTAGE, lookups=["lines"]),
            points_reply((text, [fact, "d:1"])),
        ]
    )
    outcome, _ = run(provider, path, ask(OUTAGE), documents=docs)
    assert docs.asked == [(OUTAGE, None)]
    assert (outcome.state, outcome.kind) == ("answered", "detail")
    assert outcome.answer is not None
    [point] = outcome.answer["points"]
    assert (point["meeting_ids"], point["utterance_ids"]) == ([ids["m5"]], [said.id])
    assert [p["chunk_id"] for p in point["passages"]] == ["c-3"]
    assert outcome.coverage is not None
    assert (outcome.coverage["source"], outcome.coverage["documents"]) == ("lines", 1)
    assert "<lines>" in provider.calls[1][-1].content


def test_passages_alone_answer_when_no_note_covers_it(db: Db) -> None:
    path, _ = db
    conn = connect(path)
    try:
        assert note_evidence(conn, meetings_in(conn, Scope()), REFUNDS, None) is None
    finally:
        conn.close()
    docs = FakeDocs(2, [hit(1, WINDOW)])
    provider = FakeProvider(
        [plan_reply(kind="topic", standalone=REFUNDS), points_reply((WINDOW, ["d:1"]))]
    )
    outcome, seen = run(provider, path, ask(REFUNDS), documents=docs)
    assert (outcome.state, outcome.kind, outcome.meeting_ids) == ("answered", "topic", ())
    assert seen.stages[-2:] == [("reading", 0), ("checking", 1)]
    assert outcome.coverage == {
        "searched": 8,
        "read": 0,
        "from": None,
        "to": None,
        "source": "passages",
        "documents": 2,
    }
    last = provider.calls[1][-1].content
    assert "<notes>\n[m:" not in last and last.startswith("<passages>\n[d:1] ")


def test_not_found_says_documents_were_searched(db: Db) -> None:
    path, _ = db
    docs = FakeDocs(2, [])
    provider = FakeProvider([plan_reply(kind="topic", standalone=REFUNDS)])
    outcome, _ = run(provider, path, ask(REFUNDS), documents=docs)
    assert docs.asked == [(REFUNDS, None)] and len(provider.calls) == 1  # no answer call
    assert (outcome.state, outcome.kind) == ("not_found", "topic")
    assert outcome.coverage is not None and outcome.coverage["documents"] == 2
    assert (outcome.coverage["searched"], outcome.coverage["source"]) == (8, "notes")


def test_list_and_catch_up_never_search_documents(db: Db) -> None:
    path, _ = db
    docs = FakeDocs(3, [hit(1, RATE)], forbid=True)
    listed, _ = run(
        FakeProvider([plan_reply(kind="list", lookups=["promises"])]),
        path,
        ask("What did I promise?"),
        documents=docs,
    )
    assert listed.kind == "list"
    caught, _ = run(
        FakeProvider(
            [
                plan_reply(kind="catchup", labels=[2]),
                brief_reply(("One additional designer will be hired next year.", ["m:1"])),
            ]
        ),
        path,
        ask("Catch me up on Priya"),
        documents=docs,
    )
    assert caught.kind == "catchup"
    asked, _ = run(
        FakeProvider([plan_reply(kind="ask_back", ask="who", lookups=["promises"])]),
        path,
        ask("What did they promise me?"),
        documents=docs,
    )
    assert asked.kind == "ask_back"
    general, _ = run(
        FakeProvider([], streams=["An okapi is a forest giraffe."]),
        path,
        Request(mode="general", text="What is an okapi?"),
        documents=docs,
    )
    assert general.kind == "answer"
    assert docs.asked == []


def test_date_bound_question_still_searches_every_document(db: Db) -> None:
    path, _ = db
    docs = FakeDocs(2, [hit(7, RATE)])
    provider = FakeProvider(
        [
            plan_reply(kind="topic", dates="last week", standalone=PAYMENTS),
            points_reply((RATE, ["d:1"])),
        ]
    )
    outcome, _ = run(provider, path, ask(PAYMENTS), documents=docs)
    assert docs.asked == [(PAYMENTS, None)]  # the question alone: no dates reach the search
    assert outcome.coverage is not None
    assert (outcome.coverage["searched"], outcome.coverage["from"], outcome.coverage["to"]) == (
        2,
        "2026-11-16",
        "2026-11-22",
    )
    assert outcome.coverage["documents"] == 2
    assert outcome.state == "answered"


def test_meetings_budget_shrinks_by_passage_cost(db: Db, monkeypatch: pytest.MonkeyPatch) -> None:
    path, _ = db
    budgets: list[int] = []

    def spy(*args: Any, **kwargs: Any) -> Any:
        budgets.append(args[4] if len(args) > 4 else kwargs.get("budget", EVIDENCE_TOKENS))
        return note_evidence(*args[:3], None, *args[4:], **kwargs)  # words only

    monkeypatch.setattr(reply_module, "note_evidence", spy)
    hits = [hit(k, f"{k} payments " + "word " * 320) for k in range(1, 7)]  # ~1,600 characters
    fitted = fit_passages(hits)
    assert 0 < len(fitted) < len(hits)
    embedder: Any = object()  # the reply's embedder, handed to the document search as is
    docs = FakeDocs(2, hits)
    provider = FakeProvider(
        [plan_reply(kind="topic", standalone=PAYMENTS), points_reply(found=False)]
    )
    run(provider, path, ask(PAYMENTS), documents=docs, embedder=embedder)
    assert docs.asked == [(PAYMENTS, embedder)]
    assert budgets == [EVIDENCE_TOKENS - passage_cost(fitted)]
    assert passage_cost(fitted) <= 2400 and budgets[0] < EVIDENCE_TOKENS
    last = provider.calls[1][-1].content
    assert last.count("\n[d:") == len(fitted)  # only the passages that fit were sent
    # no document Ready: the whole budget, as today
    run(
        FakeProvider([plan_reply(kind="topic", standalone=PAYMENTS), points_reply(found=False)]),
        path,
        ask(PAYMENTS),
        documents=FakeDocs(0),
    )
    assert budgets[1] == EVIDENCE_TOKENS


def _cite_a_stored_passage(path: Path) -> tuple[str, str, Message]:
    """A document with one passage in the database, and a stored answer citing it."""
    conn = connect(path)
    try:
        store = DocumentStore(conn)
        doc = store.add(name="Refunds.docx", ext="docx", sha256="ab", size=10, pages=0, now=1)
        [chunk_id] = store.replace_chunks(doc.id, [ChunkIn(0, None, "Annual plans", WINDOW)])
    finally:
        conn.close()
    found = hit(
        1, WINDOW, chunk_id=chunk_id, document_id=doc.id, name="Refunds.docx", ext="docx",
        page=None, heading="Annual plans",
    )  # fmt: skip
    provider = FakeProvider(
        [plan_reply(kind="topic", standalone=REFUNDS), points_reply((WINDOW, ["d:1"]))]
    )
    outcome, _ = run(provider, path, ask(REFUNDS), documents=FakeDocs(1, [found]))
    assert outcome.state == "answered"
    return doc.id, chunk_id, stored(1, outcome)


def _view(path: Path, message: Message) -> dict[str, Any]:
    conn = connect(path)
    try:
        return message_view(conn, message)
    finally:
        conn.close()


CHIP = {"name": "Refunds.docx", "ext": "docx", "page": None, "heading": "Annual plans", "part": 1}


def test_view_reads_passage_text(db: Db) -> None:
    path, _ = db
    doc_id, chunk_id, message = _cite_a_stored_passage(path)
    [point] = _view(path, message)["points"]
    assert point["passages"] == [
        {"document_id": doc_id, "chunk_id": chunk_id, **CHIP, "text": WINDOW, "removed": False}
    ]
    assert (point["text"], point["meetings"], point["lines"]) == (WINDOW, [], [])


def test_view_marks_a_removed_document(db: Db) -> None:
    """Review Focus 5: the document is removed after the answer is stored. The chip stays, with
    no text, marked removed, and building the view raises nothing."""
    path, _ = db
    doc_id, chunk_id, message = _cite_a_stored_passage(path)
    conn = connect(path)
    try:
        DocumentStore(conn).remove(doc_id)  # its passages go with it (ON DELETE CASCADE)
        assert DocumentStore(conn).chunks([chunk_id]) == []
    finally:
        conn.close()
    [point] = _view(path, message)["points"]
    assert point["passages"] == [
        {"document_id": doc_id, "chunk_id": chunk_id, **CHIP, "text": None, "removed": True}
    ]
    assert point["text"] == WINDOW


class BrokenDocs(FakeDocs):
    def search(self, question: str, embedder: Embedder | None) -> list[Hit]:
        raise sqlite3.OperationalError("database is locked")


def test_a_failing_document_search_answers_from_the_meetings_alone(db: Db) -> None:
    """A document search that fails (a Remove racing it, a locked database) never fails the
    answer: it is logged by error type, and the reply is exactly the one with no documents."""
    path, _ = db
    for kind, question in (("topic", PAYMENTS), ("detail", OUTAGE)):
        replies = [plan_reply(kind=kind, standalone=question), points_reply(found=False)]
        today, broken = FakeProvider(list(replies)), FakeProvider(list(replies))
        before, _ = run(today, path, ask(question))
        with capture_logs() as logs:
            after, _ = run(broken, path, ask(question), documents=BrokenDocs(2))
        assert _sent(broken) == _sent(today)
        assert (after.state, after.answer, after.coverage) == (
            before.state,
            before.answer,
            before.coverage,
        )
        failed = [e for e in logs if e["event"] == "document_search_failed"]
        assert failed == [
            {"event": "document_search_failed", "kind": "OperationalError", "log_level": "warning"}
        ]
