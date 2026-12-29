"""The speaking queue. The voice is made up, and the player is made up or the real one on a made-up
speaker, so nothing sounds. What must not happen is looked for once something later has."""

import gc
import sys
import threading
import time
import weakref
from collections.abc import Callable, Iterator

import numpy as np
import pytest

from evra.speech.player import NoSpeaker, Player
from evra.speech.pocket import Speech
from evra.speech.spoken import spoken
from evra.talk.pieces import Piece
from evra.talk.speak import PieceStarted, SpeakingQueue, SpeechEvent, Spoken, VoiceFailed
from tests.unit.speech.test_player import BLOCK, RATE, WAIT, FakeSpeaker

CUT_WITHIN = 0.2


class Log:
    """What happened, in order: the queue's events, and marks the test makes."""

    def __init__(self) -> None:
        self.items: list[object] = []
        self.changed = threading.Condition()
        self.on_event: Callable[[SpeechEvent], None] = lambda event: None

    def __call__(self, event: SpeechEvent) -> None:
        self.mark(event)
        self.on_event(event)

    def mark(self, item: object) -> None:
        with self.changed:
            self.items.append(item)
            self.changed.notify_all()

    def wait_for(self, item: object) -> None:
        self.wait_until(lambda: item in self.items)

    def wait_until(self, look: Callable[[], bool]) -> None:
        with self.changed:
            assert self.changed.wait_for(look, WAIT), "it never came"


class Voice:
    """Each text becomes three blocks of its own number: its place in `said`."""

    def __init__(self, log: Log) -> None:
        self.log = log
        self.said: list[str] = []
        self.voices: list[str] = []
        self.gates: dict[str, threading.Event] = {}  # texts that take until their gate opens
        self.errors: dict[str, Exception] = {}
        self.limits: list[float] = []  # how long each piece may take
        self.made: list[weakref.ref[Speech]] = []

    def say(self, text: str, voice_id: str, *, timeout_s: float = 30.0) -> Speech:
        self.limits.append(timeout_s)
        number = len(self.said)
        with self.log.changed:
            self.said.append(text)
            self.voices.append(voice_id)
            self.log.changed.notify_all()
        if text in self.gates:
            assert self.gates[text].wait(WAIT)
        if text in self.errors:
            raise self.errors[text]
        blocks = 3 if spoken(text) else 0
        speech = Speech(np.full(BLOCK * blocks, number, dtype=np.int16), RATE)
        self.made.append(weakref.ref(speech))
        return speech

    def wait_said(self, *texts: str) -> None:
        self.log.wait_until(lambda: set(texts) <= set(self.said))


class FakePlayer(Player):
    """Each sound lasts until the test ends it or it is stopped. Like the real one, it forgets a
    stop that comes while nothing plays."""

    def __init__(self, log: Log, voice: Voice) -> None:
        super().__init__(FakeSpeaker())
        self.log, self.voice = log, voice
        self.played: list[str] = []
        self.now: str | None = None
        self.error: Exception | None = None
        self._ended = False
        self._stopped = False
        self.endless = True  # otherwise each sound ends at once

    def play(self, speech: Speech) -> bool:
        with self.log.changed:
            assert self.now is None, "two sounds at once"
            if self.error is not None:
                raise self.error
            self.now = self.voice.said[int(speech.samples[0])]
            self.played.append(self.now)
            self._ended, self._stopped = not self.endless, False
            self.log.changed.notify_all()
            assert self.log.changed.wait_for(lambda: self._ended or self._stopped, WAIT)
            self.now = None
            self.log.changed.notify_all()
            return not self._stopped

    def stop(self) -> None:
        with self.log.changed:
            self._stopped = True
            self.log.changed.notify_all()

    def end(self, text: str) -> None:
        """`text` is heard to its end, once it sounds."""
        with self.log.changed:
            assert self.log.changed.wait_for(lambda: self.now == text, WAIT)
            self._ended = True
            self.log.changed.notify_all()

    def wait_playing(self, text: str) -> None:
        self.log.wait_until(lambda: self.now == text)


class GatedPlayer(Player):
    """The real player, held between being asked to play and hearing of any stop."""

    def __init__(self, speaker: FakeSpeaker) -> None:
        super().__init__(speaker)
        self.asked = threading.Event()
        self.gate = threading.Event()
        self.stops = threading.Semaphore(0)

    def play(self, speech: Speech) -> bool:
        self.asked.set()
        assert self.gate.wait(WAIT)
        return super().play(speech)

    def stop(self) -> None:
        super().stop()
        self.stops.release()


class Rig:
    def __init__(self) -> None:
        self.log = Log()
        self.voice = Voice(self.log)
        self.player = FakePlayer(self.log, self.voice)
        self.queue = SpeakingQueue(self.voice, self.player, self.log)

    def reply(self, *texts: str, held: bool = False) -> list[Piece]:
        """A whole reply."""
        self.queue.begin("voice-1", held=held)
        pieces = pieces_of(*texts)
        for piece in pieces:
            self.queue.add(piece)
        self.queue.finish()
        return pieces

    def check_only_new_sounds(self, number: int) -> None:
        """A new reply, the `number`th, is said from start to end."""
        self.player.endless = False
        (new,) = self.reply("New.")
        self.log.wait_for(Spoken(number))
        assert self.log.items[-2:] == [PieceStarted(number, new), Spoken(number)]
        assert self.player.played[-1] == "New."


@pytest.fixture
def rig() -> Iterator[Rig]:
    rig = Rig()
    yield rig
    rig.queue.shutdown()


def pieces_of(*texts: str) -> list[Piece]:
    pieces, at = [], 0
    for text in texts:
        pieces.append(Piece(text, at, at + len(text)))
        at += len(text)
    return pieces


def timed(run: Callable[[], object]) -> float:
    began = time.monotonic()
    run()
    return time.monotonic() - began


def on_thread(run: Callable[[], object]) -> threading.Event:
    done = threading.Event()

    def work() -> None:
        run()
        done.set()

    threading.Thread(target=work, daemon=True).start()
    return done


# --- in order ----------------------------------------------------------------------------


def test_pieces_play_in_order_made_at_most_two_ahead(rig: Rig) -> None:
    texts = ["One.", " Two.", " Three.", " Four.", " Five.", " Six."]
    pieces = rig.reply(*texts)
    for at, text in enumerate(texts):
        rig.player.wait_playing(text)
        rig.voice.wait_said(*texts[: at + 3])  # the next two are made while this one plays
        assert rig.voice.said == texts[: at + 3]
        rig.player.end(text)
    rig.log.wait_for(Spoken(1))
    assert rig.player.played == texts
    assert rig.log.items == [*(PieceStarted(1, piece) for piece in pieces), Spoken(1)]
    assert set(rig.voice.voices) == {"voice-1"}


def test_a_piece_is_told_just_before_its_sound(rig: Rig) -> None:
    sounding: list[tuple[str | None, int]] = []
    rig.log.on_event = lambda _: sounding.append((rig.player.now, len(rig.player.played)))
    rig.player.endless = False
    rig.reply("One.", " Two.")
    rig.log.wait_for(Spoken(1))
    rig.log.wait_until(lambda: len(sounding) == 3)
    assert sounding == [(None, 0), (None, 1), (None, 2)]


def test_the_end_waits_for_the_last_piece(rig: Rig) -> None:
    rig.queue.begin("voice-1")
    one, two = pieces_of("One.", " Two.")
    rig.queue.add(one)
    rig.player.end("One.")
    rig.log.wait_until(lambda: rig.player.now is None)
    rig.log.mark("more")
    rig.queue.add(two)
    rig.player.end(" Two.")
    rig.log.wait_until(lambda: rig.player.now is None)
    rig.log.mark("finish")
    rig.queue.finish()
    rig.log.wait_for(Spoken(1))
    started = [PieceStarted(1, one), "more", PieceStarted(1, two)]
    assert rig.log.items == [*started, "finish", Spoken(1)]


# --- nothing to say ----------------------------------------------------------------------


def test_a_piece_with_nothing_to_say_is_passed_over_and_counts_as_started(rig: Rig) -> None:
    rig.player.endless = False
    pieces = rig.reply("***", "One.", " ---", " Two.", " ...")
    rig.log.wait_for(Spoken(1))
    assert rig.player.played == ["One.", " Two."]
    assert rig.log.items == [*(PieceStarted(1, piece) for piece in pieces), Spoken(1)]


def test_a_blank_first_piece_starts_only_with_the_first_sound(rig: Rig) -> None:
    gate = rig.voice.gates["One."] = threading.Event()
    blank, one = rig.reply("***", "One.")
    rig.voice.wait_said("One.")
    assert rig.queue.hold()  # nothing has sounded, so it is not too late
    rig.queue.release()
    rig.log.mark("made")
    gate.set()
    rig.player.wait_playing("One.")
    assert rig.log.items == ["made", PieceStarted(1, blank), PieceStarted(1, one)]
    rig.queue.cut()


@pytest.mark.parametrize("texts", [(), ("   ",), ("***", " ---")])
def test_a_reply_with_nothing_to_say_is_only_spoken(rig: Rig, texts: tuple[str, ...]) -> None:
    rig.reply(*texts)
    rig.log.wait_for(Spoken(1))
    rig.check_only_new_sounds(2)
    assert rig.log.items[0] == Spoken(1)
    assert len(rig.log.items) == 3


# --- cut ---------------------------------------------------------------------------------


def test_cut_while_playing(rig: Rig) -> None:
    one, _, _ = rig.reply("One.", " Two.", " Three.")
    rig.player.wait_playing("One.")
    assert timed(rig.queue.cut) < CUT_WITHIN
    assert rig.player.now is None
    rig.check_only_new_sounds(2)
    assert rig.log.items[:-2] == [PieceStarted(1, one)]


def test_cut_while_making_drops_the_sound_when_it_comes(rig: Rig) -> None:
    gate = rig.voice.gates["One."] = threading.Event()
    rig.reply("One.", " Two.")
    rig.voice.wait_said("One.")
    assert timed(rig.queue.cut) < CUT_WITHIN
    gate.set()
    rig.check_only_new_sounds(2)
    assert len(rig.log.items) == 2
    assert rig.voice.said == ["One.", "New."]


def test_cut_between_two_pieces(rig: Rig) -> None:
    gate = rig.voice.gates[" Two."] = threading.Event()
    one, _ = rig.reply("One.", " Two.")
    rig.player.end("One.")
    rig.log.wait_until(lambda: rig.player.now is None)
    assert timed(rig.queue.cut) < CUT_WITHIN
    gate.set()
    rig.check_only_new_sounds(2)
    assert rig.log.items[:-2] == [PieceStarted(1, one)]


def test_cut_then_begin_plays_only_the_new_reply(rig: Rig) -> None:
    gate = rig.voice.gates[" Two."] = threading.Event()
    one, _ = rig.reply("One.", " Two.")
    rig.voice.wait_said(" Two.")
    rig.player.wait_playing("One.")
    rig.queue.cut()
    rig.player.endless = False
    (new,) = rig.reply("New.")  # waits in the voice for " Two."
    gate.set()
    rig.log.wait_for(Spoken(2))
    assert rig.player.played == ["One.", "New."]
    assert rig.log.items == [PieceStarted(1, one), PieceStarted(2, new), Spoken(2)]


def test_begin_numbers_the_replies_and_cut_says_that_it_is_quiet(rig: Rig) -> None:
    assert rig.queue.cut() is True  # nothing sounds
    assert rig.queue.begin("voice-1") == 1
    rig.queue.add(Piece("One.", 0, 4))
    rig.player.wait_playing("One.")
    assert rig.queue.cut() is True
    assert rig.queue.begin("voice-1") == 2


def test_a_cut_reply_leaves_no_sound_in_memory(rig: Rig) -> None:
    gate = rig.voice.gates[" Three."] = threading.Event()
    rig.reply("One.", " Two.", " Three.", " Four.")
    rig.player.wait_playing("One.")
    rig.voice.wait_said(" Three.")  # one plays, one waits, one is being made
    assert [speech() is not None for speech in rig.voice.made] == [True, True]
    rig.queue.cut()
    _wait_until_freed(rig.voice.made)  # while the voice is still busy with the third
    gate.set()
    _poll(lambda: len(rig.voice.made) == 3)
    _wait_until_freed(rig.voice.made)


def _wait_until_freed(made: list[weakref.ref[Speech]]) -> None:
    def freed() -> bool:
        gc.collect()
        return not any(speech() for speech in made)

    _poll(freed)


def _poll(look: Callable[[], bool]) -> None:
    until = time.monotonic() + WAIT
    while not look():
        assert time.monotonic() < until
        threading.Event().wait(0.005)


def test_a_piece_gets_ten_seconds_to_be_made(rig: Rig) -> None:
    """Not the voice's own thirty: a hung one would leave a long silence."""
    rig.player.endless = False
    rig.reply("One.", " Two.")
    rig.log.wait_for(Spoken(1))
    assert rig.voice.limits == [10.0, 10.0]


def test_begin_alone_ends_the_reply_before(rig: Rig) -> None:
    rig.reply("One.", " Two.")
    rig.player.wait_playing("One.")
    rig.check_only_new_sounds(2)
    assert rig.player.played == ["One.", "New."]


def test_what_comes_after_a_cut_is_dropped(rig: Rig) -> None:
    rig.queue.cut()
    rig.queue.begin("voice-1")
    rig.queue.cut()
    rig.queue.add(Piece("Late.", 0, 5))
    rig.queue.finish()
    rig.check_only_new_sounds(2)
    assert rig.voice.said == ["New."]
    assert len(rig.log.items) == 2


def test_cut_waits_out_an_event_being_told(rig: Rig) -> None:
    """So that none of the reply can come once it has returned."""
    telling, go_on = threading.Event(), threading.Event()

    def slowly(event: SpeechEvent) -> None:
        if event == PieceStarted(1, one):
            telling.set()
            assert go_on.wait(WAIT)
            rig.log.mark("told")

    one = Piece("One.", 0, 4)
    rig.log.on_event = slowly
    rig.reply("One.")
    assert telling.wait(WAIT)

    def cut() -> None:
        rig.queue.cut()
        rig.log.mark("cut")

    done = on_thread(cut)
    rig.log.wait_until(lambda: rig.queue.hold() is False)
    go_on.set()
    assert done.wait(WAIT)
    rig.check_only_new_sounds(2)
    assert rig.log.items[:3] == [PieceStarted(1, one), "told", "cut"]
    assert rig.player.played == ["New."]


def test_cut_is_heard_by_a_player_that_has_not_begun() -> None:
    log, speaker = Log(), FakeSpeaker()
    voice, player = Voice(log), GatedPlayer(speaker)
    queue = SpeakingQueue(voice, player, log)
    queue.begin("voice-1")
    queue.add(Piece("One.", 0, 4))
    assert player.asked.wait(WAIT)
    assert queue.cut() is False  # it gave up: this may still sound
    done = on_thread(queue.cut)
    for _ in range(3):  # forgotten, all of them
        assert player.stops.acquire(timeout=WAIT)
    assert not done.is_set()
    speaker.holds_at = 0  # were it to sound, it would go on for ever
    player.gate.set()
    assert done.wait(WAIT)
    assert not player.playing
    assert not any(stream.written().any() for stream in speaker.streams)
    assert queue.cut() is True
    queue.shutdown()


# --- hold --------------------------------------------------------------------------------


def test_a_held_reply_is_made_but_does_not_start(rig: Rig) -> None:
    one, _, _ = rig.reply("One.", " Two.", " Three.", held=True)
    rig.voice.wait_said("One.", " Two.")
    rig.log.mark("release")
    rig.queue.release()
    rig.player.wait_playing("One.")
    assert rig.log.items == ["release", PieceStarted(1, one)]
    rig.queue.cut()


def test_hold_before_the_first_sound(rig: Rig) -> None:
    gate = rig.voice.gates["One."] = threading.Event()
    one, _ = rig.reply("One.", " Two.")
    rig.voice.wait_said("One.")
    assert rig.queue.hold()
    gate.set()
    rig.voice.wait_said(" Two.")  # so the first is made
    rig.log.mark("release")
    rig.queue.release()
    rig.player.wait_playing("One.")
    assert rig.log.items == ["release", PieceStarted(1, one)]
    assert not rig.queue.hold()
    rig.queue.cut()


def test_a_held_reply_tells_nothing_at_all(rig: Rig) -> None:
    rig.voice.errors["One."] = RuntimeError("no")
    rig.reply("One.", held=True)
    rig.voice.wait_said("One.")
    assert rig.queue.hold()
    rig.log.mark("release")
    rig.queue.release()
    rig.log.wait_for(VoiceFailed(1, "error"))
    assert rig.log.items == ["release", VoiceFailed(1, "error")]


def test_nothing_to_hold(rig: Rig) -> None:
    assert not rig.queue.hold()
    rig.queue.begin("voice-1")
    assert rig.queue.hold()
    rig.queue.cut()
    assert not rig.queue.hold()


@pytest.fixture
def _eager_threads() -> Iterator[None]:
    """Threads take turns every few microseconds, not every 5 ms."""
    before = sys.getswitchinterval()
    sys.setswitchinterval(5e-6)
    yield
    sys.setswitchinterval(before)


@pytest.mark.usefixtures("_eager_threads")
def test_hold_and_the_first_sound_race_and_one_wins(rig: Rig) -> None:
    rig.player.endless = False
    answers: set[bool] = set()
    delay = 0.0
    for number in range(1, 201):
        gate = rig.voice.gates["One."] = threading.Event()
        (one,) = rig.reply("One.")
        rig.log.wait_until(lambda n=number: len(rig.voice.said) == n)  # type: ignore[misc]
        gate.set()
        asks_at = time.perf_counter() + delay
        while time.perf_counter() < asks_at:
            pass
        held = rig.queue.hold()
        answers.add(held)
        delay = max(0.0, delay + (10e-6 if held else -10e-6))  # stay where either can win
        if held:
            rig.log.mark("release")
            rig.queue.release()
        rig.log.wait_for(Spoken(number))
        items = rig.log.items
        started = items.index(PieceStarted(number, one))
        if held:
            assert items[started - 1] == "release"
        assert items.count(PieceStarted(number, one)) == 1
        items.clear()
    assert answers == {True, False}


# --- a failing voice ---------------------------------------------------------------------


def test_a_voice_that_fails_ends_the_reply_once(rig: Rig) -> None:
    rig.voice.errors[" Two."] = RuntimeError("no")
    one, *_ = rig.reply("One.", " Two.", " Three.", " Four.")
    rig.voice.wait_said(" Two.")
    rig.player.end("One.")
    rig.log.wait_for(VoiceFailed(1, "error"))
    rig.queue.add(Piece("Late.", 0, 5))
    rig.check_only_new_sounds(2)
    assert rig.log.items[:-2] == [PieceStarted(1, one), VoiceFailed(1, "error")]
    assert rig.player.played == ["One.", "New."]
    assert rig.voice.said == ["One.", " Two.", "New."]


@pytest.mark.parametrize(
    ("error", "reason"), [(NoSpeaker("gone"), "no_speaker"), (OSError("odd"), "error")]
)
def test_a_sound_that_can_not_be_played(rig: Rig, error: Exception, reason: str) -> None:
    rig.player.error = error
    one, _ = rig.reply("One.", " Two.")
    rig.log.wait_until(lambda: len(rig.log.items) == 2)
    rig.player.error = None
    rig.check_only_new_sounds(2)
    failed = VoiceFailed(1, "no_speaker" if reason == "no_speaker" else "error")
    assert rig.log.items[:-2] == [PieceStarted(1, one), failed]


# --- calls from an event, and the end ----------------------------------------------------


def test_an_event_may_cut_and_begin(rig: Rig) -> None:
    new = Piece("New.", 0, 4)
    took: list[float] = []

    def on_event(event: SpeechEvent) -> None:
        if event == PieceStarted(1, blank):
            took.append(timed(rig.queue.cut))
            took.append(timed(lambda: rig.queue.begin("voice-2")))
            rig.queue.add(new)
            rig.queue.finish()

    rig.player.endless = False
    rig.log.on_event = on_event
    blank = pieces_of("***", "One.")[0]
    rig.reply("***", "One.")
    rig.log.wait_for(Spoken(2))
    assert rig.log.items == [PieceStarted(1, blank), PieceStarted(2, new), Spoken(2)]
    assert rig.player.played == ["New."]
    assert max(took) < CUT_WITHIN


def test_an_event_that_raises_does_not_end_the_queue(rig: Rig) -> None:
    def broken(event: SpeechEvent) -> None:
        raise RuntimeError("odd")

    rig.log.on_event = broken
    rig.player.endless = False
    rig.reply("One.")
    rig.log.wait_for(Spoken(1))
    rig.check_only_new_sounds(2)


def test_shutdown_ends_the_sound_and_both_threads(rig: Rig) -> None:
    before = set(threading.enumerate())
    rig = Rig()
    ours = set(threading.enumerate()) - before
    assert len(ours) == 2
    gate = rig.voice.gates[" Two."] = threading.Event()
    rig.reply("One.", " Two.")
    rig.player.wait_playing("One.")
    rig.voice.wait_said(" Two.")
    assert timed(rig.queue.shutdown) < 1.5  # it does not wait for the voice
    assert rig.player.now is None
    gate.set()
    for thread in ours:
        thread.join(WAIT)
        assert not thread.is_alive()
    assert rig.queue.begin("voice-1") == 0  # it does nothing, and says so
    rig.queue.add(Piece("Late.", 0, 5))
    assert not rig.queue.hold()
    assert rig.queue.cut() is True
    assert rig.player.played == ["One."]
