"""The rules of a talk, on a pretend clock. Every test ends as every talk must: the microphone
closed, the slot free, no answer still asking, and no word lost."""

import random
from collections.abc import Iterator

import numpy as np
import pytest

from evra.audio.vad import SpeechSegment
from evra.talk import messages as m
from evra.talk.conversation import Conversation
from evra.talk.listen import Level, MicLost, SpeechEnded, SpeechStarted
from evra.talk.speak import PieceStarted, Spoken
from tests.unit.talk.world import RESULT, World

REPLY = "First things first. Then we look again."


@pytest.fixture
def w() -> Iterator[World]:
    world = World()
    yield world
    world.closed()


def speaking(w: World, question: str = "What now?") -> None:
    """Evra says the first piece of REPLY, and the model is done."""
    w.ask(question)
    w.model(REPLY, done=True)
    assert w.sound()
    assert w.talk.state == "speaking"


# --- a turn --------------------------------------------------------------------------------------


def test_a_turn_ends_after_a_pause_and_is_stored_before_the_model_is_asked(w: World) -> None:
    w.speak("What should I do first?")
    w.wait(0.6)
    assert (w.talk.state, w.rows) == ("listening", {})
    w.now += 0.2
    asked = w.send(m.Tick())
    assert [type(a) for a in asked] == [m.Store, m.Tell, m.StopBackground, m.BeginVoice]
    w.settle()
    assert w.all(m.Think) == [m.Think(1, "What should I do first?")]
    assert (w.talk.state, w.rows[1].spoken_ms) == ("thinking", 1000)


def test_words_that_trail_off_wait_longer(w: World) -> None:
    w.speak("I was thinking about the")
    w.wait(1.5)
    assert w.talk.state == "listening"
    w.wait(0.2)
    assert w.talk.state == "thinking"


def test_a_reply_is_heard_and_the_microphone_comes_back(w: World) -> None:
    w.ask("What now?")
    assert w.muted is False
    w.model(REPLY, done=True)
    w.sound()
    assert (w.talk.state, w.muted) == ("speaking", True)
    while w.sound():
        pass
    assert (w.talk.state, w.muted) == ("listening", True)
    w.wait(0.29)
    assert w.muted is True
    w.wait(0.02)
    assert w.muted is False
    assert w.table() == [("What now?", "answered", REPLY)]


def test_what_was_said_so_far_is_shown_with_the_answer(w: World) -> None:
    w.ask("What now?")
    w.model(REPLY)
    w.sound()
    assert w.all(m.Show)[-1] == m.Show(1, REPLY, len("First things first."))


def test_text_is_shown_at_most_ten_times_a_second(w: World) -> None:
    w.ask("What now?")
    w.wait(1.0)
    before = len(w.all(m.Show))
    for _ in range(20):
        w.model("word ")
        w.wait(0.01)
    assert 1 <= len(w.all(m.Show)) - before <= 4


# --- the owner goes on speaking ------------------------------------------------------------------


def test_going_on_before_the_first_sound_makes_one_longer_turn(w: World) -> None:
    w.ask("What should I do first?")
    w.model("You could")
    w.start_speaking()
    assert w.voice is not None and w.voice.held
    w.wait(1.0)
    w.stop_speaking("I mean today.")
    assert w.thinking is None and w.voice is None
    w.wait(2.0)
    assert w.all(m.Think)[-1] == m.Think(2, "What should I do first? I mean today.")
    w.answer()
    assert w.table() == [
        ("What should I do first? I mean today.", "answered", "Yes, that is fine. Go on then.")
    ]
    assert (len(w.all(m.Store)), w.rows[1].spoken_ms) == (1, 2000)


def test_a_cough_while_evra_thinks_only_holds_the_reply(w: World) -> None:
    w.ask("What now?")
    w.start_speaking()
    w.model(REPLY, done=True)
    assert w.sound() is False
    w.stop_speaking("")
    assert w.sound() is True
    assert (len(w.all(m.Think)), len(w.all(m.Cut))) == (1, 0)


def test_a_noise_without_words_does_not_hold_the_reply_for_good(w: World) -> None:
    w.ask("What now?")
    w.start_speaking()
    w.model(REPLY, done=True)
    w.wait(20.0)
    w.stop_speaking("", settle=False, seconds=20.0)  # the listener cuts it, and it goes on
    w.send(SpeechStarted(w.now + 0.04))
    w.settle()
    assert w.sound() is True


def noise(w: World, bursts: int) -> None:
    """Bursts of a second, each told to be empty once the next one has begun."""
    for _ in range(bursts):
        w.wait(1.0)
        w.stop_speaking("", settle=False)
        w.now += 0.7
        w.send(SpeechStarted(w.now))
        w.settle()


def test_a_noise_in_bursts_holds_the_reply_for_about_20_s_of_it(w: World) -> None:
    w.ask("What now?")
    w.start_speaking()
    w.model(REPLY, done=True)
    noise(w, 19)
    assert w.sound() is False
    noise(w, 1)
    assert w.sound() is True


def test_a_noise_in_bursts_no_longer_holds_a_reply_that_comes_late(w: World) -> None:
    w.ask("What now?")
    w.start_speaking()
    noise(w, 25)
    w.model(REPLY)
    assert w.sound() is True


def test_a_quiet_moment_starts_the_count_of_the_noise_again(w: World) -> None:
    w.ask("What now?")
    w.start_speaking()
    noise(w, 15)
    w.stop_speaking("")
    w.wait(1.0)
    w.start_speaking()
    noise(w, 15)
    w.model(REPLY, done=True)
    assert w.sound() is False


def test_words_after_a_long_noise_still_join_the_turn(w: World) -> None:
    w.ask("What now?")
    w.start_speaking()
    noise(w, 21)
    w.stop_speaking("I mean today.")
    w.wait(2.0)
    assert [r.question for r in w.rows.values()] == ["What now? I mean today."]


@pytest.mark.parametrize("noise_s, gap_s", [(1.0, 0.1), (1.0, 0.7), (20.0, 0.7)])
def test_evra_does_not_speak_over_the_owner_after_a_noise(
    w: World, noise_s: float, gap_s: float
) -> None:
    """The cough's empty transcript comes when the owner already speaks."""
    w.ask("What now?")
    w.model(REPLY, done=True)
    assert w.voice is not None
    w.start_speaking()
    w.stop_speaking("", settle=False, seconds=noise_s)
    w.now += gap_s
    w.send(SpeechStarted(w.now))
    w.settle()
    assert w.sound() is False
    w.stop_speaking("I mean today.")
    w.wait(2.0)
    assert [r.question for r in w.rows.values()] == ["What now? I mean today."]


def test_speech_just_before_the_turn_ends_holds_the_reply_from_the_start(w: World) -> None:
    w.speak("What now?")
    w.stop_speaking("And then?", settle=False)
    w.wait(1.0)
    assert w.table() == [] or w.rows[1].question == "What now? And then?"


def test_words_told_as_the_first_piece_starts_are_the_next_turn(w: World) -> None:
    """The cut comes too late: a piece sounded, so that answer stays, and nothing is lost."""
    w.ask("What now?")
    w.model(REPLY)
    assert w.voice is not None
    piece = w.voice.pieces[0]
    w.start_speaking()
    w.stop_speaking("Wait, one more thing.", settle=False)
    heard = w.back.popleft()
    w.send(heard)  # dropped, but not quiet yet
    w.send(PieceStarted(1, piece))
    w.settle()
    w.wait(2.0)
    assert w.table()[0] == ("What now?", "cut", "First things first.")
    assert w.rows[2].question == "Wait, one more thing."


def test_evra_never_answers_itself(w: World) -> None:
    speaking(w)
    w.send(SpeechStarted(w.now))  # told just as it was muted
    while w.sound():
        pass
    w.wait(100.0)
    assert len(w.rows) == 1
    typed_is_heard(w)


def typed_is_heard(w: World) -> None:
    """Nothing thinks that the owner still speaks, which would hold this reply back."""
    w.send(m.Say("Typed."))
    w.settle()
    w.model(REPLY, done=True)
    assert w.sound() is True


def test_speech_cut_off_by_the_first_sound_does_not_hold_the_talk_up(w: World) -> None:
    w.ask("What now?")
    w.model(REPLY, done=True)
    assert w.voice is not None
    piece = w.voice.pieces.popleft()
    w.start_speaking()
    w.send(PieceStarted(1, piece))  # hold came too late
    w.settle()
    assert w.voice is not None
    w.voice.held = False
    while w.sound():
        pass
    assert w.talk.state == "listening"
    w.wait(1.0)
    typed_is_heard(w)


def test_words_from_before_the_mute_are_answered_next(w: World) -> None:
    w.ask("What now?")
    w.model(REPLY, done=True)
    w.start_speaking()
    w.texts.append("One more.")
    assert w.voice is not None
    piece = w.voice.pieces.popleft()
    segment = SpeechEnded(w.now, _segment(len(w.texts) - 1))
    w.send(PieceStarted(1, piece))
    w.send(segment)
    w.settle()
    assert w.voice is not None
    w.voice.held = False
    while w.sound():
        pass
    w.wait(2.0)
    assert [row.question for row in w.rows.values()] == ["What now?", "One more."]


def _segment(index: int) -> SpeechSegment:
    return SpeechSegment(0, index, np.zeros(16_000, dtype=np.int16))


def test_a_full_turn_is_answered_once_while_the_owner_talks_on() -> None:
    w = World(limit=30)
    w.start_speaking()
    w.stop_speaking("A very long story about the house", settle=False)
    w.send(SpeechStarted(w.now))
    w.settle()
    assert w.talk.state == "thinking"
    w.stop_speaking("and the garden too")
    assert (len(w.all(m.Think)), len(w.all(m.Cut))) == (1, 0)
    w.answer()
    w.wait(2.0)
    assert [r.question for r in w.rows.values()] == [
        "A very long story about the house",
        "and the garden too",
    ]
    w.closed()


# --- skip and typing -----------------------------------------------------------------------------


def test_skip_while_thinking_leaves_the_question_unanswered(w: World) -> None:
    w.ask("What now?")
    w.send(m.Skip())
    w.settle()
    assert w.thinking is None and w.talk.state == "listening"
    assert w.table() == [("What now?", "skipped", "")]


def test_skip_while_speaking_keeps_what_was_heard(w: World) -> None:
    speaking(w)
    w.send(m.Skip())
    w.settle()
    assert (w.talk.state, w.muted) == ("listening", True)
    assert w.table() == [("What now?", "cut", "First things first.")]
    w.wait(0.31)
    assert w.muted is False


def test_skip_while_listening_does_nothing(w: World) -> None:
    w.speak("What now?")
    assert w.send(m.Skip()) == []
    w.wait(2.0)
    assert w.talk.state == "thinking"


def test_typing_is_a_turn_of_its_own_at_once(w: World) -> None:
    w.send(m.Say("Typed this."))
    w.settle()
    assert w.all(m.Think) == [m.Think(1, "Typed this.")]
    assert w.rows[1].spoken_ms is None


@pytest.mark.parametrize("speaks", [False, True])
def test_typing_cuts_evra_first(w: World, speaks: bool) -> None:
    w.ask("What now?")
    w.model(REPLY)
    if speaks:
        w.sound()
    w.send(m.Say("Never mind."))
    w.settle()
    first = ("What now?", "cut", "First things first.") if speaks else ("What now?", "skipped", "")
    assert w.table() == [first, ("Never mind.", "asking", "")]


def test_words_heard_go_before_what_is_typed(w: World) -> None:
    w.speak("I said this")
    w.start_speaking()
    w.stop_speaking("and this", settle=False)
    w.send(m.Say("Typed."))
    w.settle()
    assert w.table() == [("I said this and this", "skipped", ""), ("Typed.", "asking", "")]


def test_words_said_before_typing_go_first_however_late_they_come(w: World) -> None:
    w.start_speaking()
    w.stop_speaking("late", settle=False)
    late = w.back.popleft()
    w.send(m.Say("Typed."))
    w.wait(9.0)
    assert w.rows == {}
    w.send(late)
    w.settle()
    assert w.table() == [("late", "skipped", ""), ("Typed.", "asking", "")]


def test_typing_does_not_wait_for_words_said_after_it(w: World) -> None:
    w.start_speaking()
    w.stop_speaking("before", settle=False)
    before = w.back.popleft()
    w.send(m.Say("Typed."))
    w.wait(1.0)
    w.start_speaking()
    w.stop_speaking("after", settle=False)
    after = w.back.popleft()
    w.send(before)
    w.settle()
    assert w.table() == [("before", "skipped", ""), ("Typed.", "asking", "")]
    w.send(after)
    w.settle()


def test_of_two_typed_at_once_the_last_is_answered(w: World) -> None:
    w.ask("What now?")
    w.send(m.Say("One."))
    w.send(m.Say("Two."))
    w.settle()
    w.wait(5.0)
    assert w.table() == [
        ("What now?", "skipped", ""),
        ("One.", "skipped", ""),
        ("Two.", "asking", ""),
    ]


# --- what fails ----------------------------------------------------------------------------------


@pytest.mark.parametrize("why, problem", [("no_speaker", "no_speaker"), ("error", "voice")])
def test_a_voice_that_fails_leaves_the_whole_reply_to_read(
    w: World, why: str, problem: str
) -> None:
    w.ask("What now?")
    w.model("First things first. Then")
    w.sound()
    w.voice_fails(why)
    assert w.talk.problem == problem
    assert w.all(m.Show)[-1] == m.Show(1, "First things first. Then", None)
    assert len(w.all(m.WarmVoice)) == (why == "error")
    w.model(" we look again.", done=True)
    assert w.table() == [("What now?", "answered", REPLY)]
    w.wait(0.4)
    assert (w.muted, w.talk.state) == (False, "listening")
    w.ask("And now?")
    assert w.talk.problem == ""


def test_what_was_shown_instead_of_said_stays_when_it_is_skipped(w: World) -> None:
    w.ask("What now?")
    w.model("First things first. Then")
    w.voice_fails()
    w.send(m.Skip())
    w.settle()
    assert w.table() == [("What now?", "cut", "First things first. Then")]


def test_two_replies_in_a_row_that_fail_end_the_talk() -> None:
    w = World()
    w.ask("What now?")
    w.model(fails="llm_down")
    assert (w.talk.state, w.rows[1].reason) == ("listening", "llm_down")
    w.ask("Hello?")
    w.model(done=True)  # a reply without a word is a failure too
    assert (w.talk.ended, w.over) == ("model", True)
    assert [r.state for r in w.rows.values()] == ["failed", "failed"]
    w.closed()


def test_a_good_reply_between_two_failures_keeps_the_talk_on(w: World) -> None:
    for fails in (True, False, True):
        w.ask("What now?")
        if fails:
            w.model("Well", fails="llm_error")
        else:
            w.answer()
        w.wait(1.0)
    assert w.talk.state == "listening"


def test_a_stretch_the_recogniser_fails_on_is_said_and_the_talk_goes_on(w: World) -> None:
    w.speak(None)
    assert (w.talk.problem, w.talk.state) == ("not_caught", "listening")
    w.ask("I said: what now?")
    assert w.talk.problem == ""


def test_words_come_in_the_order_they_were_said(w: World) -> None:
    w.start_speaking()
    w.stop_speaking("one", settle=False)
    first = w.back.popleft()
    w.send(SpeechStarted(w.now))
    w.stop_speaking("two", settle=False)
    w.send(w.back.popleft())
    w.send(first)
    w.wait(2.0)
    assert w.rows[1].question == "one two"


def test_a_question_that_cannot_be_stored_is_stored_with_the_next(w: World) -> None:
    w.store_result = "failed"
    w.speak("What now?")
    w.now += 2.0
    w.send(m.Tick())
    w.store_result = "ok"
    w.settle()
    w.wait(3.0)
    assert [r.question for r in w.rows.values()] == ["What now?"]
    assert w.thinking is not None


def test_a_question_found_not_stored_after_it_has_grown_is_stored_anew(w: World) -> None:
    w.store_result = "failed"
    w.speak("What now?")
    w.now += 2.0
    w.send(m.Tick())
    late = w.back.popleft()
    assert isinstance(late, m.Stored)
    w.settle()
    w.speak("I mean today.")
    w.store_result = "ok"
    w.send(late)
    w.wait(2.0)
    assert [r.question for r in w.rows.values()] == ["What now? I mean today."]
    assert w.thinking is not None


@pytest.mark.parametrize("typed", [False, True])
def test_a_question_found_not_stored_after_it_was_skipped_stays_skipped(
    w: World, typed: bool
) -> None:
    w.store_result = "failed"
    w.speak("What now?")
    w.now += 2.0
    w.send(m.Tick())
    late = w.back.popleft()
    w.send(m.Say("Typed.") if typed else m.Skip())
    w.store_result = "ok"
    w.send(late)
    w.settle()
    w.wait(3.0)
    typed_row = [("Typed.", "asking", "")] if typed else []
    assert w.table() == [("What now?", "skipped", ""), *typed_row]


def test_a_chat_that_was_deleted_ends_the_talk() -> None:
    w = World()
    w.store_result = "gone"
    w.speak("What now?")
    w.wait(2.0)
    assert (w.talk.ended, w.over, w.mic_open) == ("owner", True, False)


def test_a_microphone_that_goes_away_ends_the_talk() -> None:
    w = World()
    w.speak("What now?")
    w.send(MicLost())
    w.settle()
    assert (w.talk.ended, w.table()) == ("mic", [("What now?", "skipped", "")])
    w.closed()


def test_a_reply_that_fails_part_way_keeps_what_was_heard(w: World) -> None:
    w.ask("What now?")
    w.model(REPLY[:25])
    w.sound()
    w.model(fails="llm_error")
    assert w.table() == [("What now?", "cut", "First things first.")]
    assert w.rows[1].reason == "llm_error"


def test_a_reply_that_ran_out_of_room_says_so(w: World) -> None:
    w.ask("What now?")
    w.model(REPLY, done=True, full=True)
    while w.sound():
        pass
    assert (w.rows[1].state, w.rows[1].reason) == ("answered", "cut_off")
    w.wait(1.0)
    w.ask("And now?")
    w.answer()
    assert w.rows[2].reason is None


# --- the recogniser still loads ------------------------------------------------------------------


def test_the_silence_is_counted_from_when_words_can_be_heard() -> None:
    w = World(loaded=False)
    w.wait(300.0)
    assert w.talk.state == "listening"
    w.send(m.EarsReady(True))
    w.wait(119.0)
    assert w.talk.state == "listening"
    w.wait(1.1)
    assert w.talk.ended == "silence"
    w.closed()


@pytest.mark.parametrize("opened", [True, False])
def test_a_recogniser_that_does_not_load_ends_the_talk(opened: bool) -> None:
    w = World(loaded=False) if opened else None
    talk = Conversation() if w is None else w.talk
    if w is None:
        talk.handle(m.EarsReady(False), 1.0)
    else:
        w.send(m.EarsReady(False))
        w.closed()
    assert talk.ended == "recogniser"


# --- silence -------------------------------------------------------------------------------------


def test_two_minutes_of_silence_end_the_talk() -> None:
    w = World()
    w.wait(119.0)
    assert w.talk.state == "listening"
    w.wait(1.1)
    assert (w.talk.ended, w.over) == ("silence", True)
    w.closed()


def test_a_cough_does_not_put_the_silence_off() -> None:
    w = World()
    w.wait(60.0)
    w.speak("")
    w.wait(60.0)
    assert w.talk.ended == "silence" and w.rows == {}
    w.closed()


@pytest.mark.parametrize("words", ["", "What was it"])
def test_a_noise_that_goes_on_ends_it_too(words: str) -> None:
    w = World()
    if words:
        w.speak(words)
    for _ in range(9):
        w.start_speaking()
        w.wait(20.0)
        w.stop_speaking("", settle=False)
        w.send(SpeechStarted(w.now))
        w.settle()
    assert w.talk.ended == "silence"
    w.closed()


def test_the_silence_is_counted_from_evras_last_word(w: World) -> None:
    w.wait(100.0)
    w.ask("What now?")
    w.answer()
    w.wait(100.0)
    assert w.talk.state == "listening"


def test_levels_are_told_only_while_it_listens(w: World) -> None:
    assert w.send(Level(0.5)) == [m.TellLevel(0.5)]
    w.ask("What now?")
    assert w.send(Level(0.5)) == []


# --- in the background ---------------------------------------------------------------------------


def test_the_chat_is_read_ahead_only_once_the_model_is_loaded() -> None:
    w = World(loaded=False)
    assert w.helping is None
    w.send(m.ModelLoaded())
    assert w.helping == m.Background(1)
    w.closed()
    w = World(loaded=False)
    w.send(m.EarsReady(True))
    w.ask("What now?")
    w.send(m.ModelLoaded())
    assert w.helping is None  # the first reply reads it itself
    w.closed()
    talk = Conversation()  # loaded before the microphone opened
    assert talk.handle(m.ModelLoaded(), 0.0) == []
    assert m.Background(1) in talk.handle(m.Opened(False), 1.0)


def test_the_chat_is_read_ahead_as_the_talk_opens_and_gives_way(w: World) -> None:
    assert w.helping == m.Background(1)
    w.ask("What now?")
    assert w.helping is None


def test_one_background_call_while_evra_speaks() -> None:
    w = World(unnamed=True)
    w.ask("What now?")
    w.model(REPLY)
    w.sound()
    assert w.helping is None  # the model still writes
    w.model(done=True)
    assert w.helping == m.Background(2, True, "What now?", REPLY)
    w.sound()
    assert len(w.all(m.Background)) == 2
    while w.sound():
        pass
    assert w.helping is not None  # it goes on until the next turn ends
    w.wait(1.0)
    w.ask("And now?")
    assert w.helping is None
    w.model(REPLY, done=True)
    w.sound()
    assert w.helping == m.Background(3, True, "And now?", REPLY)  # tried again
    w.send(m.BackgroundDone(3, named=True))
    w.helping = None
    while w.sound():
        pass
    w.wait(1.0)
    w.ask("Then?")
    w.model(REPLY, done=True)
    w.sound()
    assert w.helping == m.Background(4, False, "Then?", REPLY)
    w.closed()


# --- the end -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "state", ["listening", "hearing", "due", "thinking", "speaking", "opening"]
)
@pytest.mark.parametrize("why", ["owner", "recording", "closing"])
def test_it_ends_from_any_state_at_once(state: str, why: m.EndReason) -> None:
    w = World()
    if state == "opening":
        w.talk, w.helping = type(w.talk)(), None
    if state in ("thinking", "speaking"):
        w.ask("What now?")
        w.model(REPLY)
        if state == "speaking":
            w.sound()
    if state in ("hearing", "due"):
        w.speak("This was said")
        w.start_speaking()
    if state == "due":
        w.stop_speaking("and this", settle=False)
    did = w.send(m.End(why))
    assert m.CloseMic() in did
    assert (m.Cut(1) in did) == (state in ("thinking", "speaking"))
    w.settle()
    assert (w.talk.ended, w.over, w.done) == (why, True, True)
    expected = {
        "hearing": [("This was said", "skipped", "")],
        "due": [("This was said and this", "skipped", "")],
        "thinking": [("What now?", "skipped", "")],
        "speaking": [("What now?", "cut", "First things first.")],
    }
    assert w.table() == expected.get(state, [])
    w.closed()


def test_a_slow_recogniser_does_not_hold_the_end_up_and_loses_nothing() -> None:
    w = World()
    w.start_speaking()
    w.stop_speaking("Slow words.", settle=False)
    heard = w.back.popleft()
    w.send(m.End("owner"))
    w.settle()
    assert w.over is False
    w.wait(1.6)
    assert (w.over, w.done, w.rows) == (True, False, {})
    w.send(heard)
    w.settle()
    assert (w.done, w.table()) == (True, [("Slow words.", "skipped", "")])


def test_typed_words_are_stored_at_the_end_too() -> None:
    w = World()
    w.ask("What now?")
    w.send(m.Say("Typed."))
    w.send(m.End("recording"))
    w.settle()
    assert w.table() == [("What now?", "skipped", ""), ("Typed.", "skipped", "")]


def test_events_of_a_dropped_reply_are_ignored(w: World) -> None:
    w.ask("What now?")
    w.model(REPLY)
    w.send(m.Skip())
    w.settle()
    before = len(w.actions)
    assert w.voice is None
    for event in (
        m.ReplyText(1, "more"),
        m.ReplyDone(1, RESULT),
        m.ReplyFailed(1, "llm_error"),
        m.Began(1),
        m.Quiet(1),
        Spoken(1),
        m.Stored(1, "ok"),
        m.BackgroundDone(1, False),
    ):
        w.send(event)
    assert w.actions[before:] == []


# --- any order at all ----------------------------------------------------------------------------


def test_no_order_of_events_breaks_the_rules() -> None:
    """The world checks as it goes: one voice, one call, one answer under way at a time."""
    for seed in range(300):
        order = random.Random(seed)
        w = World(
            limit=order.choice([60, 8000]),
            unnamed=order.random() < 0.5,
            loaded=order.random() < 0.6,
        )
        deaf = w.helping is None
        hearing = False
        for n in range(order.randint(5, 60)):
            if w.talk.state == "ended":
                break
            does = order.choice(
                "speech speech speech back back back model model sound sound wait wait "  # noqa: SIM905
                "skip say voice help store end load".split()
            )
            if does == "speech" and not w.muted:
                if hearing:
                    said = order.choice([f"word{n}.", f"word{n}.", "", "", None])
                    long = order.random() < 0.2
                    w.stop_speaking(said, settle=False, seconds=20.0 if long else 1.0)
                    if long:  # cut there, and it goes on
                        w.now += 0.04
                        w.send(SpeechStarted(w.now))
                        continue
                else:
                    w.now += 0.7  # a pause is never shorter
                    w.send(SpeechStarted(w.now))
                hearing = not hearing
            elif does == "back" and w.back:
                w.send(w.back.popleft())
            elif does == "model" and w.thinking is not None:
                ends = order.random() < 0.4
                if ends and order.random() < 0.2:
                    w.model(fails="llm_error")
                else:
                    w.model(order.choice(["", "Some words. ", "And more, "]), done=ends)
            elif does == "sound":
                w.sound()
            elif does == "wait":
                w.wait(order.choice([0.1, 0.8, 2.0, 30.0]))
            elif does == "skip":
                w.send(m.Skip())
            elif does == "say":
                w.texts.append(f"typed{n}.")
                w.send(m.Say(f"typed{n}."))
            elif does == "voice" and w.voice is not None and order.random() < 0.3:
                w.voice_fails(order.choice(["error", "no_speaker"]))
            elif does == "help" and w.helping is not None:
                number, w.helping = w.helping.number, None
                w.send(m.BackgroundDone(number, order.random() < 0.5))
            elif does == "load" and deaf:
                deaf = False
                w.send(m.ModelLoaded())
                w.send(m.EarsReady(order.random() < 0.8))
            elif does == "store":
                w.store_result = "ok" if order.random() < 0.8 else "failed"
            elif does == "end" and order.random() < 0.2:
                w.send(m.End(order.choice(["owner", "recording", "closing"])))
            if w.muted:
                hearing = False
        w.store_result = "ok"
        w.closed()


def test_searching_is_told_until_the_answer_goes_on() -> None:
    world = World()
    world.ask("What is an okapi?")
    world.model("Let me look that up. ")
    assert world.thinking is not None
    world.send(m.Searching(world.thinking))
    assert world.all(m.Tell)[-1] == m.Tell("thinking", "", True)
    world.sound()
    assert world.all(m.Tell)[-1] == m.Tell("speaking", "", True)
    world.model("A forest giraffe. Yes.", done=True)
    assert world.all(m.Tell)[-1] == m.Tell("speaking", "")
    while world.sound():
        pass
    assert world.table()[-1][-1] == "Let me look that up. A forest giraffe. Yes."


def test_esc_while_it_searches_listens_again() -> None:
    world = World()
    world.ask("What is an okapi?")
    world.model("Let me look that up. ")
    assert world.thinking is not None
    number = world.thinking
    world.send(m.Searching(number))
    world.sound()
    world.send(m.Skip())
    world.wait(1.0)
    assert world.all(m.Tell)[-1] == m.Tell("listening", "")
    world.send(m.Searching(number))  # late
    assert world.all(m.Tell)[-1] == m.Tell("listening", "")
