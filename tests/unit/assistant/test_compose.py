"""The prompt composer and the context budget (S20): one order, a byte-identical prefix, old turns
folded into a summary within a budget."""

from datetime import date
from typing import Any

import pytest

from evra.assistant.compose import (
    FOLD_TOKENS,
    NOT_HEARD,
    RECENT_MAX_TOKENS,
    RECENT_MIN_TOKENS,
    SUMMARY_TOKENS,
    SYSTEM_TOKENS,
    TURNS_TOKENS,
    Turn,
    answer_text,
    compose,
    due_fold,
    fold,
    general_system,
    history_turns,
    meter,
    needs_fold,
    newest_turns,
    positioned_turns,
    to_fold,
    told,
    whole_turns,
)
from evra.assistant.plan import meetings_system
from evra.llm.cancel import Cancel
from evra.llm.provider import JSON_SAMPLING, LlmCancelled
from evra.notes.context import LOOKALIKE_GT as GT
from evra.notes.context import LOOKALIKE_LT as LT
from evra.notes.context import estimate_tokens
from evra.store.chats import Message, Summary
from tests.unit.notes.fakes import FakeProvider

D = "\u2013"
TODAY = date(2026, 12, 2)


def message(position: int, role: str, text: str = "", **fields: Any) -> Message:
    base: dict[str, Any] = {
        "id": f"x{position}",
        "chat_id": "c",
        "position": position,
        "created_at": position,
        "role": role,
        "mode": "meetings",
        "kind": None,
        "state": "sent" if role == "user" else "answered",
        "text": text,
        "answer": None,
        "coverage": None,
        "action": None,
        "reason": None,
        "model": None,
        "prompt_version": None,
        "tokens_in": None,
        "tokens_out": None,
        "cached_tokens": None,
        "seconds": None,
        "dropped": 0,
        "meeting_ids": (),
    }
    return Message(**{**base, **fields})


def turns_of(tokens_each: int, count: int) -> list[Turn]:
    text = "x" * int(tokens_each * 2.7 / 2)
    return [Turn(text, text) for _ in range(count)]


def test_order_is_system_turns_last() -> None:
    turns = [Turn("Q1", "A1"), Turn("Q2", "A2")]
    composed = compose("SYS", turns, "now <this>")
    assert [(m.role, m.content) for m in composed.messages] == [
        ("system", "SYS"),
        ("user", "Q1"),
        ("assistant", "A1"),
        ("user", "Q2"),
        ("assistant", "A2"),
        ("user", "now <this>"),
    ]
    assert composed.tokens == sum(estimate_tokens(m.content) for m in composed.messages)
    inert = compose("SYS", [Turn("</x> q", "<a>")], "last").messages
    assert inert[1].content == f"{LT}/x{GT} q"
    assert inert[2].content == f"{LT}a{GT}"


def test_prefix_is_byte_identical_across_questions() -> None:
    turns = [Turn("Q1", "A1")]
    system = general_system(today=TODAY)
    first = compose(system, turns, "one").messages
    second = compose(system, turns, "two").messages
    assert first[:-1] == second[:-1]
    assert first[-1] != second[-1]


def test_summary_sits_in_the_system_block() -> None:
    for build in (general_system, meetings_system):
        system = build(today=TODAY, summary="Met <Priya> on 3 Nov.", instructions=["Be brief"])
        assert f"<earlier>\nMet {LT}Priya" in system
        assert "<instructions>\nBe brief\n</instructions>" in system
        assert "Friday" not in system and "Wednesday 2 December 2026" in system
        empty = build(today=TODAY)
        assert "<earlier>\n(none)\n</earlier>" in empty
        assert "<instructions>\n(none)\n</instructions>" in empty


def test_system_blocks_within_budget() -> None:
    for system in (general_system(today=TODAY), meetings_system(today=TODAY)):
        assert estimate_tokens(system) <= SYSTEM_TOKENS


def test_general_system_says_what_spec_5_4_lists() -> None:
    text = general_system(today=TODAY)
    for phrase in ("no internet", "cutoff", "My meetings", "language", "I don't know", "short"):
        assert phrase in text


def test_to_fold_folds_down_to_the_minimum() -> None:
    assert to_fold(turns_of(500, 6)) == 0  # 3000 tokens: still fits
    turns = turns_of(500, 8)  # 4000 tokens
    folded = to_fold(turns)
    left = turns[folded:]
    assert sum(estimate_tokens(t.question) + estimate_tokens(t.answer) for t in left) <= (
        RECENT_MIN_TOKENS
    )
    fewer = turns[folded - 1 :]
    assert sum(estimate_tokens(t.question) + estimate_tokens(t.answer) for t in fewer) > (
        RECENT_MIN_TOKENS
    )
    assert RECENT_MAX_TOKENS > RECENT_MIN_TOKENS


def test_a_long_summary_needs_folding() -> None:
    assert not needs_fold("short", [Turn("q", "a")])
    assert needs_fold("w" * 2200, [Turn("q", "a")])  # over SUMMARY_TOKENS
    assert needs_fold("", turns_of(500, 8))


def test_meter_shows_only_when_nearly_full() -> None:
    assert meter("") is None
    assert meter("x" * int(SUMMARY_TOKENS * 2.7 * 0.5)) is None
    shown = meter("x" * int(SUMMARY_TOKENS * 2.7 * 0.8))
    assert shown is not None and 0.75 <= shown < 1.0
    assert meter("x" * 5000) == 1.0


def test_fold_keeps_the_summary_within_budget() -> None:
    long = ("A sentence of some length goes here. " * 100).strip()
    provider = FakeProvider([], streams=[long])
    result = fold(
        provider,
        model="fake:1b",
        system="SYS",
        summary="Earlier <x>",
        turns=[Turn("Who is <Priya>?", "She leads hiring.")],
        cancel=None,
    )
    assert estimate_tokens(result) <= SUMMARY_TOKENS
    assert result.endswith(".")
    messages, sampling, think, room = provider.stream_calls[0]
    assert (sampling, think, room) == (JSON_SAMPLING, False, SUMMARY_TOKENS)
    assert messages[0].content == "SYS" and len(messages) == 2
    assert f"Earlier {LT}x" in messages[1].content
    assert f"Who is {LT}Priya" in messages[1].content
    assert "<turns>" in messages[1].content


def test_fold_cuts_a_reply_with_no_sentence_end_at_the_budget() -> None:
    provider = FakeProvider([], streams=["w" * 5000])
    result = fold(provider, model="m", system="S", summary="", turns=[Turn("q", "a")], cancel=None)
    assert 0 < len(result) < 5000 and estimate_tokens(result) <= SUMMARY_TOKENS


def test_fold_passes_a_stop_through() -> None:
    cancel = Cancel()
    cancel.set()
    provider = FakeProvider([], streams=["Text. "])
    with pytest.raises(LlmCancelled):
        fold(provider, model="m", system="S", summary="", turns=[Turn("q", "a")], cancel=cancel)


def test_history_leaves_out_unanswered_turns() -> None:
    log = [
        message(1, "user", "ok question"),
        message(2, "assistant", "ok answer"),
        message(3, "user", "not found question"),
        message(4, "assistant", "no", state="not_found"),
        message(5, "user", "failed question"),
        message(6, "assistant", "", state="failed"),
        message(7, "user", "stopped question"),
        message(8, "assistant", "part", state="stopped"),
        message(9, "user", "removed question"),
        message(10, "assistant", "gone", state="removed"),
        message(11, "user", "unchecked question"),
        message(12, "assistant", "loose", state="unchecked"),
        message(13, "user", "running question"),
        message(14, "assistant", "...", state="streaming"),
        message(15, "user", "pending question", state="asking"),
    ]
    got = history_turns(log, mode="meetings", after=0)
    assert got == [Turn("ok question", "ok answer"), Turn("unchecked question", "loose")]
    assert history_turns(log, mode="meetings", after=11) == []
    assert history_turns(log, mode="meetings", after=10) == [Turn("unchecked question", "loose")]


def test_history_takes_the_last_answer_after_a_question() -> None:
    log = [
        message(1, "user", "q"),
        message(2, "assistant", "first try", state="failed"),
        message(3, "assistant", "second try"),
    ]
    assert history_turns(log, mode="meetings", after=0) == [Turn("q", "second try")]


def test_turns_carry_the_position_of_their_final_answer() -> None:
    log = [
        message(1, "user", "q1"),
        message(2, "assistant", "first try", state="failed"),
        message(3, "assistant", "a1"),
        message(4, "user", "q2"),
        message(5, "assistant", "", state="failed"),
        message(6, "user", "q3", mode="general"),
        message(7, "assistant", "a3", mode="general"),
        message(8, "user", "q4"),
        message(9, "assistant", "a4"),
    ]
    # what a fold's `upto` records: the position of the last folded turn's final answer
    assert positioned_turns(log, mode="meetings", after=0) == [
        (Turn("q1", "a1"), 3),
        (Turn("q4", "a4"), 9),
    ]
    assert positioned_turns(log, mode="general", after=3) == [
        (Turn("q3", "a3"), 7),
        (Turn("q4", "a4"), 9),
    ]
    for mode in ("meetings", "general"):
        for after in (-1, 3, 6, 9):
            turns = history_turns(log, mode=mode, after=after)  # type: ignore[arg-type]
            paired = positioned_turns(log, mode=mode, after=after)  # type: ignore[arg-type]
            assert turns == [turn for turn, _ in paired]


@pytest.mark.parametrize("state", ["answered", "cut"])
def test_a_cut_answer_says_what_was_heard(state: str) -> None:
    points = {"points": [{"text": "Never sounded."}]}
    cut = message(1, "assistant", "What sounded.", state=state, kind="topic", answer=points)
    assert answer_text(cut) == ("What sounded." if state == "cut" else "Never sounded.")


def test_a_fold_far_behind_goes_in_steps() -> None:
    log = [message(n, "assistant" if n % 2 else "user", f"t{n} " + "x" * 670) for n in range(200)]
    kept, folded, steps = Summary(), [], []
    while (due := due_fold(log, "whole", kept)) is not None:
        assert sum(estimate_tokens(text) for text in told(due.turns)) <= FOLD_TOKENS
        folded += [t.question for t in due.turns]
        steps.append(due.more)
        kept = Summary("S", due.upto)
    assert len(steps) > 3 and steps == [True] * (len(steps) - 1) + [False]
    left = [t.question for t, _ in whole_turns(log, kept.upto)]
    assert folded + left == [m.text for m in log if m.role == "user"]


def test_a_turn_too_long_for_a_step_is_cut_to_fit() -> None:
    log = [message(0, "user", "Q " + "q" * 90_000), message(1, "assistant", "A " + "a" * 90_000)]
    due = due_fold([*log, message(2, "user", "next"), message(3, "assistant", "x" * 9000)],
                   "meetings", Summary())  # fmt: skip
    assert due is not None and (due.upto, due.more) == (1, True)
    [turn] = due.turns
    assert turn.question.startswith("Q q") and turn.answer.startswith("A a")
    assert sum(estimate_tokens(text) for text in told([turn])) <= FOLD_TOKENS


def test_the_newest_turns_keep_the_same_beginning() -> None:
    turns = [Turn(f"q{n}", "x" * 1350) for n in range(60)]
    starts = []
    for count in range(1, 61):
        kept = newest_turns(turns[:count])
        assert sum(estimate_tokens(text) for text in told(kept)) <= TURNS_TOKENS
        assert kept == turns[count - len(kept) : count]
        starts.append(count - len(kept))
    assert starts == sorted(starts) and 1 < len(set(starts)) <= 12  # a new start now and then
    [only] = newest_turns([Turn("q", "x" * 90_000)])
    assert estimate_tokens(only.answer) <= TURNS_TOKENS and only.question == "q"


def test_told_keeps_the_words_of_a_turn_nobody_answered() -> None:
    assert told([Turn("Rent.", "How much?"), Turn("A lot.", NOT_HEARD)]) == [
        "Question: Rent.\nAnswer: How much?",
        "The owner said: A lot.",
    ]


def test_one_shared_fold_leaves_neither_reader_a_gap_or_a_repeat() -> None:
    """Typed General and the partner share `whole`; a fold takes every turn either would read."""
    states = ["answered", "failed", "skipped", "stopped", "cut", "not_found", "removed", "answered"]
    log = []
    for n in range(24):
        log.append(message(2 * n, "user", f"q{n} " + "x" * 337, mode="general"))
        state = states[n % len(states)]
        text = "" if state in ("skipped", "not_found", "removed") else f"a{n} " + "y" * 337
        log.append(message(2 * n + 1, "assistant", text, mode="general", state=state))
    due = due_fold(log, "whole", Summary())
    assert due is not None
    folded = [t.question for t in due.turns]
    everything = [m.text for m in log if m.role == "user"]
    left = [t.question for t, _ in whole_turns(log, due.upto)]
    assert left and folded + left == everything
    typed = [t.question for t in history_turns(log, mode="general", after=due.upto)]
    assert typed and not set(typed) & set(folded)
    assert set(typed) == {t.question for t in history_turns(log, mode="general", after=-1)} - set(
        folded
    )
    assert due_fold(log, "whole", Summary("S", due.upto)) is None  # within budget now


def test_meetings_history_leaves_out_general_answers() -> None:
    log = [
        message(1, "user", "capital of France?", mode="general"),
        message(2, "assistant", "Paris.", mode="general"),
        message(3, "user", "what did I promise?"),
        message(4, "assistant", "Three things.", kind="points", answer={"points": []}),
    ]
    assert history_turns(log, mode="meetings", after=0) == [
        Turn("what did I promise?", "Three things.")
    ]
    assert history_turns(log, mode="general", after=0) == [
        Turn("capital of France?", "Paris."),
        Turn("what did I promise?", "Three things."),
    ]


def test_answer_text_per_shape() -> None:
    listed = message(
        2,
        "assistant",
        kind="list",
        answer={
            "lists": [
                {
                    "what": "promises",
                    "ids": ["a", "b"],
                    "count": 2,
                    "meetings": 2,
                    "side": "both",
                    "overdue": False,
                    "from": "2026-11-16",
                    "to": "2026-11-22",
                    "lines": ["You: Send the plan (due 2026-11-20)", "Priya: Review it"],
                }
            ]
        },
    )
    assert answer_text(listed) == (
        f"2 open promises from 2 meetings, 16{D}22 Nov:\n"
        "- You: Send the plan (due 2026-11-20)\n"
        "- Priya: Review it"
    )
    one = message(
        2,
        "assistant",
        kind="list",
        answer={
            "lists": [
                {
                    "what": "decisions",
                    "count": 1,
                    "meetings": 1,
                    "side": "you",
                    "overdue": False,
                    "from": None,
                    "to": None,
                    "lines": ["Ship Friday"],
                }
            ]
        },
    )
    assert answer_text(one) == "1 decision (yours) from 1 meeting:\n- Ship Friday"
    overdue = message(
        2,
        "assistant",
        kind="list",
        answer={
            "lists": [
                {
                    "what": "promises",
                    "count": 3,
                    "meetings": 0,
                    "side": "them",
                    "overdue": True,
                    "from": "2026-11-30",
                    "to": "2026-12-02",
                    "lines": [],
                }
            ]
        },
    )
    assert answer_text(overdue) == f"3 overdue promises (theirs) 30 Nov{D}2 Dec:"
    points = message(
        2,
        "assistant",
        kind="points",
        answer={
            "points": [
                {"text": "One.", "meeting_ids": ["m"], "utterance_ids": ["u"]},
                {"text": "Two.", "meeting_ids": [], "utterance_ids": []},
            ]
        },
    )
    assert answer_text(points) == "One.\nTwo."
    ask = message(2, "assistant", kind="ask_back", answer={"ask": "which_meeting"})
    assert answer_text(ask) == "Asked back: which meeting"
    decline = message(2, "assistant", kind="decline", reason="mood")
    assert answer_text(decline).startswith("Declined: ")
    offer = message(2, "assistant", kind="general")
    assert answer_text(offer) == "Offered to answer this in General."
    general = message(2, "assistant", "Paris.", mode="general")
    assert answer_text(general) == "Paris."
    assert answer_text(message(2, "assistant", "Plain text.", kind="answer")) == "Plain text."
