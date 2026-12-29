"""My meetings with the owner's documents (spec §7): a topic or a detail searches every Ready
document alongside the meetings in scope, the passages taking their share of the evidence budget
first; a list, a catch-up, an ask-back and General never search them; with none Ready the reply
is today's. A stored answer's passages are shown from the database while they last, and as
removed once their document is gone."""

import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from evra.assistant import reply as reply_module
from evra.assistant.answer_json import apply_choice
from evra.assistant.compose import EVIDENCE_TOKENS
from evra.assistant.grounded import (
    PART_LINES_TOKENS,
    fit_passages,
    line_evidence,
    note_evidence,
    part_evidence,
    passage_cost,
)
from evra.assistant.lookups import Scope, meetings_in
from evra.assistant.plan import plan_from_json
from evra.assistant.reply import Request
from evra.assistant.views import message_view
from evra.documents.search import Hit
from evra.notes.context import estimate_tokens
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
from tests.unit.assistant.test_grounded import Down
from tests.unit.assistant.test_grounded_parts import ASKED, Near, outage_provider
from tests.unit.notes.fakes import FakeProvider
from tools.assistant_fixture import NOW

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
    file_names: list[str] = field(default_factory=list)  # what `names` gives the plan call

    def names(self) -> list[str]:
        return list(self.file_names)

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
    assert outcome.prompt_version.endswith("+a25-v2")


def test_detail_searches_documents_too(db: Db) -> None:
    path, ids = db
    embedder = Embedder(Near("outage", {OUTAGE: 0.65}), "fake-embed")
    conn = connect(path)
    try:  # the lines as they are read beside passages, in their own smaller budget
        evidence = line_evidence(
            conn, meetings_in(conn, Scope()), OUTAGE, embedder, within=PART_LINES_TOKENS
        )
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
    outcome, _ = run(provider, path, ask(OUTAGE), documents=docs, embedder=embedder)
    assert docs.asked == [(OUTAGE, embedder)]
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


CREDIT = "Below 99.5 percent availability the credit is 25 percent of the monthly fee."
PAGE = "The on-call primary acknowledges a page within 10 minutes."


def _aliases(sent: str, said: str) -> list[str]:
    """The numbers of the lines, in the message sent, that say `said`."""
    return re.findall(rf"^\[(u:\d+)\] .*{said}", sent, re.MULTILINE)


class Joint(FakeProvider):
    """Plans with `plan`, then answers with one point citing the first line that says `said`
    and the first passage."""

    def __init__(self, plan: str, text: str, said: str) -> None:
        super().__init__([plan])
        self.text, self.said = text, said

    def chat_json(self, model: str, messages: Any, schema: Any, **kw: Any) -> Any:
        if not self.replies:
            line = _aliases(messages[-1].content, self.said)[0]
            self.replies = [points_reply((self.text, [line, "d:1"]))]
        return super().chat_json(model, messages, schema, **kw)


def test_a_question_half_about_a_meeting_is_answered_from_both(db: Db) -> None:
    """c04: the 47 minutes are only in the transcript, the credit only in the agreement."""
    path, ids = db
    text = "The outage lasted 47 minutes, and below 99.5 percent the credit is 25 percent."
    provider = Joint(plan_reply(kind="topic", standalone=ASKED["c04"]), text, "47 minutes")
    embedder = Embedder(outage_provider(), "fake-embed")
    docs = FakeDocs(4, [hit(1, CREDIT)])
    outcome, seen = run(provider, path, ask(ASKED["c04"]), documents=docs, embedder=embedder)
    assert (outcome.state, outcome.kind, outcome.dropped) == ("answered", "topic", 0)
    assert outcome.answer is not None
    [point] = outcome.answer["points"]
    assert point["meeting_ids"] == [ids["m5"]] and len(point["utterance_ids"]) == 1
    assert [p["chunk_id"] for p in point["passages"]] == ["c-1"]
    assert outcome.coverage == {
        "searched": 8,
        "read": 8,
        "from": None,
        "to": None,
        "source": "notes",
        "documents": 4,
    }
    assert seen.stages[-2:] == [("reading", 8), ("checking", 1)]
    last = provider.calls[1][-1].content
    assert last.index("<notes>") < last.index("<lines>") < last.index("<passages>\n[d:1] ")


def test_a_wrong_meeting_from_the_plan_is_widened(db: Db) -> None:
    """c05: the plan named m7, the runbook is in m3. The plan's own numbers are a guess."""
    path, ids = db
    text = "Lee is writing the on-call runbook, and a page is acknowledged within 10 minutes."
    plan = plan_reply(kind="topic", standalone=ASKED["c05"], meetings=[2])
    provider = Joint(plan, text, "runbook")
    docs = FakeDocs(4, [hit(1, PAGE)])
    outcome, _ = run(provider, path, ask(ASKED["c05"]), documents=docs)
    assert outcome.coverage is not None and outcome.coverage["searched"] == 8
    last = provider.calls[1][-1].content
    assert "Onboarding and search indexer project kickoff" in last
    assert (outcome.state, outcome.meeting_ids) == ("answered", (ids["m3"],))


def test_a_meeting_the_owner_picked_is_never_widened(db: Db) -> None:
    """The plan asked which meeting, and the owner's choice fills the same numbers a plan's guess
    does: the picked meeting is searched alone, as it is with no document."""
    path, ids = db
    question = ASKED["c05"]
    asking = plan_reply(
        kind="ask_back", ask="which_meeting", lookups=["notes"], standalone=question
    )
    docs = FakeDocs(4, [hit(1, PAGE)])
    asked, _ = run(FakeProvider([asking]), path, ask(question), documents=docs)
    assert asked.answer is not None
    [choice] = [c for c in asked.answer["choices"] if c["meeting_id"] == ids["m7"]]
    plan = apply_choice(plan_from_json(asked.answer["plan"]), choice, NOW)
    provider = FakeProvider([points_reply((PAGE, ["d:1"]))])
    outcome, _ = run(provider, path, ask(choice["title"], plan=plan), documents=docs)
    assert outcome.coverage is not None
    assert (outcome.coverage["searched"], outcome.coverage["source"]) == (1, "passages")
    [sent] = provider.calls
    assert sent[-1].content.startswith("<passages>\n[d:1] ")  # the runbook is m3's, not picked


@pytest.mark.parametrize(
    ("scope", "searched"),
    [
        ({"dates": "last week"}, 2),
        ({"dates": "last week", "meetings": [2]}, 2),
        ({"labels": [2], "meetings": [2]}, 3),
    ],
)
def test_a_date_or_a_person_is_never_widened(
    db: Db, monkeypatch: pytest.MonkeyPatch, scope: dict[str, Any], searched: int
) -> None:
    path, _ = db
    looks: list[tuple[int, Any]] = []

    def spy(*args: Any, wider: Any = None) -> Any:
        looks.append((len(args[1]), wider))
        return part_evidence(*args, wider=wider)

    monkeypatch.setattr(reply_module, "part_evidence", spy)
    plan = plan_reply(kind="topic", standalone=ASKED["c05"], **scope)
    provider = FakeProvider([plan, points_reply((PAGE, ["d:1"]))])
    outcome, _ = run(provider, path, ask(ASKED["c05"]), documents=FakeDocs(4, [hit(1, PAGE)]))
    assert looks == [(searched, None)]
    assert outcome.coverage is not None
    assert (outcome.coverage["searched"], outcome.coverage["read"]) == (searched, 0)
    assert outcome.coverage["source"] == "passages"  # no part passes: the passages stand alone
    assert "Onboarding and search indexer" not in provider.calls[1][-1].content


def test_no_passage_found_means_no_second_look(db: Db) -> None:
    """With documents Ready but nothing found in them, a topic no note covers is what it was: no
    part is embedded and no answer call is made."""
    path, _ = db
    asked: list[list[list[str]]] = []
    for docs in (None, FakeDocs(4, [])):
        provider = FakeProvider([plan_reply(kind="topic", standalone=ASKED["c04"], meetings=[2])])
        embeds = outage_provider()
        embedder = Embedder(embeds, "fake-embed")
        outcome, _ = run(provider, path, ask(ASKED["c04"]), documents=docs, embedder=embedder)
        assert outcome.state == "not_found" and len(provider.calls) == 1
        asked.append(embeds.embed_calls)
    assert asked[0] == asked[1] and len(asked[0]) == 1


def test_only_a_topic_the_notes_miss_is_looked_for_by_parts(
    db: Db, monkeypatch: pytest.MonkeyPatch
) -> None:
    path, _ = db

    def never(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("looked for by parts")

    monkeypatch.setattr(reply_module, "part_evidence", never)
    for kind, question in (("topic", PAYMENTS), ("detail", ASKED["c04"])):
        provider = FakeProvider([plan_reply(kind=kind, standalone=question), points_reply()])
        run(provider, path, ask(question), documents=FakeDocs(2, [hit(7, RATE)]))
        assert len(provider.calls) == 2


@pytest.mark.parametrize(
    ("question", "near", "about_a_meeting"),
    [
        (OUTAGE, 0.65, True),  # a note reaches the bar, by its words and its meaning
        (REFUNDS, 0.1, False),  # none does
        (PAYMENTS, None, True),  # and both by words alone, the embedder down
        (OUTAGE, None, False),
    ],
)
def test_a_details_lines_are_fewer_only_beside_passages_no_note_is_about(
    db: Db, question: str, near: float | None, about_a_meeting: bool
) -> None:
    """A weak passage beside a question the notes are about takes none of its lines."""
    path, _ = db
    lines: list[str] = []
    for docs in (None, FakeDocs(2, []), FakeDocs(2, [hit(7, RATE)])):
        provider = FakeProvider([plan_reply(kind="detail", standalone=question), points_reply()])
        meaning = Down([]) if near is None else Near("outage", {question: near})
        embedder = Embedder(meaning, "fake-embed")
        run(provider, path, ask(question), documents=docs, embedder=embedder)
        sent = provider.calls[1][-1].content
        lines.append(sent[: sent.rindex("\n</lines>")])
    today, none_found, beside = lines
    assert none_found == today
    if about_a_meeting:
        assert beside == today
    else:
        assert estimate_tokens(beside) <= PART_LINES_TOKENS < estimate_tokens(today)


def test_a_detail_beside_passages_embeds_nothing_more(db: Db) -> None:
    """The notes are scored once, for which meetings to read and for the bar alike."""
    path, _ = db
    asked: list[int] = []
    for docs in (None, FakeDocs(2, [hit(7, RATE)])):
        provider = FakeProvider([plan_reply(kind="detail", standalone=OUTAGE), points_reply()])
        embeds = outage_provider()
        run(provider, path, ask(OUTAGE), documents=docs, embedder=Embedder(embeds, "fake-embed"))
        asked.append(len(embeds.embed_calls))
    assert asked[0] == asked[1]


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


NAMED = "Salary review of Priya Raman.pdf"


class UnreadableNames(FakeDocs):
    def names(self) -> list[str]:
        raise sqlite3.OperationalError(f"database is locked reading {NAMED}")


def test_the_plan_call_is_given_the_documents_names_and_none_are_logged(db: Db) -> None:
    path, _ = db
    docs = FakeDocs(1, [hit(7, RATE)], file_names=[NAMED])
    provider = FakeProvider(
        [plan_reply(kind="topic", standalone=PAYMENTS), points_reply((RATE, ["d:1"]))]
    )
    with capture_logs() as logs:
        outcome, _ = run(provider, path, ask(PAYMENTS), documents=docs)
    assert f"<documents>\n{NAMED}\n</documents>" in provider.calls[0][-1].content
    assert outcome.state == "answered"
    assert NAMED not in repr(logs)


def test_names_that_cannot_be_read_leave_the_plan_without_them(db: Db) -> None:
    path, _ = db
    replies = [plan_reply(kind="general")]
    today, broken = FakeProvider(list(replies)), FakeProvider(list(replies))
    before, _ = run(today, path, ask(PAYMENTS))
    with capture_logs() as logs:
        after, _ = run(broken, path, ask(PAYMENTS), documents=UnreadableNames(1))
    assert _sent(broken) == _sent(today)
    assert (after.state, after.kind, after.prompt_version) == (
        before.state,
        before.kind,
        before.prompt_version,
    )
    failed = [e for e in logs if e["event"] == "document_names_failed"]
    assert failed == [
        {"event": "document_names_failed", "kind": "OperationalError", "log_level": "warning"}
    ]
    assert NAMED not in repr(logs)
