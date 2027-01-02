"""What is said of a lookup that needs no model, and the check of what a model wrote."""

from typing import Any

import pytest

from evra.talk.look import asked_back, asks_about_meetings, holds, list_said

POINT = "Priya will send the quote for 41,500 by Friday, 20 November."


@pytest.mark.parametrize(
    ("spoken", "held"),
    [
        ("Priya's sending the quote by Friday.", True),
        ("They'll send it by Friday, 20 November. It's for 41,500.", True),
        ("Apparently that's for forty-one thousand five hundred.", True),
        ("Arjun will send it.", False),  # the first word too
        ("It goes to Arjun.", False),
        ("Monday is the date.", False),
        ("It's for 45,000.", False),
        ("It's due in twelve days.", False),
        ("It comes tomorrow.", False),
        ("Priya won't send the quote.", False),
        ("They agreed it with Zorblatt.", False),
    ],
)
def test_what_is_said_rests_on_the_points(spoken: str, held: bool) -> None:
    assert holds(spoken, [POINT]) is held


@pytest.mark.parametrize(
    ("said", "asks"),
    [
        ("Did Priya promise the deck by Friday", True),  # the recogniser gave no "?"
        ("Who promised the deck", True),
        ("What was decided last week", True),
        ("Has Priya sent the deck", True),
        ("Maybe a silly one, but what did Priya promise?", True),
        ("What did Priya promise me, you know?", True),
        ("Should I tell Priya?", False),
        ("What would you do about Priya?", False),
        ("What if Priya leaves?", False),
        ("Priya is on my mind.", False),
        ("How long did the outage last?", False),  # the model's to ask for
    ],
)
def test_a_question_about_what_happened_is_known_by_code(said: str, asks: bool) -> None:
    assert asks_about_meetings(said, ["Priya Nair"]) is asks


def entry(count: int, *lines: str, what: str = "promises") -> dict[str, Any]:
    return {"what": what, "count": count, "lines": list(lines), "overdue": False}


def test_a_list_is_counted_and_its_first_rows_said() -> None:
    rows = [f"You: Task {n} (due 2026-11-20)" for n in range(4)]
    said = list_said([entry(4, *rows)])
    assert said.startswith(
        "I found 4 open promises. You: Task 0, due Friday 20 November. You: Task 1"
    )
    assert "Task 3" not in said and said.endswith("The rest are in the chat.")
    assert list_said([entry(0)]) == "I found no open promises."
    assert list_said([entry(1, "Ship it", what="decisions")]) == "I found 1 decision. Ship it."


def test_a_question_back_names_the_choices() -> None:
    people = [{"kind": "person", "name": n} for n in ("Priya", "Arjun", "Zoe", "Ben")]
    assert asked_back({"ask": "who", "choices": people}) == (
        "Who do you mean: Priya, Arjun or Zoe?"
    )
    when = {"ask": "when", "choices": [{"kind": "dates", "when": "last_week"}]}
    assert asked_back(when) == "Which days do you mean: last week?"
    assert asked_back({"ask": "which_meeting", "choices": []}) == "Which meeting do you mean?"
