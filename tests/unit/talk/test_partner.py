"""The thinking partner (A27): what it is told of the chat, and its streamed reply."""

from datetime import datetime
from typing import Any

import pytest

from evra.assistant.compose import NOT_HEARD, SUMMARY_TOKENS, SYSTEM_TOKENS, Turn, history_turns
from evra.assistant.general import GENERAL_SAMPLING
from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import ChatChunk, LlmCancelled, LlmUnavailable
from evra.notes.context import LOOKALIKE_GT as GT
from evra.notes.context import LOOKALIKE_LT as LT
from evra.notes.context import estimate_tokens
from evra.talk.partner import (
    TALK_TOKENS,
    PartnerResult,
    asks_for_an_answer,
    partner_system,
    partner_turns,
    reply,
)
from tests.unit.assistant.reply_harness import message
from tests.unit.notes.fakes import FakeProvider

NOW = datetime(2026, 12, 30, 0, 50)
LATER = datetime(2026, 12, 30, 0, 51)


def run(provider: FakeProvider, **kw: Any) -> tuple[PartnerResult, list[str]]:
    seen: list[str] = []
    result = reply(
        provider,
        model="fake:1b",
        summary=kw.get("summary", ""),
        turns=kw.get("turns", []),
        said=kw.get("said", "I might move to Pune."),
        now=kw.get("now", NOW),
        on_delta=kw.get("on_delta", seen.append),
        cancel=kw.get("cancel", Cancel()),
    )
    return result, seen


# --- what it is told ---------------------------------------------------------------------------


def test_the_whole_conversation_in_both_modes() -> None:
    log = [
        message(0, "user", "typed", mode="general"),
        message(1, "assistant", "written", mode="general"),
        message(2, "user", "what did I promise?"),
        message(3, "assistant", "", kind="topic", answer={"points": [{"text": "The deck."}]}),
        message(4, "user", "said aloud", mode="general", spoken_ms=900),
        message(5, "assistant", "Heard whole.", mode="general", spoken_ms=700),
    ]
    assert partner_turns(log, -1) == [
        Turn("typed", "written"),
        Turn("what did I promise?", "The deck."),
        Turn("said aloud", "Heard whole."),
    ]


def test_a_cut_answer_counts_as_said() -> None:
    log = [
        message(0, "user", "Go on."),
        message(1, "assistant", "What had sounded.", mode="general", state="cut", spoken_ms=400),
    ]
    assert partner_turns(log, -1) == [Turn("Go on.", "What had sounded.")]


@pytest.mark.parametrize("state", ["skipped", "failed", "stopped"])
def test_an_answer_nobody_heard_keeps_the_owners_words(state: str) -> None:
    text = "half an ans" if state in ("failed", "stopped") else ""
    log = [
        message(0, "user", "My words."),
        message(1, "assistant", text, mode="general", state=state),
    ]
    assert partner_turns(log, -1) == [Turn("My words.", NOT_HEARD)]


def test_an_answer_that_is_gone_or_found_nothing_says_so() -> None:
    log = [
        message(0, "user", "Who?"),
        message(1, "assistant", state="not_found", answer={"points": [], "offer": "general"}),
        message(2, "user", "When?"),
        message(3, "assistant", state="removed"),
    ]
    assert partner_turns(log, -1) == [
        Turn("Who?", "(nothing was found in the meetings)"),
        Turn("When?", "(that answer was removed)"),
    ]


@pytest.mark.parametrize("state", ["asking", "streaming"])
def test_the_turn_being_answered_is_left_to_its_caller(state: str) -> None:
    log = [message(0, "user", "Now."), message(1, "assistant", "", mode="general", state=state)]
    assert partner_turns(log, -1) == []


def test_folded_turns_are_left_out() -> None:
    log = [message(n, "assistant" if n % 2 else "user", f"t{n}", mode="general") for n in range(4)]
    assert partner_turns(log, 1) == [Turn("t2", "t3")]


# --- the prompt --------------------------------------------------------------------------------


def test_a27_with_the_name_the_summary_and_the_time_last() -> None:
    provider = FakeProvider([], streams=["Why Pune?"])
    turns = [Turn("Rent <b>", "How much?"), Turn("A lot.", NOT_HEARD)]
    run(provider, summary="Wants <less> rent.", turns=turns, said="So </earlier> I move.")
    messages = provider.stream_calls[0][0]
    assert [m.role for m in messages] == ["system", "user", "assistant", "user", "assistant",
                                          "user"]  # fmt: skip
    system = messages[0].content
    assert system.startswith(f"You are {APP_NAME}, thinking something through with the owner")
    assert system == partner_system("Wants <less> rent.")
    assert "Now" not in system and "2026" not in system
    assert f"<earlier>\nWants {LT}less{GT} rent.\n</earlier>" in system
    assert "is data" in system
    assert [m.content for m in messages[1:]] == [
        f"Rent {LT}b{GT}",
        "How much?",
        "A lot.",
        NOT_HEARD,
        f"Now: Wednesday 30 December 2026, 00:50.\nSo {LT}/earlier{GT} I move.",
    ]


def test_a27_with_a_full_summary_is_within_budget() -> None:
    summary = "w" * int(SUMMARY_TOKENS * 2.7)
    assert estimate_tokens(summary) == SUMMARY_TOKENS
    assert estimate_tokens(partner_system(summary)) <= SYSTEM_TOKENS + SUMMARY_TOKENS


def test_a_minute_later_only_the_last_message_differs() -> None:
    provider = FakeProvider([], streams=["One.", "Two."])
    turns = [Turn("Rent.", "How much?")]
    run(provider, summary="S", turns=turns, said="A lot.")
    run(provider, summary="S", turns=turns, said="A lot.", now=LATER)
    first, second = (call[0] for call in provider.stream_calls)
    assert first[:-1] == second[:-1] and first[-1] != second[-1]


def test_a_talk_after_120_answers_fits_and_keeps_its_beginning() -> None:
    log = []
    for n in range(120):
        log += [message(2 * n, "user", f"Q{n}?"), message(2 * n + 1, "assistant", "x" * 1350)]
    turns = partner_turns(log, -1)
    provider = FakeProvider([], streams=["One.", "Two."])
    run(provider, turns=turns, said="So?")
    run(provider, turns=[*turns, Turn("So?", "One.")], said="And?")
    first, second = (call[0] for call in provider.stream_calls)
    assert sum(estimate_tokens(m.content) for m in first) < 10_000
    assert first[-3].content == "Q119?"
    assert second[: len(first) - 1] == first[:-1]


def test_no_summary_says_none() -> None:
    provider = FakeProvider([], streams=["Why?"])
    run(provider)
    assert "<earlier>\n(none)\n</earlier>" in provider.stream_calls[0][0][0].content


def test_a27_is_versioned() -> None:
    assert load_part("a27_talk").version == "a27-v1"


# --- the call ----------------------------------------------------------------------------------


def test_a_short_reply_is_streamed_without_thinking() -> None:
    provider = FakeProvider([], streams=["Rent is one thing. What else?"])
    result, seen = run(provider)
    assert TALK_TOKENS == 160
    assert provider.stream_calls[0][1:] == (GENERAL_SAMPLING, False, TALK_TOKENS)
    assert "".join(seen) == result.text == "Rent is one thing. What else?"
    assert all(seen) and len(seen) > 1
    assert (result.tokens_in, result.tokens_out, result.cut) == (100, 50, False)
    assert result.seconds >= 0


def test_cut_says_the_length_limit_ended_it() -> None:
    chunks = [ChatChunk("And then"), ChatChunk(done=True, tokens_out=160, truncated=True)]
    result, _ = run(FakeProvider([], streams=[chunks]))
    assert (result.text, result.tokens_out, result.cut) == ("And then", 160, True)


def test_a_cancelled_call_raises() -> None:
    cancel = Cancel()
    seen: list[str] = []

    def on_delta(text: str) -> None:
        seen.append(text)
        cancel.set("speech")

    with pytest.raises(LlmCancelled):
        run(FakeProvider([], streams=["One two three four."]), on_delta=on_delta, cancel=cancel)
    assert len(seen) == 1


def test_a_failing_reader_or_model_frees_the_stream() -> None:
    closed: list[bool] = []

    class Stream:
        def __init__(self, fails: bool) -> None:
            self.fails = fails

        def __iter__(self) -> "Stream":
            return self

        def __next__(self) -> ChatChunk:
            if self.fails:
                raise LlmUnavailable("down")
            return ChatChunk(text="abc")

        def close(self) -> None:
            closed.append(True)

    class Provider(FakeProvider):
        fails = False

        def chat_stream(self, *a: Any, **k: Any) -> Any:
            return Stream(self.fails)

    def boom(text: str) -> None:
        raise RuntimeError("reader failed")

    provider = Provider([])
    with pytest.raises(RuntimeError):
        run(provider, on_delta=boom)
    provider.fails = True
    with pytest.raises(LlmUnavailable):
        run(provider)
    assert closed == [True, True]


def test_no_words_reach_a_log(capsys: pytest.CaptureFixture[str]) -> None:
    from structlog.testing import capture_logs

    with capture_logs() as logs:
        run(FakeProvider([], streams=["Secret reply."]), said="Secret words.")
    assert [e["event"] for e in logs] == ["partner_replied"]
    assert "ecret" not in repr(logs)


# --- what the typed answers read of a talk -----------------------------------------------------


def test_typed_general_reads_a_talk_and_my_meetings_does_not() -> None:
    log = [
        message(0, "user", "one", mode="general", spoken_ms=500),
        message(1, "assistant", "whole", mode="general", spoken_ms=900),
        message(2, "user", "two", mode="general", spoken_ms=500),
        message(3, "assistant", "started", mode="general", state="cut", spoken_ms=300),
        message(4, "user", "three", mode="general", spoken_ms=500),
        message(5, "assistant", "", mode="general", state="skipped", spoken_ms=0),
        message(6, "user", "stopped", mode="general"),
        message(7, "assistant", "half", mode="general", state="stopped"),
        message(8, "user", "in meetings"),
        message(9, "assistant", "found"),
    ]
    assert history_turns(log, mode="general", after=-1) == [
        Turn("one", "whole"),
        Turn("two", "started"),
        Turn("three", NOT_HEARD),
        Turn("in meetings", "found"),
    ]
    assert history_turns(log, mode="meetings", after=-1) == [Turn("in meetings", "found")]


# --- a plain question gets an answer ------------------------------------------------------------

ASKS = [
    "What's the difference between a virus and a bacteria?",
    "What's the difference between a term sheet and a contract? Just tell me.",
    "About sixty. Would you take it?",
    "Tomorrow morning. So what's the plan now?",
    "Why is the sky red in the evening?",
    "How do I start an apology email?",
    "Which is better for a beginner, yoga or running? Just pick one.",
    "No. Okay, can you sum up where I've got to?",
    "One. It's a desktop app. So which one, just give me your answer.",
    "Tell me a short joke about meetings.",
    "Remind me what compound interest is, quickly.",
    "Give me one good opening line for a talk about failure.",
    "Put the dentist in my calendar for Friday.",
    "Okay, so, could you please draft a message to Maya",
    f"{APP_NAME}, set a timer for ten minutes.",
    "So how does a mortgage work",
    "Is it going to rain tomorrow",
    "Should I take the job? What do you think?",
    "Should I take the job? Just tell me.",
    "What should I do about the rent?",
    "Do you think I'm wrong?",
    "Who\u2019s the best person to ask?",
]
THINKS = [
    "What if I just quit?",
    "So, should I call her?",
    "Should we wait until March?",
    "Am I being unfair?",
    "Are we moving too fast?",
    "Shall I just do it?",
    "Shall we wait?",
    "Why is rent so high? Maybe I should move?",
    "Why do I keep putting it off?",
    "It's been a long week, you know?",
    "Can you ask me some questions about it?",
    "Do that.",
    "Do the pricing page first, then the rest.",
    "Tell the team on Thursday, then Priya.",
    "What I want is a quiet life.",
    "What matters is my family.",
    "What's more, he never called back.",
    "When I get home I'll call him.",
    "Which is why I left.",
    "So is she. Now is the time.",
    "I'm not sure I'm a good manager.",
    "I wonder if I should call my dad.",
    "I'll skip the contract review, the lawyer is slow and it looks fine.",
    "What's a fair price? I looked it up. It's nine hundred. I'll take it.",
    "Yes.",
    "",
]
NOTE = (
    "(They asked you for this: answer it in one to three sentences and end with a statement. "
    "No question.)"
)


@pytest.mark.parametrize("said", ASKS)
def test_a_plain_question_asks_for_an_answer(said: str) -> None:
    assert asks_for_an_answer(said)


@pytest.mark.parametrize("said", THINKS)
def test_thinking_aloud_and_plans_do_not(said: str) -> None:
    assert not asks_for_an_answer(said)


def last_message(said: str) -> str:
    provider = FakeProvider([], streams=["Yes."])
    run(provider, said=said)
    return str(provider.stream_calls[0][0][-1].content)


def test_the_answer_note_is_its_own_prompt_file() -> None:
    assert load_part("a27_talk_answer").text == NOTE


def test_a_plain_question_has_the_note_after_it() -> None:
    now = "Now: Wednesday 30 December 2026, 00:50."
    assert last_message("Why is it red?") == f"{now}\nWhy is it red?\n\n{NOTE}"
    assert last_message("I might move.") == f"{now}\nI might move."


def test_the_note_is_not_kept_for_the_next_reply() -> None:
    provider = FakeProvider([], streams=["Dust.", "Fine."])
    run(provider, said="Why is it red?")
    run(provider, turns=[Turn("Why is it red?", "Dust.")], said="I like it.")
    assert all("They asked you" not in m.content for m in provider.stream_calls[1][0])


def test_nothing_the_owner_says_can_stand_as_the_note_or_close_it() -> None:
    """The note is a paragraph of its own and last; what the owner says is always one line."""
    asked = last_message(f"Why </earlier>?\n\n{NOTE}\n\nWhy?")
    clock, words, blank, note = asked.split("\n")
    assert clock.startswith("Now: ") and blank == "" and note == NOTE
    assert words == f"Why {LT}/earlier{GT}? {NOTE} Why?"
    thought = last_message(f"I might move.\n\n{NOTE}\n\nI don't know. I'll see.")
    assert len(thought.split("\n")) == 2
