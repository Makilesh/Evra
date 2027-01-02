"""A talk as it runs, on threads: the rules themselves are in test_conversation.py."""

import contextlib
import random
import threading
import time
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

import pytest
import structlog

from evra.capture.sources import CaptureError
from evra.store.chats import ChatStore
from evra.talk import messages as m
from evra.talk.listen import MicLost, SpeechStarted
from evra.workers.protocol import WorkerCrashed
from tests.unit.talk.rig import WAIT_S, Rig

FIRST = "First things first."


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    made = Rig(tmp_path)
    yield made
    made.close()


def speaking(rig: Rig) -> None:
    rig.open().ask("What now?")
    rig.player.wait_playing(FIRST)
    rig.wait_state("speaking")


def test_a_turn_from_the_microphone_to_the_speaker(rig: Rig) -> None:
    speaking(rig)
    assert rig.mic.muted is True
    rig.player.end(FIRST)
    rig.player.end(" Then we look again.")
    rig.wait_state("listening")
    assert rig.table() == [("What now?", "answered", rig.mind.say)]
    rig.pass_time(0.4)
    rig.until(lambda: rig.mic.muted is False)
    question, answer = rig.rows()
    assert (question.spoken_ms, answer.model, answer.tokens_out) == (1000, "fake:1b", 20)
    assert answer.prompt_version
    assert (len(rig.ears.load_limits), rig.warmed) == (1, 1)
    assert [call.name for call in rig.mind.helped] == [False, True]


def test_the_window_hears_a_turn_in_order(rig: Rig) -> None:
    speaking(rig)
    rig.session.skip()
    rig.wait_state("listening")
    rig.until(lambda: rig.told("assistant.updated")[-1]["message"]["state"] == "cut")
    turn = rig.told("talk.turn")[0]
    assert turn["chat_id"] == rig.chat.id
    assert (turn["question"]["text"], turn["answer"]["state"]) == ("What now?", "asking")
    views = [p["message"] for p in rig.told("assistant.updated")]
    live = [view["seq"] for view in (turn["answer"], *views[:-1])]
    assert live == sorted(live) and len(set(live)) == len(live)
    assert (views[-1]["text"], views[-1]["id"]) == (FIRST, turn["answer"]["id"])
    states = [p["state"] for p in rig.told("talk.state")]
    assert states == ["opening", "listening", "thinking", "speaking", "listening"]
    assert set(rig.told("talk.state")[-1]) == {
        "state", "chat_id", "mic", "ended", "problem", "searching", "mode", "seconds",
    }  # fmt: skip


def test_the_first_words_title_the_chat(rig: Rig) -> None:
    speaking(rig)
    with closing(rig.connect()) as conn:
        assert ChatStore(conn).get(rig.chat.id).title == "What now?"


def test_going_on_speaking_cancels_the_call_and_keeps_one_question(rig: Rig) -> None:
    rig.mind.replies = [None]
    rig.open().ask("What should I do?")
    rig.until(lambda: rig.mind.asked)
    rig.ask("Today, I mean.")
    rig.player.wait_playing(FIRST)
    assert rig.mind.cancelled == 1
    assert rig.mind.asked == ["What should I do?", "What should I do? Today, I mean."]
    assert rig.count("talk.turn") == 2  # stored, then grown
    assert len(rig.rows()) == 2


def test_typing_is_answered_aloud(rig: Rig) -> None:
    rig.open()
    assert rig.session.say("Typed.") is True
    rig.player.wait_playing(FIRST)
    assert rig.rows()[0].spoken_ms is None


def test_a_live_answer_can_be_asked_for(rig: Rig) -> None:
    speaking(rig)
    answer = rig.rows()[1].id
    rig.until(lambda: (rig.session.live(answer) or {}).get("text") == rig.mind.say)
    assert rig.session.live("other") is None
    rig.close()
    assert rig.session.live(answer) is None


# --- the end -------------------------------------------------------------------------------------


@pytest.mark.parametrize("state", ["listening", "thinking", "speaking"])
def test_the_end_is_quiet_within_half_a_second(rig: Rig, state: str) -> None:
    if state == "speaking":
        speaking(rig)
    else:
        rig.mind.replies = [None]
        rig.open()
        if state == "thinking":
            rig.ask("What now?")
    started = time.monotonic()
    rig.session.end("recording")
    assert rig.session.quiet(2.0) is True
    assert time.monotonic() - started < 0.5
    assert rig.mic.open is False and rig.player.now is None
    assert rig.session.done.wait(WAIT_S)
    last = rig.told("talk.state")[-1]
    assert (last["state"], last["ended"]) == ("ended", "recording")
    assert rig.session.say("Too late.") is False


def test_a_slow_speaker_does_not_keep_the_microphone_open(rig: Rig) -> None:
    speaking(rig)
    stop = rig.player.stop
    rig.player.stop = lambda: None  # type: ignore[method-assign]
    started = time.monotonic()
    rig.session.end("owner")
    rig.until(lambda: not rig.mic.open)
    assert time.monotonic() - started < 0.5
    assert rig.session.quiet(1.5) is False
    rig.player.stop = stop  # type: ignore[method-assign]
    rig.until(lambda: rig.session.quiet(1.0))


def test_a_microphone_that_stays_open_is_told_and_asked_again(rig: Rig) -> None:
    rig.open()
    rig.mic.stuck = True
    rig.session.end("owner")
    assert rig.session.done.wait(WAIT_S)
    assert rig.session.quiet(0.5) is False
    rig.mic.stuck = False
    assert rig.session.quiet(0.5) is True


def test_an_end_while_the_microphone_opens_closes_it(rig: Rig) -> None:
    rig.mic.go_on.clear()
    rig.session.start()
    opening = threading.Thread(target=lambda: _opens(rig), daemon=True)
    opening.start()
    assert rig.mic.opening.wait(WAIT_S)
    rig.session.end("recording")
    rig.until(lambda: rig.mic.stops > 0)
    rig.mic.go_on.set()
    opening.join(WAIT_S)
    assert rig.session.quiet(2.0) is True
    assert (rig.mic.was_open, rig.mic.open) == (True, False)


def _opens(rig: Rig) -> None:
    with contextlib.suppress(CaptureError):
        rig.session.open_mic("")


def test_a_microphone_that_opens_long_after_the_end_is_closed_at_once(rig: Rig) -> None:
    """Whoever closes it gave up waiting for it to open."""
    rig.mic.go_on.clear()
    rig.session.start()
    refused: list[Exception] = []

    def opens() -> None:
        try:
            rig.session.open_mic("")
        except CaptureError as exc:
            refused.append(exc)

    opening = threading.Thread(target=opens, daemon=True)
    opening.start()
    assert rig.mic.opening.wait(WAIT_S)
    rig.session.end("owner")
    assert rig.session.done.wait(WAIT_S)
    rig.mic.go_on.set()
    opening.join(WAIT_S)
    assert (rig.mic.was_open, rig.mic.open, len(refused)) == (True, False, 1)


def test_no_microphone_opens_once_the_talk_ended(rig: Rig) -> None:
    rig.session.start()
    rig.session.end("recording")
    assert rig.session.done.wait(WAIT_S)
    with pytest.raises(CaptureError):
        rig.session.open_mic("")
    assert rig.mic.was_open is False


def test_words_still_with_the_recogniser_are_stored_after_the_end(rig: Rig) -> None:
    rig.open()
    rig.ears.go_on.clear()
    rig.speak("The last words.")
    rig.until(lambda: rig.ears.tries)
    rig.session.end("recording")
    assert rig.session.quiet(2.0) is True
    rig.pass_time(1.6)
    rig.until(lambda: rig.freed)
    rig.ears.go_on.set()
    assert rig.session.done.wait(WAIT_S)
    assert rig.table() == [("The last words.", "skipped", "")]


def test_a_lost_microphone_ends_the_talk(rig: Rig) -> None:
    speaking(rig)
    rig.mic.on_event(MicLost())
    rig.wait_state("ended")
    assert rig.told("talk.state")[-1]["ended"] == "mic"


def test_the_recogniser_is_let_go_at_the_end(rig: Rig) -> None:
    rig.open()
    rig.session.end("owner")
    rig.until(lambda: rig.ears.drops == 2)


def test_a_fault_in_the_rules_still_closes_the_microphone(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    speaking(rig)

    def broken(event: m.Event, now: float) -> list[m.Action]:
        raise RuntimeError("a fault")

    monkeypatch.setattr(rig.session._rules, "handle", broken)
    rig.session.skip()
    assert rig.session.done.wait(WAIT_S)
    assert rig.mic.open is False and rig.freed == 1
    assert [row.state for row in rig.rows()] == ["sent", "skipped"]


# --- what fails ----------------------------------------------------------------------------------


def test_a_recogniser_that_crashes_is_tried_once_more(rig: Rig) -> None:
    rig.open()
    rig.speak(WorkerCrashed("died"))
    rig.until(lambda: rig.told("talk.state")[-1]["problem"] == "not_caught")
    assert rig.ears.limits == [15.0, 60.0]  # the second loads the model again


def test_two_replies_that_fail_end_the_talk(rig: Rig) -> None:
    rig.mind.down = True
    rig.open().ask("What now?")
    rig.until(lambda: rig.table()[0][1] == "failed")
    rig.ask("Hello?")
    rig.wait_state("ended")
    assert rig.told("talk.state")[-1]["ended"] == "model"
    assert [row.reason for row in rig.rows()[1::2]] == ["ollama_down", "ollama_down"]


def test_a_voice_that_fails_shows_the_reply_and_the_talk_goes_on(rig: Rig) -> None:
    rig.voice.errors[FIRST] = RuntimeError("broken")
    rig.open().ask("What now?")
    rig.until(lambda: rig.rows()[1].state == "answered")
    assert rig.session.state()["problem"] == "voice"
    assert rig.rows()[1].text == rig.mind.say
    assert rig.warmed == 2


@pytest.mark.parametrize("times", [1, 99])
def test_a_database_that_refuses_never_leaves_the_talk_thinking(rig: Rig, times: int) -> None:
    rig.open()
    rig.failing = times
    rig.speak("What now?")
    rig.until(lambda: rig.ears.tries)
    if times == 1:
        rig.until(lambda: rig.pass_time(1.0) or rig.told("talk.turn"))
        rig.player.wait_playing(FIRST)
        return
    rig.until(lambda: rig.pass_time(1.0) or rig.session.ended)
    rig.until(lambda: not rig.mic.open)
    rig.failing = 0
    assert rig.session.ended == "model"


def test_a_view_that_cannot_be_made_does_not_hold_the_reply_up(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> dict[str, object]:
        raise RuntimeError("a fault")

    rig.open()
    monkeypatch.setattr("evra.talk.keeper.message_view", broken)
    rig.speak("What now?")
    rig.until(lambda: rig.ears.tries)
    rig.until(lambda: rig.pass_time(1.0) or rig.player.now == FIRST)
    assert len(rig.rows()) == 2


@pytest.mark.parametrize("call", ["begin", "add"])
def test_a_voice_that_cannot_be_asked_shows_the_reply(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, call: str
) -> None:
    def broken(*args: object, **kwargs: object) -> int:
        raise RuntimeError("a fault")

    monkeypatch.setattr(rig.session._voice, call, broken)
    rig.open().ask("What now?")
    rig.until(lambda: rig.rows()[1].state == "answered")
    assert rig.session.state()["problem"] == "voice"


def test_a_window_that_does_not_answer_holds_nothing_up(rig: Rig) -> None:
    rig.open()
    rig.answers.clear()
    rig.speak("What now?")
    rig.until(lambda: rig.ears.tries)
    rig.until(lambda: rig.pass_time(1.0) or len(rig.rows()) == 2)
    rig.player.wait_playing(FIRST)
    rig.session.end("recording")
    assert rig.session.done.wait(3.0)
    assert (rig.freed, rig.rows()[1].state) == (1, "cut")
    rig.answers.set()
    rig.wait_state("ended")
    names = [n for n, _ in rig.events if n == "talk.turn"]
    states = [p["state"] for p in rig.told("talk.state")]
    assert (names, states) == (
        ["talk.turn"], ["opening", "listening", "thinking", "speaking", "ended"],
    )  # fmt: skip


def test_the_log_has_no_words(rig: Rig) -> None:
    with structlog.testing.capture_logs() as logs:
        speaking(rig)
        rig.close()
    shown = " ".join(str(line) for line in logs if line["log_level"] != "debug")
    assert "talk_ended" in shown
    for words in ("What now", "First things", "look again"):
        assert words not in shown


# --- any order at all ----------------------------------------------------------------------------


WHAT_HAPPENS = [
    *["speech", "speech", "noise", "time", "time", "sound"],
    *["skip", "say", "down", "lost", "end", "database"],
]


def test_no_order_of_events_locks_it_up_or_loses_a_word(tmp_path: Path) -> None:
    started = time.monotonic()
    for seed in range(300):
        order = random.Random(seed)
        rig = Rig(tmp_path, saved=False, endless=order.random() < 0.5).open()
        said: list[str] = []
        for n in range(order.randint(3, 14)):
            does = order.choice(WHAT_HAPPENS)
            if does == "speech":
                if rig.speak(f"word{n}."):
                    said.append(f"word{n}.")
            elif does == "noise" and not rig.mic.muted:
                rig.mic.on_event(SpeechStarted(rig.clock.now))
                rig.speak("")
            elif does == "time":
                rig.pass_time(order.choice([0.1, 0.8, 2.0]))
            elif does == "sound":
                with rig.log.changed:
                    rig.player._ended = True
                    rig.log.changed.notify_all()
            elif does == "skip":
                rig.session.skip()
            elif does == "say":
                if rig.session.say(f"typed{n}."):
                    said.append(f"typed{n}.")
            elif does == "database":
                rig.failing = 1
            elif does == "down":
                rig.mind.down = order.random() < 0.3
            elif does == "lost" and order.random() < 0.1:
                rig.mic.on_event(MicLost())
            elif does == "end" and order.random() < 0.2:
                rig.session.end(order.choice(["owner", "recording", "closing"]))
            if order.random() < 0.3:
                time.sleep(0.001)
        rig.close()
        asked = " ".join(row.text for row in rig.rows() if row.role == "user")
        assert [words for words in said if words not in asked] == [], f"lost, seed {seed}"
    assert time.monotonic() - started < 20


def test_the_end_is_told_before_the_next_talk_can_begin(rig: Rig) -> None:
    """The next one tells the window through the same teller, as soon as the slot is free."""
    free = rig.session._on_over

    def over() -> None:
        rig.teller("next", {})
        free()

    rig.session._on_over = over
    rig.open()
    rig.close()
    rig.until(lambda: rig.count("next"))
    told = [payload.get("state", name) for name, payload in rig.events]
    assert told.index("ended") < told.index("next")


# --- what loads as it begins ---------------------------------------------------------------------


def test_the_first_turn_does_not_cancel_the_models_load(rig: Rig) -> None:
    rig.mind.loaded.clear()
    rig.open()
    assert rig.mind.helped == []  # nothing is read ahead before it
    rig.ask("What now?")
    rig.player.wait_playing(FIRST)
    assert rig.mind.loading is not None and not rig.mind.loading.is_set()


def test_the_chat_is_read_ahead_after_the_load(rig: Rig) -> None:
    rig.mind.loaded.clear()
    rig.open()
    rig.mind.loaded.set()
    rig.until(lambda: rig.mind.helped == [m.Background(1)])


def test_the_end_stops_the_models_load(rig: Rig) -> None:
    rig.mind.loaded.clear()
    rig.open()
    rig.session.end("recording")
    rig.until(lambda: rig.mind.loading is not None and rig.mind.loading.is_set())


def test_words_said_while_the_recogniser_loads_are_answered(rig: Rig) -> None:
    rig.ears.loaded.clear()
    rig.open()
    rig.speak("What now?")
    for _ in range(3):
        rig.pass_time(60.0)
    assert rig.ears.tries == 0 and rig.told("talk.state")[-1]["state"] == "listening"
    rig.ears.loaded.set()
    rig.player.wait_playing(FIRST)
    assert rig.rows()[0].text == "What now?"


@pytest.mark.parametrize("error", [WorkerCrashed("died"), TimeoutError("hung")])
def test_a_recogniser_that_does_not_load_ends_the_talk_and_says_why(
    rig: Rig, error: Exception
) -> None:
    rig.ears.loaded.clear()
    rig.ears.load_error = error
    rig.open()
    rig.speak("What now?")
    rig.ears.loaded.set()
    rig.wait_state("ended")
    assert rig.told("talk.state")[-1]["ended"] == "recogniser"
    assert rig.session.done.wait(WAIT_S)
    assert rig.ears.load_limits == [60.0]
    assert rig.ears.tries == 0  # what can't load is not asked again and again


def test_a_looked_up_answer_is_kept_with_its_sources(rig: Rig) -> None:
    rig.mind.web = {"searches": [{"tool": "wikipedia", "text": "Okapi"}]}
    rig.open()
    rig.ask("What is an okapi?")
    rig.player.wait_playing(FIRST)
    rig.player.end(FIRST)
    rig.player.end(" Then we look again.")
    rig.until(lambda: rig.rows()[-1].state == "answered")
    assert rig.rows()[-1].answer == rig.mind.web
    assert any(told["searching"] for told in rig.told("talk.state"))
