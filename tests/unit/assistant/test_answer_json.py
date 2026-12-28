"""The stored shapes of a My meetings answer (RULINGs 10, 12, 16-18): lists, points and ask-back
JSON, the choices and chips code builds and the plans they run, the coverage line and the rows a
later plan sees. Pure functions of their inputs."""

import dataclasses
import json
from datetime import date

from evra.assistant import answer_json
from evra.assistant.commands import code_plan
from evra.assistant.compose import answer_text
from evra.assistant.dates import DateRange, resolve_range
from evra.assistant.grounded import CitedPassage, Point
from evra.assistant.lookups import ListAnswer, Scope, scope_of
from evra.assistant.plan import Row, plan_from_json, plan_to_json
from evra.store.people import Person
from tests.unit.assistant.reply_harness import a_plan, message
from tools.assistant_fixture import NOW

WEEK = DateRange(date(2026, 11, 16), date(2026, 11, 22))
PROMISES = ListAnswer(
    what="promises",
    ids=("a", "b"),
    count=2,
    meetings=1,
    side="both",
    overdue=False,
    dates=None,
    lines=("You: Send the plan (due 2026-11-20)", "Them: Review it"),
    meeting_ids=("m1",),
)
OVERDUE, THEIRS, MINE = {"chip": "only_overdue"}, {"chip": "theirs_only"}, {"chip": "mine_only"}


def test_a_list_entry_has_the_stored_shape() -> None:
    dated = dataclasses.replace(PROMISES, side="you", dates=WEEK)
    assert answer_json.list_entry(dated) == {
        "what": "promises",
        "ids": ["a", "b"],
        "count": 2,
        "meetings": 1,
        "side": "you",
        "overdue": False,
        "from": "2026-11-16",
        "to": "2026-11-22",
        "lines": ["You: Send the plan (due 2026-11-20)", "Them: Review it"],
    }
    empty = ListAnswer("decisions", (), 0, 0, "both", False, None)
    entry = answer_json.list_entry(empty)
    assert (entry["from"], entry["to"], entry["lines"]) == (None, None, [])
    # what the history reads (answer_text), with no database
    listed = message(1, "assistant", kind="list", answer={"lists": [entry]})
    assert answer_text(listed) == "0 decisions:"


def test_answers_keep_their_plan_and_offer() -> None:
    plan = a_plan(kind="topic", standalone="When does it ship?", dates=WEEK)
    point = Point("It ships on Tuesday.", ("m6",), ("u1", "u2"))
    points = answer_json.points_answer([point], plan, [THEIRS], offer="general")
    assert points == {
        "points": [
            {"text": "It ships on Tuesday.", "meeting_ids": ["m6"], "utterance_ids": ["u1", "u2"]}
        ],
        "plan": plan_to_json(plan),
        "chips": [THEIRS],
        "offer": "general",
    }
    assert "offer" not in answer_json.points_answer([], plan, [])
    listed = answer_json.lists_answer([PROMISES], plan, [])
    assert listed == {
        "lists": [answer_json.list_entry(PROMISES)],
        "plan": plan_to_json(plan),
        "chips": [],
    }
    asked = answer_json.ask_answer("when", answer_json.date_choices(), plan)
    assert asked == {
        "ask": "when",
        "choices": [
            {"kind": "dates", "when": "this_week"},
            {"kind": "dates", "when": "last_week"},
            {"kind": "dates", "when": "this_month"},
        ],
        "plan": plan_to_json(plan),
    }
    for stored in (points, listed, asked):
        assert json.loads(json.dumps(stored)) == stored  # plain JSON
    assert plan_from_json(asked["plan"]) == plan


def test_choices_come_from_code() -> None:
    people = [Person("p1", "Lee Chen"), Person("p2", "Priya Raman")]
    assert answer_json.person_choices(people) == [
        {"kind": "person", "person_id": "p1", "name": "Lee Chen"},
        {"kind": "person", "person_id": "p2", "name": "Priya Raman"},
    ]
    meetings = [{"id": "m8", "title": "Hiring", "started_at": 5, "has_note": True}]
    assert answer_json.meeting_choices(meetings) == [
        {"kind": "meeting", "meeting_id": "m8", "title": "Hiring", "started_at": 5}
    ]


def test_chips_follow_the_rows() -> None:
    assert answer_json.chips([PROMISES], any_overdue=True) == [OVERDUE, THEIRS, MINE]
    assert answer_json.chips([PROMISES], any_overdue=False) == [THEIRS, MINE]
    only_overdue = dataclasses.replace(PROMISES, overdue=True)
    assert answer_json.chips([only_overdue], any_overdue=True) == [THEIRS, MINE]
    theirs = dataclasses.replace(PROMISES, side="them")
    assert answer_json.chips([theirs], any_overdue=True) == [OVERDUE]
    empty = dataclasses.replace(PROMISES, ids=(), count=0, meetings=0, lines=(), meeting_ids=())
    assert answer_json.chips([empty], any_overdue=False) == []
    decisions = dataclasses.replace(PROMISES, what="decisions")
    assert answer_json.chips([decisions], any_overdue=True) == []  # only promises filter
    priya, lee = Person("p2", "Priya Raman"), Person("p1", "Lee Chen")
    catch_up = {"chip": "catch_up", "person_id": "p2", "name": "Priya Raman"}
    assert answer_json.chips(named=[priya]) == [catch_up]
    assert answer_json.chips([theirs], any_overdue=True, named=[priya]) == [OVERDUE, catch_up]
    assert answer_json.chips(named=[priya, lee]) == []


def test_named_people_are_the_labels_of_the_answers_meetings() -> None:
    priya, sam = Person("p2", "Priya Raman"), Person("p3", "Sam Okafor")
    by_meeting = {"m1": priya, "m4": priya, "m2": sam}
    assert answer_json.named_people(["m1", "m4", "m5"], by_meeting) == [priya]  # m5: no label
    assert answer_json.named_people(["m2", "m1"], by_meeting) == [sam, priya]
    assert answer_json.named_people([], by_meeting) == []


def test_coverage_line() -> None:
    assert answer_json.coverage(searched=9, read=3, dates=WEEK, source="notes") == {
        "searched": 9,
        "read": 3,
        "from": "2026-11-16",
        "to": "2026-11-22",
        "source": "notes",
    }
    undated = answer_json.coverage(searched=8, read=0, dates=None, source="lines")
    assert (undated["from"], undated["to"], undated["source"]) == (None, None, "lines")


def test_coverage_documents_only_when_searched() -> None:
    line = answer_json.coverage(searched=9, read=3, dates=None, source="notes", documents=2)
    assert line["documents"] == 2
    for searched in ({}, {"documents": 0}):
        assert "documents" not in answer_json.coverage(
            searched=9, read=3, dates=None, source="notes", **searched
        )


def test_points_answer_writes_passages_only_when_cited() -> None:
    plan = a_plan(kind="topic", standalone="How many requests?")
    cited = CitedPassage("doc-1", "c-7", "Payments handbook.pdf", "pdf", 4, "", 1)
    points = [
        Point("It ships on Tuesday.", ("m6",), ()),
        Point("It allows 300 requests a minute.", (), (), (cited,)),
    ]
    first, second = answer_json.points_answer(points, plan, [])["points"]
    assert "passages" not in first
    assert second == {
        "text": "It allows 300 requests a minute.",
        "meeting_ids": [],
        "utterance_ids": [],
        "passages": [
            {
                "document_id": "doc-1",
                "chunk_id": "c-7",
                "name": "Payments handbook.pdf",
                "ext": "pdf",
                "page": 4,
                "heading": "",
                "part": 1,
            }
        ],
    }


def test_rows_are_the_last_list_answers_rows() -> None:
    answer = {
        "lists": [
            {"what": "promises", "ids": ["a", "b"], "lines": ["You: Send it", "Them: Review it"]},
            {"what": "open_questions", "ids": ["q"], "lines": ["Who reviews it?"]},
            {"what": "meetings", "ids": ["m"], "lines": ["Hiring (2026-11-25)"]},
            {"what": "decisions", "ids": ["d"], "lines": ["Ship on Tuesday."]},
        ]
    }
    listed = [
        message(0, "user", "What's open?"),
        message(1, "assistant", kind="list", answer=answer),
    ]
    assert answer_json.last_rows(listed) == (
        Row(1, "promise:a", "You: Send it"),
        Row(2, "promise:b", "Them: Review it"),
        Row(3, "question:q", "Who reviews it?"),
        Row(4, "meeting:m", "Hiring (2026-11-25)"),
        Row(5, "decision:d", "Ship on Tuesday."),
    )
    # a failed answer and a General one are not the last answer; a topic has no rows
    later = [
        *listed,
        message(2, "user", "And?"),
        message(3, "assistant", state="failed"),
        message(4, "user", "/general hi", mode="general"),
        message(5, "assistant", "Hello.", mode="general"),
    ]
    assert answer_json.last_rows(later) == answer_json.last_rows(listed)
    topic = [*later, message(6, "user", "The budget?"), message(7, "assistant", answer={})]
    assert answer_json.last_rows(topic) == ()
    assert answer_json.last_rows([]) == ()


def test_after_ask_picks_the_kind_the_choice_runs() -> None:
    table = [
        (("promises",), "who", "list"),
        (("open_questions",), "who", "list"),
        (("meetings",), "when", "list"),
        (("decisions", "lines"), "which_meeting", "list"),
        (("lines",), "who", "detail"),
        (("notes", "lines"), "who", "detail"),
        (("notes",), "who", "topic"),
        ((), "who", "catchup"),
        ((), "which_meeting", "topic"),
        ((), "when", "topic"),
    ]
    for lookups, ask, kind in table:
        plan = a_plan(kind="ask_back", ask=ask, lookups=lookups)
        assert answer_json.after_ask(plan) == kind, (lookups, ask)


def test_a_dates_choice_resolves_its_words() -> None:
    plan = a_plan(date_words="the week before last", person_ids=("p2",), lookups=("promises",))
    for when, words in (
        ("this_week", "this week"),
        ("last_week", "last week"),
        ("this_month", "this month"),
    ):
        chosen = answer_json.apply_choice(plan, {"kind": "dates", "when": when}, NOW)
        assert chosen.dates is not None and chosen.dates == resolve_range(words, NOW)
        assert chosen == dataclasses.replace(plan, date_words=words, dates=chosen.dates)


def test_a_person_choice_keeps_the_dates() -> None:
    plan = a_plan(
        kind="catchup",
        dates=WEEK,
        date_words="last week",
        person_ids=("p1", "p2"),
        meeting_ids=("m",),
    )
    choice = {"kind": "person", "person_id": "p3", "name": "Sam Okafor"}
    assert answer_json.apply_choice(plan, choice, NOW) == dataclasses.replace(
        plan, person_ids=("p3",)
    )


def test_a_meeting_choice_scopes_to_that_meeting() -> None:
    plan = a_plan(
        lookups=("decisions",),
        dates=WEEK,
        date_words="Friday",
        person_ids=("p1",),
        meeting_ids=("m3",),
        standalone="What did we decide in my Friday 1:1 with Lee?",
    )
    choice = {"kind": "meeting", "meeting_id": "m7", "title": "Indexer", "started_at": 5}
    chosen = answer_json.apply_choice(plan, choice, NOW)
    assert scope_of(chosen) == Scope(meeting_ids=("m7",))
    assert chosen == dataclasses.replace(
        plan, meeting_ids=("m7",), dates=None, date_words="", person_ids=()
    )


def test_chips_become_plans() -> None:
    plan = a_plan(
        lookups=("promises", "decisions"),
        dates=WEEK,
        date_words="last week",
        person_ids=("p2",),
        meeting_ids=("m4",),
        action="tick_done",
        row_refs=("promise:a",),
    )
    listed = dataclasses.replace(plan, lookups=("promises",), action="none", row_refs=())
    assert answer_json.apply_chip(plan, OVERDUE) == dataclasses.replace(listed, overdue=True)
    assert answer_json.apply_chip(plan, THEIRS) == dataclasses.replace(listed, side="them")
    assert answer_json.apply_chip(plan, MINE) == dataclasses.replace(listed, side="you")
    topic = dataclasses.replace(plan, kind="topic", overdue=True)  # whatever ran, a list runs now
    assert answer_json.apply_chip(topic, MINE) == dataclasses.replace(
        listed, overdue=True, side="you"
    )
    catch_up = {"chip": "catch_up", "person_id": "p2", "name": "Priya Raman"}
    assert answer_json.apply_chip(plan, catch_up) == code_plan("catchup", person_ids=("p2",))
