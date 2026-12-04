"""Each My meetings kind as one reply answers it (spec §5.5, §5.8): catch-up through A13 v3 and
asking who when it can't tell, decline, which meeting, detail from the lines, `/general` once in
General, a scope read from the plan's dates and people, and a stored list that keeps its rows as
history lines."""

from pathlib import Path

import pytest

from evra.assistant.answer_json import apply_choice
from evra.assistant.compose import answer_text, general_system, history_turns
from evra.assistant.grounded import line_evidence
from evra.assistant.lookups import Scope, meetings_in
from evra.assistant.plan import plan_from_json
from evra.store.db import connect
from evra.store.meetings import MeetingStore
from tests.unit.assistant.reply_harness import (
    Db,
    ask,
    brief_reply,
    fixture_db,
    message,
    plan_reply,
    points_reply,
    rows,
    run,
    stored,
)
from tests.unit.notes.fakes import FakeProvider
from tools.assistant_fixture import NOW

OUTAGE = "How long did the outage last?"
PAYMENTS = "What did we discuss about the payments API?"
DESIGNER = ("One additional designer will be hired next year.", ["m:1"])  # m:1 is Priya's m8


@pytest.fixture
def db(tmp_path: Path) -> Db:
    return fixture_db(tmp_path)


def test_catch_up_runs_the_brief(db: Db) -> None:
    path, ids = db
    invented = ("The tooling budget is 90 thousand dollars.", ["m:2"])  # no note says 90
    provider = FakeProvider(
        [plan_reply(kind="catchup", labels=[2]), brief_reply(DESIGNER, invented)]
    )
    outcome, seen = run(provider, path, ask("Catch me up on Priya"))
    assert (outcome.state, outcome.kind, outcome.text) == ("answered", "catchup", "")
    assert seen.stages == [("planning", None), ("reading", None), ("checking", 2)]
    assert outcome.answer is not None
    assert outcome.answer["points"] == [
        {"text": DESIGNER[0], "meeting_ids": [ids["m8"]], "utterance_ids": []}
    ]
    assert outcome.answer["chips"] == []  # it is already a catch-up on her
    assert outcome.coverage == {
        "searched": 3,
        "read": 3,
        "from": None,
        "to": None,
        "source": "notes",
    }
    assert (outcome.meeting_ids, outcome.dropped) == ((ids["m8"],), 1)
    assert outcome.prompt_version.startswith("a20-v1+a14-v5+a13-")
    assert provider.calls[1][0].content != provider.calls[0][0].content  # A13's own system


def test_catch_up_asks_who_unless_it_has_one_person(db: Db) -> None:
    path, ids = db
    several = FakeProvider([plan_reply(kind="catchup", labels=[1, 2])])
    asked, _ = run(several, path, ask("Catch me up on Lee and Priya"))
    assert asked.answer is not None
    assert (asked.kind, asked.answer["ask"], len(several.calls)) == ("ask_back", "who", 1)
    plan = plan_from_json(asked.answer["plan"])
    assert plan.kind == "catchup"
    # the owner picks Priya: the stored plan runs with her alone, with no plan call
    [priya] = [c for c in asked.answer["choices"] if c["name"] == "Priya Raman"]
    brief = FakeProvider([brief_reply(DESIGNER)])
    chosen = apply_choice(plan, priya, NOW)
    assert chosen.person_ids == (ids["Priya Raman"],)
    caught_up, seen = run(brief, path, ask("Priya Raman", plan=chosen))
    assert (caught_up.state, caught_up.kind, len(brief.calls)) == ("answered", "catchup", 1)
    assert seen.stages == [("reading", None), ("checking", 1)]
    # /catchup with no one it can match asks who, and calls no model at all
    for text in ("/catchup", "/catchup Jordan"):
        quiet = FakeProvider([])
        command, _ = run(quiet, path, ask(text))
        assert command.answer is not None and quiet.calls == []
        assert (command.kind, command.answer["ask"]) == ("ask_back", "who")
        assert plan_from_json(command.answer["plan"]).kind == "catchup"
    # the starter carries its person; one without a person asks who
    starter = FakeProvider([brief_reply(DESIGNER)])
    priya_id = ids["Priya Raman"]
    started, _ = run(starter, path, ask("Catch me up", preset="catch_up", person_id=priya_id))
    assert (started.kind, len(starter.calls)) == ("catchup", 1)
    for preset, kind in (("catch_up", "catchup"), ("open_from_last", "list")):
        alone, _ = run(FakeProvider([]), path, ask("Catch me up", preset=preset))
        assert alone.answer is not None
        assert (alone.kind, alone.answer["ask"]) == ("ask_back", "who")
        assert plan_from_json(alone.answer["plan"]).kind == kind


def test_a_model_ask_back_runs_its_kind_after_the_choice(db: Db) -> None:
    path, ids = db
    question = "What did Jordan promise me?"
    provider = FakeProvider(
        [plan_reply(kind="ask_back", ask="who", lookups=["promises"], standalone=question)]
    )
    asked, _ = run(provider, path, ask(question))
    assert asked.answer is not None
    assert (asked.kind, asked.answer["ask"]) == ("ask_back", "who")  # the message keeps both
    plan = plan_from_json(asked.answer["plan"])
    assert plan.kind == "list"  # what runs once the owner has said who (RULING 18)
    first = asked.answer["choices"][0]
    assert first["name"] == "Lee Chen"
    outcome, seen = run(provider, path, ask(first["name"], plan=apply_choice(plan, first, NOW)))
    assert len(provider.calls) == 1  # the first reply's plan, over both replies
    assert (outcome.state, outcome.kind, seen.stages) == ("answered", "list", [])
    assert outcome.answer is not None
    [entry] = outcome.answer["lists"]
    assert set(entry["ids"]) == rows("Which promises are still open with Lee?", ids)


def test_a_meeting_choice_answers_from_that_meeting(db: Db) -> None:
    path, ids = db
    question = "What did we decide in my Friday 1:1 with Lee?"
    provider = FakeProvider(
        [
            plan_reply(
                kind="ask_back",
                ask="which_meeting",
                labels=[1],
                dates="Friday",  # 20 November: Lee's 1:1s were on the 10th and the 23rd
                lookups=["decisions"],
                standalone=question,
            )
        ]
    )
    asked, _ = run(provider, path, ask(question))
    assert asked.answer is not None
    choices = asked.answer["choices"]
    assert [c["meeting_id"] for c in choices] == [ids["m7"], ids["m3"]]
    plan = plan_from_json(asked.answer["plan"])
    assert (plan.kind, plan.person_ids) == ("list", (ids["Lee Chen"],))
    chosen = apply_choice(plan, choices[1], NOW)  # the 10 November 1:1
    outcome, _ = run(provider, path, ask(str(choices[1]["title"]), plan=chosen))
    assert len(provider.calls) == 1
    assert outcome.answer is not None
    [entry] = outcome.answer["lists"]
    assert (entry["what"], entry["from"], entry["to"]) == ("decisions", None, None)
    assert entry["ids"] == [ids["m3.d1"]] and outcome.meeting_ids == (ids["m3"],)


def test_decline_says_why_with_no_answer_call(db: Db) -> None:
    path, _ = db
    provider = FakeProvider([plan_reply(kind="decline", decline="mood")])
    outcome, _ = run(provider, path, ask("Was Priya upset with me?"))
    assert (outcome.state, outcome.kind, outcome.reason) == ("answered", "decline", "mood")
    assert (outcome.answer, len(provider.calls)) == (None, 1)
    assert answer_text(stored(1, outcome)).startswith("Declined: it does not judge moods")


def test_which_meeting_offers_the_newest_in_scope(db: Db) -> None:
    path, ids = db

    def chosen(**plan: object) -> list[str]:
        provider = FakeProvider([plan_reply(kind="ask_back", ask="which_meeting", **plan)])
        outcome, _ = run(provider, path, ask("Did she agree to it in that meeting?"))
        assert outcome.answer is not None and outcome.answer["ask"] == "which_meeting"
        choices = outcome.answer["choices"]
        assert all(set(c) == {"kind", "meeting_id", "title", "started_at"} for c in choices)
        assert outcome.meeting_ids == tuple(c["meeting_id"] for c in choices)  # titles are kept
        return [c["meeting_id"] for c in choices]

    assert chosen(labels=[2]) == [ids["m8"], ids["m4"], ids["m1"]]  # Priya's
    assert chosen() == [ids[k] for k in ("m8", "m7", "m6", "m5", "m4")]  # the five newest
    # Lee and a Friday with no meeting with Lee: his newest meetings
    assert chosen(labels=[1], dates="Friday") == [ids["m7"], ids["m3"]]


def test_detail_reads_the_lines(db: Db) -> None:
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
    provider = FakeProvider(
        [
            plan_reply(kind="detail", standalone=OUTAGE, lookups=["lines"]),
            points_reply(("The outage lasted 47 minutes.", [fact])),
        ]
    )
    outcome, seen = run(provider, path, ask(OUTAGE))
    assert (outcome.state, outcome.kind) == ("answered", "detail")
    assert seen.stages == [("planning", None), ("reading", evidence.read), ("checking", 1)]
    assert outcome.answer is not None
    assert outcome.answer["points"] == [
        {
            "text": "The outage lasted 47 minutes.",
            "meeting_ids": [ids["m5"]],
            "utterance_ids": [said.id],
        }
    ]
    assert outcome.answer["chips"] == []  # m5 has no "with" name
    assert outcome.coverage == {
        "searched": 8,
        "read": evidence.read,
        "from": None,
        "to": None,
        "source": "lines",
    }


def test_a_topic_reads_what_its_dates_and_people_scope(db: Db) -> None:
    path, _ = db
    # Priya's three meetings, though the plan also names one of Sam's (RULING 6)
    question = "What did Priya and I say about the tooling budget?"
    priya = FakeProvider(
        [
            plan_reply(kind="topic", labels=[2], meetings=[3], standalone=question),
            points_reply(found=False),
        ]
    )
    outcome, _ = run(priya, path, ask(question))
    assert outcome.coverage is not None and outcome.coverage["searched"] == 3
    # last week's two meetings, and the dates the coverage line shows
    last_week = FakeProvider(
        [plan_reply(kind="topic", dates="last week", standalone=PAYMENTS), points_reply()]
    )
    dated, _ = run(last_week, path, ask(PAYMENTS))
    assert dated.coverage is not None
    assert (dated.coverage["searched"], dated.coverage["from"], dated.coverage["to"]) == (
        2,
        "2026-11-16",
        "2026-11-22",
    )


def test_slash_general_answers_in_general_once(db: Db) -> None:
    path, _ = db
    history = [
        message(0, "user", "Capital of France?", mode="general"),
        message(1, "assistant", "Paris.", mode="general"),
        message(2, "user", "What did I promise?"),
        message(3, "assistant", "Two things."),
    ]
    provider = FakeProvider([], streams=["Objectives and key results."])
    outcome, seen = run(provider, path, ask("/general what is OKR"), history=history)
    assert provider.calls == []  # no plan
    assert (outcome.state, outcome.kind, outcome.text) == (
        "answered",
        "answer",
        "Objectives and key results.",
    )
    [(messages, *_)] = provider.stream_calls
    assert messages[0].content == general_system(today=NOW.date())
    assert messages[-1].content.endswith("\nwhat is OKR")
    # a General answer sees every earlier turn, the General ones too
    assert [m.content for m in messages[1:-1]] == [
        "Capital of France?",
        "Paris.",
        "What did I promise?",
        "Two things.",
    ]
    assert seen.stages == [("writing", None)]


def test_a_stored_list_keeps_its_rows_as_lines(db: Db) -> None:
    path, _ = db
    outcome, _ = run(FakeProvider([]), path, ask("/week"))
    assert outcome.answer is not None
    entries = outcome.answer["lists"]
    assert [e["what"] for e in entries] == ["promises", "decisions", "open_questions"]
    keys = {"what", "ids", "count", "meetings", "side", "overdue", "from", "to", "lines"}
    for entry in entries:
        assert set(entry) == keys  # RULING 10's shape
        assert isinstance(entry["lines"], list) and isinstance(entry["ids"], list)
        assert len(entry["lines"]) == len(entry["ids"]) == entry["count"]
        assert (entry["from"], entry["to"]) == ("2026-11-23", "2026-11-29")
    promises = entries[0]
    self_review = "You: Send self-review to Priya next week (due 2026-12-04)"
    assert self_review in promises["lines"]
    # the history reads the lines stored with the answer, never the database
    history = [message(0, "user", "/week"), stored(1, outcome)]
    [turn] = history_turns(history, mode="meetings", after=-1)
    assert turn.answer.startswith(f"{promises['count']} open promises from 2 meetings")
    assert f"- {self_review}" in turn.answer
    # and the next plan sees those rows as R1…
    provider = FakeProvider([plan_reply(kind="general")])
    run(provider, path, ask("Thanks"), history=history)
    last = provider.calls[0][-1].content
    assert f"R1 promise · {promises['lines'][0]}" in last
    assert f"R{promises['count'] + 1} decision · {entries[1]['lines'][0]}" in last
