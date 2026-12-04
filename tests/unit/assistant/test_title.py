"""Conversation titles (spec §5.3): the first question's own words at once, then one short call
(A19) on the stored conversation proposes a better one, cleaned as a meeting's title is."""

import json
from datetime import date

import pytest
from structlog.testing import capture_logs

from evra.assistant.compose import Turn, compose, general_system
from evra.assistant.title import TITLE_CHARS, TITLE_OUTPUT_TOKENS, first_title, propose_title
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import JSON_SAMPLING, LlmCancelled
from tests.unit.notes.fakes import FakeProvider

SYSTEM = general_system(today=date(2026, 11, 27))
TURNS = [Turn("What did Priya say about hiring?", "She wants two backend roles.")]
A19 = (
    "Write a title for this conversation: at most 6 words, sentence case, no quotes or final"
    " punctuation. Reply with the title only."
)


def propose(provider: FakeProvider, cancel: Cancel | None = None) -> str | None:
    return propose_title(
        provider, model="fake:1b", system=SYSTEM, turns=TURNS, cancel=cancel or Cancel()
    )


def test_first_title_cuts_on_a_word() -> None:
    assert TITLE_CHARS == 60
    assert (
        first_title("  What did   Priya\nsay\tabout hiring? ") == "What did Priya say about hiring?"
    )
    long = "What did we decide about the payments API schema and the rollout plan for December?"
    assert first_title(long) == "What did we decide about the payments API schema and the…"
    assert first_title("w" * 60) == "w" * 60  # 60 exactly: nothing cut
    assert first_title("a" * 60 + " and more") == "a" * 60 + "…"  # the 60th ends a word
    assert first_title("a" * 70) == "a" * 60 + "…"  # one word too long is cut where it must be


def test_a19_is_the_task_as_written() -> None:
    a19 = load_part("a19_chat_title")
    assert a19.version == "a19-v1"
    assert a19.text == A19
    assert TITLE_OUTPUT_TOKENS == 16


def test_proposed_title_is_cleaned() -> None:
    provider = FakeProvider([], streams=['"Priya\'s hiring plan."'])
    with capture_logs() as logs:
        assert propose(provider) == "Priya's hiring plan"
    [(messages, sampling, think, room)] = provider.stream_calls
    assert messages == compose(SYSTEM, TURNS, A19).messages  # on the conversation as stored
    assert (sampling, think, room) == (JSON_SAMPLING, False, TITLE_OUTPUT_TOKENS)
    assert provider.calls == []  # plain text, not JSON
    assert "priya" not in json.dumps(logs).lower()
    # not a usable title: nothing, punctuation only, the placeholder, or a reply cut off
    for unusable in ("", " ... ", "Recording 2026-11-27 17:00"):
        assert propose(FakeProvider([], streams=[unusable])) is None, unusable
    cut = FakeProvider([], streams=["Priya hiring plan and"], truncated=True)
    assert propose(cut) is None


def test_a_stop_ends_the_title_call() -> None:
    stop = Cancel()
    stop.set("title")
    with pytest.raises(LlmCancelled) as raised:
        propose(FakeProvider([], streams=["Hiring plan"]), stop)
    assert raised.value.reason == "title"
