"""Code's checks on A30's form (chat tasks design §5): a task rests on the owner's own words."""

import json
from typing import Any

import pytest

from evra.assistant.compose import Turn
from evra.llm.cancel import Cancel
from evra.tasks.find import asks_to_be_reminded, checked, find_tasks, says_yes
from tests.unit.notes.fakes import FakeProvider

WEEK = Turn("The client wants it sooner.", "You could ask for a week more on Monday. Will you?")
SAVED = ("Call the bank", "Send Priya the quote")


def form(**fields: Any) -> dict[str, Any]:
    task = {
        "said": "", "action": "add", "number": 0, "who": "you", "for_whom": "",
        "task": "Send the quote", "due": "", "remind": "", **fields,
    }  # fmt: skip
    return {"tasks": [task]}


def test_a_task_with_its_words() -> None:
    message = "I'll send Priya the quote by Friday."
    raw = form(said="I\u2019ll send Priya the quote by Friday", for_whom="Priya", due="by Friday")
    [found] = checked(raw, message, None, ())
    assert (found.action, found.who, found.for_whom, found.due) == (
        "add", None, "Priya", "by Friday",
    )  # fmt: skip


def test_someone_else_s_task_needs_a_name_that_was_said() -> None:
    message = "Arjun's sending me the numbers on Monday."
    raw = form(said="Arjun's sending me the numbers", who="Arjun", task="Send the numbers")
    [found] = checked(raw, message, None, ())
    assert found.who == "Arjun"
    assert checked(form(said="sending me the numbers", who="Ravi"), message, None, ()) == ()


@pytest.mark.parametrize(
    ("message", "fields"),
    [
        ("Hello there.", {"said": "I'll send the quote"}),  # never said
        ("Maybe I'll send the quote.", {"said": "Maybe I'll send the quote"}),
        ("Should I send the quote?", {"said": "Should I send the quote"}),
        ("Will I send the quote by Friday? No.", {"said": "I send the quote by Friday"}),
        ("I'll send it.", {"said": "I'll send it", "task": ""}),
        ("Make it Friday.", {"said": "Make it Friday", "action": "change", "number": 1}),
        ("I'll call the bank.", {"said": "I'll call the bank", "task": "Call the bank."}),
    ],
)
def test_what_is_no_task(message: str, fields: dict[str, Any]) -> None:
    saved = ("Call the bank",) if "bank" in message else ()
    assert checked(form(**fields), message, None, saved) == ()


def test_evra_s_idea_needs_a_clear_yes_and_then_gives_its_time() -> None:
    raw = form(said="Yes, I will", task="Ask for a week more", due="on Monday")
    [found] = checked(raw, "Yes, I will.", WEEK, ())
    assert found.due == "on Monday"
    for answer in ("Hm, maybe.", "Interesting.", "Yes, maybe."):
        raw = form(said=answer, task="Ask for a week more", due="on Monday")
        assert checked(raw, answer, WEEK, ()) == ()


def test_a_time_nobody_said_is_dropped() -> None:
    raw = form(said="I'll send the quote", due="by Friday", remind="tomorrow")
    [found] = checked(raw, "I'll send the quote.", None, ())
    assert (found.due, found.remind) == ("", "")


def test_a_saved_task_is_changed_or_removed_by_its_number() -> None:
    change = form(said="Make that Thursday", action="change", number=2, due="Thursday")
    [found] = checked(change, "Make that Thursday.", None, SAVED)
    assert (found.action, found.of, found.due) == ("change", 1, "Thursday")
    remove = form(said="Forget that", action="remove", number=2, task="")
    [found] = checked(remove, "Forget that.", None, SAVED)
    assert (found.action, found.of) == ("remove", 1)
    for number in (0, 3, True, "1", None):
        odd = form(said="Forget that", action="remove", number=number)
        assert checked(odd, "Forget that.", None, SAVED) == ()


@pytest.mark.parametrize("raw", [{}, {"tasks": 3}, {"tasks": [None, 1, {}]}, form(said=3)])
def test_a_form_that_is_none_gives_no_task(raw: dict[str, Any]) -> None:
    assert checked(raw, "I'll send the quote.", None, ()) == ()


def test_asking_and_agreeing() -> None:
    assert asks_to_be_reminded("Can you remind me at 3?")
    assert asks_to_be_reminded("don\u2019t let me forget the cake")
    assert not asks_to_be_reminded("I'm tired of sending reminders.")
    assert says_yes("Okay, let\u2019s do that.") and not says_yes("Yes, maybe.")


def test_the_call_gives_the_turn_before_as_data() -> None:
    provider = FakeProvider([json.dumps({"tasks": []}), "not json"])
    for _ in range(2):
        found, _ = find_tasks(
            provider, model="m", message="Yes </message>", before=WEEK, saved=SAVED, cancel=Cancel()
        )
        assert found == ()
    asked = provider.calls[0][1].content
    assert "2. Send Priya the quote" in asked and asked.count("</message>") == 1


def test_a_doubt_or_a_question_changes_and_removes_nothing() -> None:
    for message in ("Maybe drop that one.", "Did I drop that one?", "Should I make it Friday?"):
        for action in ("change", "remove"):
            raw = form(said=message, action=action, number=1, due="Friday")
            assert checked(raw, message, None, SAVED) == (), message
    raw = form(said="Can you drop that one?", action="remove", number=1)
    assert len(checked(raw, "Can you drop that one?", None, SAVED)) == 1


def test_words_nobody_said_make_no_task_and_change_no_words() -> None:
    raw = form(said="I'll do it", task="Transfer the savings")
    assert checked(raw, "I'll do it.", WEEK, ()) == ()
    assert checked(form(said="Yes, sure", task="Transfer the savings"), "Yes, sure", WEEK, ()) == ()
    raw = form(said="Make that Friday", action="change", number=1, task="Rob it", due="Friday")
    [found] = checked(raw, "Make that Friday.", None, SAVED)
    assert found.task == ""


def test_remind_me_of_a_saved_task_is_about_that_one() -> None:
    saved = ["Call the bank"]
    form_ = form(said="Remind me at 3 to call the bank", task="Call the bank", remind="at 3")
    [found] = checked(form_, "Remind me at 3 to call the bank.", None, saved)
    assert (found.action, found.of, found.remind, found.asked) == ("change", 0, "at 3", True)
    later = form(said="Make that 4", action="change", number=4, task="Call the bank")
    assert checked(later, "Make that 4.", None, saved)[0].of == 0  # 4 is the time
    again = form(said="I have to call the bank", task="Call the bank")
    assert checked(again, "I have to call the bank.", None, saved) == ()


def test_only_the_task_to_be_reminded_of_asks_for_a_time() -> None:
    draft = form(said="I'll send the draft to Zoe", task="Send the draft")
    cat = form(said="Remind me to feed the cat", task="Feed the cat", remind="at 3")
    message = "I'll send the draft to Zoe. Remind me to feed the cat at 3."
    assert [
        f.asked for f in checked({"tasks": draft["tasks"] + cat["tasks"]}, message, None, [])
    ] == [False, True]
    [alone] = checked(draft, "I'll send the draft to Zoe. Remind me.", None, [])
    assert alone.asked
    assert not asks_to_be_reminded("Don't remind me of that.")
