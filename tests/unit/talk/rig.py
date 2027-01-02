"""A talk's session with everything around it made up: no microphone, voice, model or speaker. The
speaking queue is the real one, on a player that makes no sound. The clock is the test's."""

import sqlite3
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np

from evra.asr.engine import Segment
from evra.audio.frames import SAMPLE_RATE, Int16Array
from evra.audio.vad import SpeechSegment
from evra.capture.sources import CaptureError
from evra.llm.cancel import Cancel
from evra.llm.provider import LlmUnavailable
from evra.llm.stream import stop_if_set
from evra.store.chats import Chat, ChatStore, MemoryChats, Message
from evra.store.db import connect
from evra.store.migrate import migrate
from evra.talk import messages as m
from evra.talk.keeper import Keeper
from evra.talk.listen import ListenEvent, SpeechEnded, SpeechStarted
from evra.talk.partner import PartnerResult
from evra.talk.session import Parts, TalkSession
from evra.talk.speak import SpeakingQueue, SpeechEvent
from evra.talk.teller import Teller
from tests.unit.talk.test_speak import FakePlayer, Log, Voice

WAIT_S = 10.0


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeMic:
    def __init__(self, on_event: Callable[[ListenEvent], None] = lambda event: None) -> None:
        self.on_event = on_event
        self.open = self.muted = False
        self.was_open = False
        self.stuck = False  # Windows holds on to it
        self.error: CaptureError | None = None
        self.opening = threading.Event()
        self.go_on = threading.Event()  # a `start` waits for it
        self.go_on.set()
        self.stops = 0
        self.telling = threading.Lock()  # as the real one, it tells nothing once muted or closed

    def start(self, mic_name: str) -> str:
        self.opening.set()
        assert self.go_on.wait(WAIT_S)
        if self.error is not None:
            raise self.error
        self.open = self.was_open = True
        return mic_name or "Microphone (default)"

    def mute(self) -> None:
        with self.telling:
            self.muted = True

    def unmute(self) -> None:
        self.muted = False

    def stop(self) -> bool:
        self.stops += 1
        if not self.stuck:
            with self.telling:
                self.open = False
        return not self.open


class FakeEars:
    """Each stretch's words are in `heard`, by the first sample's value."""

    def __init__(self) -> None:
        self.heard: list[str | Exception] = []
        self.go_on = threading.Event()  # a transcript waits for it
        self.go_on.set()
        self.tries = self.drops = 0
        self.loaded = threading.Event()  # a load waits for it, then fails with `load_error`
        self.loaded.set()
        self.load_error: Exception | None = None
        self.load_limits: list[float] = []
        self.limits: list[float] = []  # how long each try may take

    def warm_up(self, timeout_s: float) -> None:
        self.load_limits.append(timeout_s)
        assert self.loaded.wait(WAIT_S)
        if self.load_error is not None:
            raise self.load_error

    def transcribe(self, pcm: Int16Array, *, timeout_s: float) -> list[Segment]:
        self.tries += 1
        self.limits.append(timeout_s)
        assert self.go_on.wait(WAIT_S)
        said = self.heard[int(pcm[0])]
        if isinstance(said, Exception):
            raise said
        return [Segment(0, 1000, said, ())] if said else []

    def drop(self) -> None:
        self.drops += 1


class FakeMind:
    """Answers at once with the next of `replies`, or `say`; one that is None waits until it is
    cancelled."""

    def __init__(self) -> None:
        self.say = "First things first. Then we look again."
        self.replies: list[str | None] = []
        self.down = False
        self.web: dict[str, Any] | None = None  # what each was looked up with
        self.asked: list[str] = []
        self.helped: list[m.Background] = []
        self.cancelled = 0
        self.loaded = threading.Event()  # a load waits for it, or for its Cancel
        self.loaded.set()
        self.loading: Cancel | None = None

    def load(self, cancel: Cancel) -> None:
        self.loading = cancel
        cancel.attach(self.loaded.set)
        assert self.loaded.wait(WAIT_S)
        cancel.detach()
        stop_if_set(cancel)

    def answer(
        self,
        chat_id: str,
        said: str,
        on_text: Callable[[str], None],
        on_search: Callable[[], None],
        cancel: Cancel,
    ) -> PartnerResult:
        self.asked.append(said)
        text = self.replies.pop(0) if self.replies else self.say
        if self.down:
            raise LlmUnavailable("down")
        if text is None:
            woken = threading.Event()
            cancel.attach(woken.set)
            assert woken.wait(WAIT_S), "never cancelled"
            cancel.detach()
            self.cancelled += 1
        stop_if_set(cancel)
        assert text is not None
        if self.web is not None:
            on_search()
        for at in range(0, len(text), 9):
            on_text(text[at : at + 9])
        return PartnerResult(text, 100, 20, 1.0, False, web=self.web)

    def help(self, chat_id: str, call: m.Background, cancel: Cancel) -> bool:
        self.helped.append(call)
        return call.name


class Rig:
    def __init__(self, folder: Path, *, saved: bool = True, endless: bool = True) -> None:
        self.db = folder / "talk.db"
        if not self.db.exists():
            with closing(connect(self.db)) as conn:
                migrate(conn)
        self.memory = None if saved else MemoryChats()
        self.clock = Clock()
        self.log = Log()  # the player's, and everything told to the window
        self.answers = threading.Event()  # the window takes an event only while this is set
        self.answers.set()
        self.failing = 0  # the database refuses this many more times
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.ears, self.mind = FakeEars(), FakeMind()
        self.voice = Voice(self.log)
        self.player = FakePlayer(self.log, self.voice)
        self.player.endless = endless
        self.warmed = 0
        self.freed = 0
        self.mic: FakeMic = FakeMic()
        self.teller = Teller(self.emit)
        self.keeper = Keeper(
            connect=self.connect,
            memory=self.memory,
            model=lambda: "fake:1b",
            emit=self.teller,
            sleep=lambda seconds: None,
        )
        self.session = TalkSession(
            Parts(
                microphone=self.make_mic,
                voice=self.make_voice,
                voice_id="voice-1",
                warm_voice=self.warm_voice,
                recogniser=self.ears,
                mind=self.mind,
                keeper=self.keeper,
                emit=self.teller,
                clock=self.clock,
            ),
            on_over=self.free,
        )

    def make_mic(self, on_event: Callable[[ListenEvent], None]) -> FakeMic:
        self.mic.on_event = on_event
        return self.mic

    def make_voice(self, on_event: Callable[[SpeechEvent], None]) -> SpeakingQueue:
        return SpeakingQueue(self.voice, self.player, on_event)

    def warm_voice(self) -> None:
        self.warmed += 1

    def free(self) -> None:
        assert self.mic.stuck or not self.mic.open, "over with the microphone open"
        self.freed += 1

    def connect(self) -> sqlite3.Connection:
        if self.failing:
            self.failing -= 1
            raise sqlite3.OperationalError("unable to open database file")
        return connect(self.db)

    def emit(self, name: str, payload: Mapping[str, Any]) -> None:
        assert self.answers.wait(WAIT_S)
        with self.log.changed:
            self.events.append((name, dict(payload)))
            self.log.changed.notify_all()

    # --- what the test does ----------------------------------------------------------------------

    def open(self) -> "Rig":
        self.session.start()
        name = self.session.open_mic("")
        with closing(self.connect()) as conn:
            chats = ChatStore(conn) if self.memory is None else self.memory
            self.chat: Chat = chats.create(mode="general", title="Talk")
        self.session.opened(self.chat, name, untitled=True, unnamed=True)
        self.wait_state("listening")
        return self

    def speak(self, words: str | Exception) -> bool:
        """False when the microphone does not listen."""
        with self.mic.telling:
            if self.mic.muted or not self.mic.open:
                return False
            self.ears.heard.append(words)
            number = len(self.ears.heard) - 1
            self.mic.on_event(SpeechStarted(self.clock.now))
            pcm = np.full(SAMPLE_RATE, number, dtype=np.int16)
            self.mic.on_event(SpeechEnded(self.clock.now, SpeechSegment(0, number, pcm)))
            return True

    def pass_time(self, seconds: float) -> None:
        self.clock.now += seconds
        self.session._post(m.Tick())

    def ask(self, words: str) -> None:
        """Say it, and let the pause after it pass once its words are known."""
        tries = self.ears.tries
        self.speak(words)
        self.until(lambda: self.ears.tries > tries)
        turns = self.count("talk.turn")
        deadline = time.monotonic() + WAIT_S
        while self.count("talk.turn") == turns:
            assert time.monotonic() < deadline, "no turn"
            self.pass_time(2.0)
            time.sleep(0.002)

    # --- what it sees ----------------------------------------------------------------------------

    def until(self, look: Callable[[], object]) -> None:
        deadline = time.monotonic() + WAIT_S
        while not look():
            assert time.monotonic() < deadline, "it never came"
            time.sleep(0.001)

    def told(self, name: str) -> list[dict[str, Any]]:
        with self.log.changed:
            return [payload for event, payload in self.events if event == name]

    def count(self, name: str) -> int:
        return len(self.told(name))

    def wait_state(self, state: str) -> None:
        self.until(lambda: (told := self.told("talk.state")) and told[-1]["state"] == state)

    def rows(self) -> list[Message]:
        with closing(self.connect()) as conn:
            chats = ChatStore(conn) if self.memory is None else self.memory
            return chats.messages(self.chat.id)

    def table(self) -> list[tuple[str, str, str]]:
        rows = self.rows()
        return [
            (question.text, answer.state, answer.text)
            for question, answer in zip(rows[::2], rows[1::2], strict=True)
        ]

    def close(self) -> None:
        """What every talk comes to: the microphone closed, the slot free once, all stored."""
        self.ears.go_on.set()
        self.ears.loaded.set()
        self.answers.set()
        self.failing = 0
        self.session.end("owner")
        assert self.session.done.wait(WAIT_S), "the talk did not end"
        assert self.session.quiet(WAIT_S) or self.mic.stuck
        assert self.freed == 1
        assert self.player.now is None
        self.wait_state("ended")
        if hasattr(self, "chat"):
            assert [row for row in self.rows() if row.state in ("asking", "streaming")] == []
