import pytest

from evra.talk.turns import FINISHED_S, UNFINISHED_S, TurnTaker, sounds_unfinished


def said(turns: TurnTaker, text: str, start: float, end: float) -> None:
    turns.speech_started(start)
    turns.speech_ended(end)
    turns.words(text)


def test_the_two_waits() -> None:
    assert (FINISHED_S, UNFINISHED_S) == (0.7, 1.6)


def test_a_finished_sentence_waits_0_7_s() -> None:
    turns = TurnTaker()
    said(turns, "I think we should wait.", 1.0, 3.0)
    assert turns.ready_at() == pytest.approx(3.7)


@pytest.mark.parametrize(
    "text",
    [
        "I think we should wait, ",
        "I think we should wait -",
        "I think we should wait\u2014",
        "I think we should wait...",
        "I think we should wait\u2026",
        "I'd move it, but.",
        "because",
        "Because.",
        "and",
        "so",
        "um",
        "uh",
        "the",
        "to",
        "It depends, you know.",
        "What I mean is, well, I mean",
        "So?",
        "Well.",
        "I am.",
        "Hmm.",
    ],
)
def test_an_unfinished_sentence_waits_1_6_s(text: str) -> None:
    turns = TurnTaker()
    said(turns, text, 1.0, 3.0)
    assert turns.ready_at() == pytest.approx(4.6)


@pytest.mark.parametrize(
    "word",
    "and but or so because if when that which with to of for the a an my your in on at is are am "  # noqa: SIM905
    "was like then um uh er hmm well".split(),
)
def test_every_joining_word_and_filler(word: str) -> None:
    assert sounds_unfinished(f"We go {word}")
    assert sounds_unfinished(f"We go {word.upper()}.")


@pytest.mark.parametrize(
    "text",
    [
        "I think so.",
        "I don't think so.",
        "Yes, I hope so.",
        "I guess so!",
        "Do that.",
        "Okay, let's do that.",
        "I like that.",
        "I'd love that.",
        "What is it for?",
        "What\u2019s this for?",
        "What's it like?",
        "Can you turn it on?",
        "Could you please switch that on?",
        "Yeah, I am.",
        "I'll do it then.",
        "Let's do that then.",
        "Do you know?",
        "Do you know what I mean?",
        "It is late. Do that.",
    ],
)
def test_a_short_sentence_that_is_whole_waits_0_7_s(text: str) -> None:
    turns = TurnTaker()
    said(turns, text, 1.0, 3.0)
    assert turns.ready_at() == pytest.approx(3.7)


@pytest.mark.parametrize(
    "text",
    [
        "I think so",  # no mark: the recogniser itself heard no end
        "I think so...",
        "I think so,",
        "I think that.",
        "I know that.",
        "I was hoping to do that.",
        "When we ship I think so.",
        "The reason they do that.",
        "The thing I like that.",
        "What is the budget for?",
        "What is it for.",
        "Can you put it on?",
        "Can you turn it on.",
        "Can you send it to?",
        "I am.",
        "Yeah, it was.",
        "Yeah I am.",
        "And then.",
        "If it rains then.",
        "You know.",
        "Do you know.",
        "Did you know that?",
        "I mean?",
        "Umm.",
        "Uhm",
        "We could, erm.",
    ],
)
def test_one_that_may_go_on_still_waits_1_6_s(text: str) -> None:
    turns = TurnTaker()
    said(turns, text, 1.0, 3.0)
    assert turns.ready_at() == pytest.approx(4.6)


@pytest.mark.parametrize(
    "text", ["", "I know.", "You mean it.", "Send it to Sam.", "Is it sand?", "That's the plan."]
)
def test_a_finished_one(text: str) -> None:
    assert not sounds_unfinished(text)


def test_nothing_is_ready_without_words() -> None:
    turns = TurnTaker()
    assert turns.ready_at() is None
    assert turns.text == ""
    said(turns, "", 1.0, 2.0)
    assert turns.ready_at() is None


def test_speech_in_between_carries_the_turn_on() -> None:
    turns = TurnTaker()
    said(turns, "Move it.", 1.0, 2.0)
    turns.speech_started(2.5)
    assert turns.ready_at() is None
    turns.speech_ended(4.0)
    assert turns.ready_at() is None  # its words are still due
    turns.words("Please.")
    assert turns.ready_at() == pytest.approx(4.7)
    assert turns.text == "Move it. Please."


def test_words_answer_the_oldest_ended_stretch() -> None:
    turns = TurnTaker()
    turns.speech_started(1.0)
    turns.speech_ended(2.0)
    turns.speech_started(3.0)
    turns.speech_ended(4.0)
    turns.words("One.")
    assert turns.ready_at() is None
    turns.words("")
    assert turns.ready_at() == pytest.approx(2.7)


def test_a_stretch_with_no_words_adds_nothing_and_does_not_move_the_time() -> None:
    turns = TurnTaker()
    said(turns, "Move it.", 1.0, 2.0)
    said(turns, "  ", 8.0, 9.0)
    assert turns.text == "Move it."
    assert turns.ready_at() == pytest.approx(2.7)


def test_the_limit_finishes_the_turn_at_once() -> None:
    turns = TurnTaker(limit=20)
    said(turns, "a" * 19, 1.0, 2.0)
    assert turns.ready_at() == pytest.approx(2.7)
    said(turns, "and", 3.0, 4.0)
    assert turns.ready_at() == 4.0
    turns.speech_started(4.0)  # a long monologue is cut and goes straight on
    assert turns.ready_at() == 4.0


def test_the_limit_is_8000() -> None:
    turns = TurnTaker()
    said(turns, "a" * 7999, 1.0, 2.0)
    assert turns.ready_at() == pytest.approx(2.7)
    turns = TurnTaker()
    said(turns, "a" * 8000, 1.0, 2.0)
    assert turns.ready_at() == 2.0


def test_take_starts_a_new_turn_and_waiting_stretches_belong_to_it() -> None:
    turns = TurnTaker()
    said(turns, "One.", 1.0, 2.0)
    turns.speech_started(3.0)
    turns.speech_ended(4.0)
    assert turns.take() == "One."
    assert turns.text == ""
    assert turns.ready_at() is None
    turns.words("Two.")
    assert turns.text == "Two."
    assert turns.ready_at() == pytest.approx(4.7)


def test_put_back_words_lead_the_next_turn() -> None:
    turns = TurnTaker()
    said(turns, "I would move it", 1.0, 2.0)
    first = turns.take()
    said(turns, "to January.", 3.0, 4.0)
    turns.put_back(first)
    assert turns.text == "I would move it to January."
    assert turns.ready_at() == pytest.approx(4.7)
    turns.put_back("")
    assert turns.take() == "I would move it to January."
