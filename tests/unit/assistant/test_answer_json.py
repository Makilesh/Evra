"""The stored shapes of a My meetings answer (RULINGs 10, 12, 16, 17): lists, points and ask-back
JSON, the choices and chips code builds, the coverage line and the rows a later plan sees. Pure
functions of their inputs."""

import dataclasses
import json
from datetime import date

from evra.assistant import answer_json
from evra.assistant.compose import answer_text
from evra.assistant.dates import DateRange
from evra.assistant.grounded import Point
from evra.assistant.lookups import ListAnswer
from evra.assistant.plan import Row, plan_from_json, plan_to_json
from evra.store.people import Person
from tests.unit.assistant.reply_harness import a_plan, message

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
