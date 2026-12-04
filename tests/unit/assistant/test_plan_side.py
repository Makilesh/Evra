"""Whose promises a question asks for, read from the owner's own words over the plan's `side`
(final review W1): "my promises", "I promised" and "I owe" are the owner's; "owe me", "they" and
the like stay as the plan has them; "open with {label}", naming no side, is both sides of the
1:1."""

import json
from typing import Literal

import pytest

from evra.assistant.plan import make_plan
from tests.unit.assistant.test_plan import SYSTEM, lists
from tests.unit.notes.fakes import FakeProvider
from tools.assistant_fixture import NOW

Side = Literal["you", "them", "both"]


def side_of(question: str, planned: Side) -> str:
    reply = json.dumps({"kind": "list", "lookups": ["promises"], "side": planned})
    plan = make_plan(
        FakeProvider([reply]),
        model="fake:1b",
        system=SYSTEM,
        turns=[],
        lists=lists(),
        question=question,
        now=NOW,
    )
    return plan.side


@pytest.mark.parametrize(
    ("question", "planned", "side"),
    [
        # the owner's own words say the owner's
        ("Which of my promises are overdue?", "both", "you"),
        ("What did I promise last week?", "them", "you"),
        ("What do I owe Priya?", "both", "you"),
        ("What have I promised Sam?", "them", "you"),
        ("Which promises with Lee are mine?", "both", "you"),
        # the other side's words stay as planned
        ("What does Priya owe me?", "them", "them"),
        ("What do they owe me?", "both", "both"),
        ("What did they promise me?", "them", "them"),
        # both sides named, or none: as planned
        ("What do I owe them and what do they owe me?", "you", "you"),
        ("What's overdue?", "both", "both"),
        ("What's open?", "them", "them"),
        # "with" a label and no side: the 1:1's promises both ways
        ("Which promises are still open with Lee?", "them", "both"),
        ("What's still open with Priya Raman?", "you", "both"),
        # "with" someone who is not a label: as planned
        ("Which promises are still open with Alex?", "them", "them"),
    ],
)
def test_the_owners_words_say_whose_promises(question: str, planned: Side, side: str) -> None:
    assert side_of(question, planned) == side
