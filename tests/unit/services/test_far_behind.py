"""A chat whose `whole` summary is far behind: 120 My meetings answers, which only `meetings`
folds, then General in the same chat, in the continued one, and what stops the catching up."""

import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from evra.assistant.compose import CARRIED_TOKENS, FOLD_TOKENS, due_fold, whole_turns
from evra.llm.provider import ChatChunk, ChatMessage, LlmTooLong
from evra.notes.context import estimate_tokens
from evra.store.chats import Chat, ChatStore, Message, Summary
from evra.store.db import connect
from tests.unit.services.assistant_harness import WAIT_S, Fake, Harness, until

CONTEXT = 32_768 - 4_096  # what Ollama takes with the reply's room left
ANSWERS = 120


class Context(Fake):
    """Refuses a prompt over the context, as Ollama does; holds its call number `hold_call`."""

    def __init__(self, streams: Sequence[str], hold_call: int | None = None) -> None:
        super().__init__(streams=streams)
        self.hold_call = hold_call
        self.count = 0

    def chat_stream(self, model: str, messages: Any, **kw: Any) -> Iterator[ChatChunk]:
        if sum(estimate_tokens(m.content) for m in messages) > CONTEXT:
            raise LlmTooLong
        self.count += 1
        chunks = super().chat_stream(model, messages, **kw)
        return self._held(chunks, 0, kw["cancel"]) if self.count == self.hold_call else chunks


@pytest.fixture
def h(tmp_path: Path) -> Iterator[Harness]:
    harness = Harness(tmp_path)
    yield harness
    harness.close()


def long_chat(h: Harness, count: int = ANSWERS) -> str:
    turns = [(f"Q{n}?", f"A{n} " + "x" * 1345) for n in range(count)]
    return h.chat("meetings", "A long one", turns)[0]


def kept(h: Harness, chat_id: str) -> tuple[Chat, list[Message]]:
    conn = connect(h.paths.db_path)
    try:
        return ChatStore(conn).get(chat_id), ChatStore(conn).messages(chat_id)
    finally:
        conn.close()


def is_fold(messages: Sequence[ChatMessage]) -> bool:
    return messages[-1].content.startswith("Summarise the conversation below")


def answers(n: int = 60) -> list[str]:
    return ["The answer.", *(f"Folded {i}." for i in range(1, n))]


def test_general_answers_at_once_then_catches_up(h: Harness) -> None:
    chat_id = long_chat(h)
    provider = Context(answers())
    reply = h.service(provider).ask(chat_id, "general", "And in general?")
    until(lambda: h.slot.busy() is False, "caught up")
    final = h.last(reply["answer"]["id"])
    assert (final["state"], final["text"]) == ("answered", "The answer.")
    assert [s["stage"] for s in final["stages"]] == ["writing"]
    calls = [c[0] for c in provider.stream_calls]
    assert not is_fold(calls[0]) and all(is_fold(c) for c in calls[1:])  # none before the answer
    assert calls[0][-2].content.startswith("A119 ")  # it read the newest turns
    chat, messages = kept(h, chat_id)
    whole = chat.summaries["whole"]
    assert chat.summaries["meetings"] == Summary()
    assert whole.text == f"Folded {len(calls) - 1}."
    assert due_fold(messages, "whole", whole) is None
    # every turn went into exactly one step or is still read as it is
    told = [c[-1].content for c in calls[1:]]
    left = [t.question for t, _ in whole_turns(messages, whole.upto)]
    for n in range(ANSWERS):
        assert sum(f"Question: Q{n}?\n" in t for t in told) + (f"Q{n}?" in left) == 1
    for n, text in enumerate(told[1:], start=1):
        assert text.count(f"Folded {n}.") == 1
        assert f"Folded {n}." not in calls[n + 1][0].content  # nor in the system message


def test_a_question_in_the_middle_of_the_steps_goes_first(h: Harness) -> None:
    chat_id = long_chat(h)
    provider = Context(answers(), hold_call=4)  # the answer, two steps, and the third is held
    service = h.service(provider)
    service.ask(chat_id, "general", "First?")
    assert provider.held.wait(WAIT_S)
    [shown] = service.list_chats()
    assert shown["replying"] is False  # its answer is there
    done, messages = kept(h, chat_id)
    assert done.summaries["whole"].text == "Folded 2."
    second = service.ask(chat_id, "general", "Second?")
    assert second["ok"] is True
    until(lambda: h.slot.busy() is False, "caught up")
    assert h.last(second["answer"]["id"])["state"] == "answered"
    after = provider.stream_calls[4][0]
    assert after[-1].content.endswith("Second?") and "Folded 2." in after[0].content
    chat, messages = kept(h, chat_id)
    assert due_fold(messages, "whole", chat.summaries["whole"]) is None


@pytest.mark.parametrize("what", ["recording", "note"])
def test_a_recording_or_a_note_ends_the_catching_up(h: Harness, what: str) -> None:
    chat_id = long_chat(h)
    provider = Context(answers(), hold_call=3)
    h.service(provider).ask(chat_id, "general", "First?")
    assert provider.held.wait(WAIT_S)
    if what == "recording":
        h.recording = True  # ends the step under way
    else:
        h.writing = True  # waits for the step under way, not for the rest
        provider.release()
    until(lambda: h.slot.busy() is False, "ended")
    assert provider.count == 3
    whole = kept(h, chat_id)[0].summaries["whole"]
    assert whole.text == ("Folded 1." if what == "recording" else "Folded 2.") and whole.upto > 0


def test_a_failed_step_keeps_the_ones_before(h: Harness) -> None:
    chat_id = long_chat(h)
    provider = Context(answers())
    real, calls = provider.chat_stream, 0

    def fails_at_the_third(*a: Any, **kw: Any) -> Iterator[ChatChunk]:
        nonlocal calls
        calls += 1
        if calls == 3:
            raise LlmTooLong
        return real(*a, **kw)

    provider.chat_stream = fails_at_the_third  # type: ignore[method-assign]
    reply = h.service(provider).ask(chat_id, "general", "First?")
    until(lambda: h.slot.busy() is False, "ended")
    assert h.last(reply["answer"]["id"])["state"] == "answered"
    assert kept(h, chat_id)[0].summaries["whole"].text == "Folded 1."
    assert calls == 3


@pytest.mark.parametrize("count", [110, 116, 123])
def test_the_newest_answer_stays_out_of_the_steps(h: Harness, count: int) -> None:
    """Shorter replaces it, so a summary must not hold the one it replaced."""
    chat_id = long_chat(h, count)
    long = "LONG " + "y" * 5995
    provider = Context([long, *(f"Folded {i}." for i in range(1, 60))])
    service = h.service(provider)
    first = service.ask(chat_id, "general", "And in general?")
    until(lambda: h.slot.busy() is False, "caught up")
    folds = [c[0][-1].content for c in provider.stream_calls if is_fold(c[0])]
    assert len(folds) > 1 and not any("LONG" in told for told in folds)
    provider.streams = ["SHORT.", "Next.", *answers()]
    assert service.regenerate(first["answer"]["id"], "shorter")["ok"] is True
    until(lambda: h.slot.busy() is False, "shorter")
    service.ask(chat_id, "general", "And then?")
    until(lambda: h.slot.busy() is False, "next")
    [asked] = [c[0] for c in provider.stream_calls if c[0][-1].content.endswith("And then?")]
    assert [m.content for m in asked[-3:-1]] == ["And in general?", "SHORT."]


def test_closing_the_app_ends_the_steps(h: Harness) -> None:
    chat_id = long_chat(h)
    provider = Context(answers(), hold_call=3)
    service = h.service(provider)
    service.ask(chat_id, "general", "First?")
    assert provider.held.wait(WAIT_S)
    service.shutdown()
    until(lambda: service._running is None, "ended")
    assert provider.count == 3
    assert kept(h, chat_id)[0].summaries["whole"].text == "Folded 1."


def test_closing_the_app_while_it_answers_starts_no_step(h: Harness) -> None:
    chat_id = long_chat(h)
    provider = Context(answers(), hold_call=1)
    service = h.service(provider)
    reply = service.ask(chat_id, "general", "First?")
    assert provider.held.wait(WAIT_S)
    service.shutdown()
    provider.release()
    until(lambda: service._running is None, "ended")
    assert h.last(reply["answer"]["id"])["state"] == "answered"  # the answer is not cut short
    assert provider.count == 1


def test_the_log_times_the_answer_not_the_steps(h: Harness) -> None:
    chat_id = long_chat(h)
    provider = Context(answers(), hold_call=2)
    with capture_logs() as logs:
        h.service(provider).ask(chat_id, "general", "First?")
        assert provider.held.wait(WAIT_S)
        time.sleep(1.5)  # the first step takes this long
        provider.release()
        h.ended(2)  # as the steps begin, and once they are done
        until(lambda: any(e["event"] == "assistant_reply" for e in logs), "logged")
    [line] = [e for e in logs if e["event"] == "assistant_reply"]
    assert line["seconds"] < 1.5


def test_the_continued_chat_carries_the_newest_that_fits(h: Harness) -> None:
    chat_id = long_chat(h)
    provider = Context(["Folded.", "The answer."])
    service = h.service(provider)
    new = service.continue_chat(chat_id)["chat"]["id"]
    assert provider.count == 0  # at once: no model call
    carried = kept(h, new)[0].summaries
    for summary in (carried["meetings"], carried["whole"]):
        assert estimate_tokens(summary.text) <= CARRIED_TOKENS and summary.upto == -1
        assert "Question: Q119?\n" in summary.text and "Question: Q0?" not in summary.text
    reply = service.ask(new, "general", "And in general?")
    until(lambda: h.slot.busy() is False, "answered")
    assert h.last(reply["answer"]["id"])["text"] == "The answer."
    fold_messages, answer_messages = (c[0] for c in provider.stream_calls)
    assert sum(m.content.count("Question: Q119?") for m in fold_messages) == 1
    assert "Folded." in answer_messages[0].content


def test_an_old_oversized_summary_is_folded_again(h: Harness) -> None:
    """One that "Continue" stored before the text it carries had a limit."""
    chat_id, _ = h.chat("general", "Continued")
    conn = connect(h.paths.db_path)
    ChatStore(conn).fold(chat_id, "whole", "Oldest. " + "x" * 200_000 + " Newest.", -1)
    conn.close()
    provider = Context(["Folded.", "The answer."])
    reply = h.service(provider).ask(chat_id, "general", "Well?")
    until(lambda: h.slot.busy() is False, "answered")
    assert h.last(reply["answer"]["id"])["state"] == "answered"
    assert " Newest." in provider.stream_calls[0][0][-1].content
    assert kept(h, chat_id)[0].summaries["whole"].text == "Folded."


def test_a_step_is_well_inside_the_context() -> None:
    assert FOLD_TOKENS + CARRIED_TOKENS < CONTEXT / 2
