"""The Talk service, wired to the real meeting and assistant services as the app wires them. No
microphone, voice, recogniser, model or speaker: all made up."""

import random
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from evra.audio.frames import SAMPLE_RATE
from evra.audio.vad import SpeechSegment
from evra.capture.sources import CaptureError
from evra.config import Settings, SetupSettings
from evra.llm.cancel import Cancel
from evra.llm.provider import ChatChunk, ChatMessage
from evra.llm.stream import stop_if_set
from evra.modelstore import load_catalog
from evra.services import talk as talk_module
from evra.services.assistant import AssistantService
from evra.services.meetings import MeetingService
from evra.services.slot import JobSlot
from evra.services.talk import TalkService
from evra.store.chats import Chat, ChatStore, MemoryChats
from evra.store.db import connect
from evra.talk.listen import ListenEvent, SpeechEnded, SpeechStarted
from evra.talk.messages import Event, Tick
from evra.talk.session import Parts, TalkSession
from evra.transcribe.cli import SPEECH_MODELS
from evra.workers.protocol import WorkerCrashed
from tests.unit.services.assistant_harness import A19, LLM, NOW
from tests.unit.services.test_meeting_service import Events, FakeMicCheck, make
from tests.unit.services.test_voices import put_on_disk
from tests.unit.talk.rig import Clock, FakeEars, FakeMic
from tests.unit.talk.test_speak import FakePlayer, Log, Voice

WAIT_S = 10.0
REPLY = "First things first. Then we look again."


class Model:
    def __init__(self) -> None:
        self.asked: list[str] = []
        self.hold = threading.Event()  # an answer waits for it
        self.hold.set()
        self.hold_title = False  # a naming call runs until it is cancelled
        self.naming = threading.Event()

    def chat_stream(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        *,
        max_output_tokens: int,
        cancel: Cancel | None = None,
        **_: Any,
    ) -> Iterator[ChatChunk]:
        if messages[-1].content == A19:
            if self.hold_title:
                self.hold_title = False
                assert cancel is not None
                woken = threading.Event()
                cancel.attach(woken.set)
                self.naming.set()
                assert woken.wait(WAIT_S), "it did not give way"
                stop_if_set(cancel)
            return iter([ChatChunk("A plan"), ChatChunk(done=True)])
        if max_output_tokens > 1:
            self.asked.append(messages[-1].content)
            if cancel is not None:
                cancel.attach(self.hold.set)
            assert self.hold.wait(WAIT_S)
        return iter([ChatChunk(REPLY), ChatChunk(done=True)])

    def __getattr__(self, name: str) -> Any:  # load, gpu_share: nothing to say
        return lambda *args, **kwargs: None


class SpokenVoice(Voice):
    def warm_up(self) -> None: ...


class App:
    """Evra's services as `build_app` wires them, as far as a talk meets them."""

    def __init__(self, folder: Path, *, settings: Settings | None = None, **kw: Any) -> None:
        self.slot = JobSlot()
        self.memory = MemoryChats()
        self.model = Model()
        self.log = Log()
        self.voice = SpokenVoice(self.log)
        self.player = FakePlayer(self.log, self.voice)
        self.ears = FakeEars()
        self.clock = Clock()
        self.mics: list[FakeMic] = []
        self.next_mic: Callable[[], FakeMic] = FakeMic
        self.voice_ready = True
        self.refreshed: list[bool] = []  # each listing, and whether a talk's mic was open
        self.checks: list[FakeMicCheck] = []

        def mic_check(on_level: Callable[[float], None]) -> FakeMicCheck:
            self.checks.append(FakeMicCheck(on_level))
            return self.checks[-1]

        settings = settings or Settings(llm=LLM)
        self.meetings: MeetingService
        self.events: Events
        self.meetings, self.events, self.kit, self.paths = make(
            folder,
            slot=self.slot,
            settings=settings,
            mic_check_for=mic_check,
            device_refresher=self.refresh,
            talk=lambda: self.talk,
            **kw,
        )
        for model_id in SPEECH_MODELS:
            put_on_disk(load_catalog()[model_id], self.paths.models_dir)
        self.assistant = AssistantService(
            paths=self.paths,
            llm=lambda: LLM,
            emit=self.events,
            recording_busy=lambda: (
                self.meetings.state()["state"] in ("loading", "recording", "stopping")
            ),
            note_busy=lambda: self.meetings.state()["state"] == "processing",
            slot=self.slot,
            provider_factory=lambda s: self.model,  # type: ignore[arg-type, return-value]
            now=lambda: NOW,
            memory=self.memory,
            talk=lambda: self.talk,
        )
        self.talk = TalkService(
            paths=self.paths,
            settings=lambda: self.meetings.settings,
            emit=self.events,
            slot=self.slot,
            memory=self.memory,
            take=self.assistant.take,
            note_busy=lambda: self.meetings.state()["state"] == "processing",
            opening=self.meetings.opening_for_talk,
            voice_ready=lambda: self.voice_ready,
            voice_id=lambda: "voice-1",
            voice=self.voice,
            provider_factory=lambda s: self.model,  # type: ignore[arg-type, return-value]
            microphone=self.mic_for,
            recogniser=lambda: self.ears,
            player=lambda: self.player,
            now=lambda: NOW,
            clock=self.clock,
        )

    def mic_for(self, on_event: Callable[[ListenEvent], None]) -> FakeMic:
        mic = self.next_mic()
        mic.on_event = on_event
        self.mics.append(mic)
        return mic

    def refresh(self) -> None:
        self.refreshed.append(any(mic.open for mic in self.mics))

    def ok(self, chat_id: str | None = None, save: bool = True) -> str:
        reply = self.talk.start(chat_id, save, "")
        assert reply["ok"] is True, reply
        return str(reply["chat"]["id"])

    def pass_time(self, seconds: float) -> None:
        self.clock.now += seconds
        with self.talk._lock:
            session = self.talk._session
        if session is not None:
            session._post(Tick())

    def all_words(self) -> str:
        """Every question in every chat, saved or not."""
        with closing(connect(self.paths.db_path)) as conn:
            return " ".join(
                message.text
                for chats in (ChatStore(conn), self.memory)
                for chat in chats.list()
                for message in chats.messages(chat.id)
                if message.role == "user"
            )

    def speak(self, words: str) -> bool:
        mic = self.mics[-1]
        with mic.telling:
            if mic.muted or not mic.open:
                return False
            self.ears.heard.append(words)
            pcm = np.full(SAMPLE_RATE, len(self.ears.heard) - 1, dtype=np.int16)
            mic.on_event(SpeechStarted(self.clock.now))
            mic.on_event(SpeechEnded(self.clock.now, SpeechSegment(0, 0, pcm)))
            return True

    def until(self, look: Callable[[], object]) -> None:
        deadline = time.monotonic() + WAIT_S
        while not look():
            assert time.monotonic() < deadline, "it never came"
            time.sleep(0.001)

    def ended(self) -> Mapping[str, Any]:
        self.until(lambda: not self.talk.running)
        return self.events.wait_for("talk.state", state="ended")

    def chats(self) -> list[str]:
        with closing(connect(self.paths.db_path)) as conn:
            return [chat.title for chat in ChatStore(conn).list()]

    def states(self, chat_id: str) -> list[tuple[str, str]]:
        with closing(connect(self.paths.db_path)) as conn:
            return [(m.state, m.text) for m in ChatStore(conn).messages(chat_id)]

    def close(self) -> None:
        self.model.hold.set()
        for mic in self.mics:
            mic.go_on.set()
        self.talk.shutdown()
        self.until(lambda: not self.talk.running)
        assert not any(mic.open for mic in self.mics)
        assert self.player.now is None
        self.until(lambda: not self.slot.busy())
        self.meetings.shutdown()
        self.assistant.shutdown()


@pytest.fixture
def app(tmp_path: Path) -> Iterator[App]:
    made = App(tmp_path)
    yield made
    made.close()


# --- starting ------------------------------------------------------------------------------------


def test_a_talk_in_a_new_chat(app: App) -> None:
    reply = app.talk.start(None, True, "")
    assert (reply["ok"], reply["chat"]["mode"], reply["chat"]["saved"]) == (True, "general", True)
    app.events.wait_for("talk.state", state="listening", chat_id=reply["chat"]["id"])
    assert app.talk.running and app.slot.busy()
    assert app.refreshed == [False]
    assert app.talk.end() == {"ok": True}
    assert app.ended()["ended"] == "owner"
    assert app.slot.busy() is False


def refusal(app: App, chat_id: object = None, save: object = True) -> Any:
    reply = app.talk.start(chat_id, save, "")
    assert reply["ok"] is False
    return reply["reason"]


def test_a_start_is_refused_for_the_first_reason_that_holds(tmp_path: Path) -> None:
    settings = Settings(llm=LLM, setup=SetupSettings(profile="later"))
    app = App(tmp_path, settings=settings, speech=False)
    app.voice_ready = False
    model = load_catalog()[SPEECH_MODELS[1]]
    for file in model.directory(app.paths.models_dir).iterdir():
        file.unlink()
    with closing(connect(app.paths.db_path)) as conn:
        chat_id = ChatStore(conn).create(mode="general", title="Kept").id

    assert app.slot.take()
    assert app.meetings.start("")["ok"] is True
    assert refusal(app, 3) == refusal(app, None, "yes") == "invalid"
    assert refusal(app, "nobody") == "recording"
    app.slot.release()
    app.meetings.stop()
    app.events.wait_for("recording.state", state="idle")
    assert app.slot.take()
    assert refusal(app, "nobody") == "busy"
    app.slot.release()
    assert refusal(app, "nobody") == "unknown"
    assert refusal(app, chat_id) == "no_model"
    app.meetings.change_settings(lambda s: s.model_copy(update={"setup": SetupSettings()}))
    assert refusal(app, chat_id) == "no_voice"
    app.voice_ready = True
    assert refusal(app, chat_id) == "no_speech_model"
    put_on_disk(model, app.paths.models_dir)
    app.next_mic = no_mic
    reply = app.talk.start(chat_id, True, "")
    assert reply == {"ok": False, "reason": "mic", "error": "it is in use", "hint": "Close it."}
    app.next_mic = FakeMic
    assert app.slot.busy() is False
    app.ok(chat_id)
    app.close()


def no_mic() -> FakeMic:
    mic = FakeMic()
    mic.error = CaptureError("it is in use", hint="Close it.")
    return mic


def test_a_note_being_written_refuses_a_talk(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app.meetings, "state", lambda: {"state": "processing"})
    assert refusal(app) == "note"


def test_a_microphone_that_cannot_open_leaves_no_chat(app: App) -> None:
    app.next_mic = no_mic
    assert refusal(app) == "mic"
    assert (app.chats(), app.slot.busy(), app.talk.running) == ([], False, False)


def test_a_chat_nothing_was_said_in_goes_with_the_next_talk(app: App) -> None:
    first = app.ok()
    app.talk.end()
    app.ended()
    assert len(app.chats()) == 1  # the window still shows it
    second = app.ok()
    assert (len(app.chats()), first != second) == (1, True)


def test_a_chat_that_is_not_saved_is_shared_with_the_assistant(app: App) -> None:
    chat_id = app.ok(save=False)
    assert app.talk.say(" Typed. ") == {"ok": True}
    app.player.wait_playing("First things first.")
    assert app.chats() == []

    def shown() -> list[tuple[str, str]]:
        opened = app.assistant.open_chat(chat_id)
        assert opened is not None
        return [(m["state"], m["text"]) for m in opened["messages"]]

    app.until(lambda: shown() == [("sent", "Typed."), ("streaming", REPLY)])  # the live answer
    app.talk.end()
    app.ended()
    assert app.ok(chat_id) == chat_id


def test_a_talk_in_a_my_meetings_chat_is_general_and_leaves_the_switch(app: App) -> None:
    with closing(connect(app.paths.db_path)) as conn:
        chat_id = ChatStore(conn).create(mode="meetings", title="Meetings").id
    app.ok(chat_id)
    app.talk.say("Typed.")
    app.player.wait_playing("First things first.")
    with closing(connect(app.paths.db_path)) as conn:
        chats = ChatStore(conn)
        assert chats.get(chat_id).mode == "meetings"
        assert {m.mode for m in chats.messages(chat_id)} == {"general"}


def ended_with_words_to_come(app: App) -> TalkSession:
    """A talk in a chat of its own that is over, its only words still with the recogniser."""
    app.ok()
    app.ears.go_on.clear()
    assert app.speak("The last words.")
    app.until(lambda: app.ears.tries)
    session = app.talk._session
    assert session is not None
    app.talk.end()
    app.until(lambda: session._rules.ended)
    app.pass_time(1.6)
    app.until(lambda: not app.talk.running)
    return session


def test_a_new_talk_leaves_the_last_ones_chat_until_its_words_are_stored(app: App) -> None:
    before = ended_with_words_to_come(app)
    app.ok()
    app.ears.go_on.set()
    assert before.done.wait(WAIT_S)
    assert app.all_words() == "The last words."


def test_closing_leaves_a_chat_whose_words_are_still_to_come(app: App) -> None:
    before = ended_with_words_to_come(app)
    app.talk.shutdown()
    app.ears.go_on.set()
    assert before.done.wait(WAIT_S)
    assert app.all_words() == "The last words."


@pytest.mark.parametrize("save", [True, False])
@pytest.mark.parametrize("record", [True, False])
def test_words_typed_while_it_opens_are_kept_whatever_ends_it(
    app: App, save: bool, record: bool
) -> None:
    held = FakeMic()
    held.go_on.clear()
    app.next_mic = lambda: held
    starting = threading.Thread(target=lambda: app.talk.start(None, save, ""), daemon=True)
    starting.start()
    assert held.opening.wait(WAIT_S)
    assert app.talk.say("Typed early.") == {"ok": True}
    if record:
        threading.Thread(target=app.meetings.start, args=("",), daemon=True).start()
    else:
        app.talk.end()
    app.until(lambda: held.stops)
    held.go_on.set()
    starting.join(WAIT_S)
    app.until(lambda: app.all_words() == "Typed early.")
    assert len(app.chats()) == (1 if save else 0)


def test_the_first_words_title_a_new_chat_and_no_later_ones(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The talk ends, and stores what was typed, just before it hears that its chat is open."""
    opened = TalkSession.opened

    def late(self: TalkSession, *args: Any, **kwargs: Any) -> None:
        self.say("Typed early.")
        self.end("owner")
        assert self.done.wait(WAIT_S)
        opened(self, *args, **kwargs)
        assert self._keeper.untitled is False

    monkeypatch.setattr(TalkSession, "opened", late)
    app.talk.start(None, True, "")
    assert app.chats() == ["Typed early."]


@pytest.mark.parametrize("error, reason", [(KeyError, "unknown"), (sqlite3.Error, "busy")])
def test_a_chat_that_cannot_be_read_is_not_the_microphones_fault(
    app: App, monkeypatch: pytest.MonkeyPatch, error: type[Exception], reason: str
) -> None:
    with closing(connect(app.paths.db_path)) as conn:
        chat_id = ChatStore(conn).create(mode="general", title="Kept").id

    def broken(self: ChatStore, chat_id: str) -> None:
        raise error("gone")

    monkeypatch.setattr(ChatStore, "messages", broken)
    assert app.talk.start(chat_id, True, "") == {"ok": False, "reason": reason}
    assert app.mics[0].was_open and not app.mics[0].open
    monkeypatch.undo()


# --- what the window asks ------------------------------------------------------------------------


def test_calls_with_no_talk_or_nothing_to_say_are_refused(app: App) -> None:
    unknown = {"ok": False, "reason": "unknown"}
    assert app.talk.say("Hi") == app.talk.skip() == app.talk.end() == unknown
    assert app.talk.state() == {
        "state": "ended", "chat_id": "", "mic": "", "ended": "", "problem": "",
        "searching": False, "mode": "general", "seconds": 0,
    }  # fmt: skip
    app.ok()
    for text in ("", "  ", 3, None, "x" * 2001):
        assert app.talk.say(text) == {"ok": False, "reason": "invalid"}


def test_skip_cuts_the_answer_off(app: App) -> None:
    chat_id = app.ok()
    app.talk.say("Typed.")
    app.player.wait_playing("First things first.")
    app.talk.skip()
    app.until(lambda: app.states(chat_id)[1] == ("cut", "First things first."))
    assert app.talk.state()["state"] == "listening"


# --- shared use ----------------------------------------------------------------------------------


def test_asking_elsewhere_is_refused_and_names_the_talks_chat(app: App) -> None:
    chat_id = app.ok()
    reply = app.assistant.ask(None, "general", "Hello?")
    assert (reply["reason"], reply["busy_chat"]["id"]) == ("busy", chat_id)
    assert refusal(app) == "busy"


def test_what_a_typed_answer_does_in_the_background_gives_way(app: App) -> None:
    app.model.hold_title = True
    chat_id = app.assistant.ask(None, "general", "Hello?")["chat"]["id"]
    assert app.model.naming.wait(WAIT_S)
    app.ok(chat_id)
    app.talk.say("Typed.")
    app.player.wait_playing("First things first.")


def test_deleting_the_chat_ends_its_talk_only(app: App) -> None:
    with closing(connect(app.paths.db_path)) as conn:
        other = ChatStore(conn).create(mode="general", title="Other").id
    chat_id = app.ok()
    app.talk.say("Typed.")
    app.player.wait_playing("First things first.")
    app.assistant.delete(other)
    assert app.talk.running
    assert app.assistant.delete(chat_id) == {"ok": True}
    assert app.ended()["ended"] == "owner"
    assert app.chats() == []


def test_devices_are_not_listed_again_while_a_talk_runs(app: App) -> None:
    app.ok()
    app.meetings.list_mics()
    assert app.refreshed == [False]  # only as it opened
    app.talk.end()
    app.ended()
    app.meetings.list_mics()
    assert app.refreshed == [False, False]


def test_devices_are_not_listed_again_while_the_last_microphone_closes(app: App) -> None:
    app.ok()
    app.mics[0].stuck = True
    app.talk.end()
    app.ended()
    app.until(lambda: app.mics[0].stops)
    app.meetings.list_mics()
    assert app.refreshed == [False]
    assert refusal(app) == "mic"
    app.mics[0].stuck = False
    app.meetings.list_mics()
    assert app.refreshed == [False, False]
    app.ok()


def test_a_mic_check_is_refused_while_a_talk_runs_and_ended_by_one(app: App) -> None:
    assert app.meetings.check_mic("") == {"ok": True}
    app.ok()
    assert app.checks[0].running is False
    assert app.meetings.check_mic("") == {"ok": False, "reason": "busy"}


def test_a_note_is_not_written_while_a_talk_runs(app: App) -> None:
    app.ok()
    assert app.meetings.write_note("m1") == {"ok": False}
    assert app.meetings.state()["state"] == "idle"
    assert app.talk.running


# --- a recording goes first ----------------------------------------------------------------------


def test_record_ends_the_talk_before_it_lists_the_devices(app: App) -> None:
    chat_id = app.ok()
    app.talk.say("Typed.")
    app.player.wait_playing("First things first.")
    assert app.meetings.start("")["ok"] is True
    assert not app.mics[0].open and app.player.now is None
    assert app.kit.refreshes == [True]
    assert app.ended()["ended"] == "recording"
    app.until(lambda: app.states(chat_id)[1] == ("cut", "First things first."))
    assert refusal(app) == "recording"


def test_a_microphone_that_will_not_close_keeps_the_old_device_list(app: App) -> None:
    app.ok()
    app.mics[0].stuck = True
    started = time.monotonic()
    assert app.meetings.start("")["ok"] is True
    assert time.monotonic() - started < 4
    assert app.kit.refreshes == [False]
    app.mics[0].stuck = False
    assert app.talk.devices_free() is True


def test_record_while_the_talk_opens_its_microphone(app: App) -> None:
    held = FakeMic()
    held.go_on.clear()
    app.next_mic = lambda: held
    replies: list[dict[str, Any]] = []
    starting = threading.Thread(
        target=lambda: replies.append(app.talk.start(None, True, "")), daemon=True
    )
    starting.start()
    assert held.opening.wait(WAIT_S)
    recorded: list[dict[str, Any]] = []
    record = threading.Thread(target=lambda: recorded.append(app.meetings.start("")), daemon=True)
    record.start()
    app.until(lambda: held.stops)
    held.go_on.set()
    for thread in (starting, record):
        thread.join(WAIT_S)
    assert (replies, recorded[0]["ok"]) == ([{"ok": False, "reason": "recording"}], True)
    assert held.open is False and app.kit.refreshes == [True]
    assert app.chats() == []


def test_record_and_talk_at_once_never_list_devices_under_an_open_microphone(
    tmp_path: Path,
) -> None:
    app = App(tmp_path, speech=False)
    for _ in range(15):
        go = threading.Barrier(3)
        done: list[dict[str, Any]] = []

        def at_once(run: Callable[[], dict[str, Any]], go: threading.Barrier = go) -> None:
            go.wait()
            done.append(run())  # noqa: B023

        for run in (
            lambda: app.talk.start(None, True, ""),
            lambda: app.meetings.start(""),
            lambda: {"mics": app.meetings.list_mics()},
        ):
            threading.Thread(target=at_once, args=(run,), daemon=True).start()
        app.until(lambda: len(done) == 3)  # noqa: B023
        assert app.meetings.state()["state"] == "recording", done
        assert not any(mic.open for mic in app.mics)
        app.until(lambda: not app.talk.running)
        app.meetings.stop()
        app.until(lambda: app.meetings.state()["state"] == "idle")
    assert True not in app.refreshed
    app.close()


# --- closing -------------------------------------------------------------------------------------


def test_closing_the_window_ends_the_talk_in_time(app: App) -> None:
    chat_id = app.ok()
    app.talk.say("Typed.")
    app.player.wait_playing("First things first.")
    started = time.monotonic()
    app.talk.shutdown()
    assert time.monotonic() - started < 2.5
    assert app.states(chat_id)[1] == ("cut", "First things first.")
    assert app.talk.start(None, True, "") == {"ok": False, "reason": "busy"}
    assert app.slot.busy() is False


def test_a_window_that_closes_just_as_a_talk_begins_ends_it(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    def made(parts: Parts, *, on_over: Callable[[], None]) -> TalkSession:
        app.talk.shutdown()  # after the first look at whether it closes
        return TalkSession(parts, on_over=on_over)

    monkeypatch.setattr(talk_module, "TalkSession", made)
    assert app.talk.start(None, True, "")["ok"] is False
    app.until(lambda: not app.talk.running)
    assert not any(mic.open for mic in app.mics)
    assert app.slot.busy() is False


def test_no_order_of_talks_recordings_and_words_loses_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whole talks one after another: words typed as they open, and words that the recogniser
    gives only after the next talk began."""
    sessions: list[TalkSession] = []

    def made(parts: Parts, *, on_over: Callable[[], None]) -> TalkSession:
        sessions.append(TalkSession(parts, on_over=on_over))
        return sessions[-1]

    monkeypatch.setattr(talk_module, "TalkSession", made)
    app = App(tmp_path, speech=False)
    app.player.endless = False
    said: list[str] = []
    for seed in range(60):
        order = random.Random(seed)
        mic = FakeMic()
        app.next_mic = lambda mic=mic: mic  # type: ignore[misc]
        if order.random() < 0.6:
            mic.go_on.clear()
        starting = threading.Thread(
            target=app.talk.start, args=(None, order.random() < 0.7, ""), daemon=True
        )
        starting.start()
        app.until(lambda s=starting, m=mic: m.opening.is_set() or not s.is_alive())  # type: ignore[misc]
        for n in range(order.randint(2, 9)):
            does = order.choice(["say", "speak", "slow", "time", "end", "open"])
            if does == "say" and app.talk.say(f"typed-{seed}-{n}.")["ok"]:
                said.append(f"typed-{seed}-{n}.")
            elif does == "speak" and app.mics and app.speak(f"said-{seed}-{n}."):
                said.append(f"said-{seed}-{n}.")
            elif does == "slow":
                app.ears.go_on.clear()
            elif does == "time":
                app.pass_time(order.choice([0.8, 2.0]))
            elif does == "end":
                app.talk.end()
            elif does == "open":
                mic.go_on.set()
        recording = order.random() < 0.3
        if recording:
            record = threading.Thread(target=app.meetings.start, args=("",), daemon=True)
            record.start()
            app.until(lambda r=record: not app.talk.running or not r.is_alive() or mic.stops)  # type: ignore[misc]  # noqa: B023
        else:
            app.talk.end()
        mic.go_on.set()
        starting.join(WAIT_S)
        app.until(lambda: app.pass_time(1.0) or not app.talk.running)
        if recording:
            record.join(WAIT_S)
            app.meetings.stop()
            app.until(lambda: app.meetings.state()["state"] == "idle")
        if order.random() < 0.6:
            app.ears.go_on.set()
    app.ears.go_on.set()
    for session in sessions:
        assert session.done.wait(WAIT_S)
    stored = app.all_words()
    assert [words for words in said if words not in stored] == []
    assert len(said) > 60
    app.close()


def test_the_app_makes_its_own_listener_queue_and_recogniser(app: App) -> None:
    """The real ones can be made without a device or a worker starting."""
    listener = app.talk._listener(lambda event: None)
    assert listener.stop() is True
    queue = app.talk._speaking_queue(lambda event: None)
    assert queue.cut() is True
    queue.shutdown()
    assert talk_module.VAD_ID == "silero-vad"


def test_an_unused_chat_that_could_not_be_deleted_is_tried_again(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.ok()
    app.talk.end()
    app.ended()
    app.until(lambda: app.talk._past[0].done.is_set())
    refusing = [True]

    def flaky(path: Path) -> sqlite3.Connection:
        if refusing:
            refusing.pop()
            raise sqlite3.OperationalError("database is locked")
        return connect(path)

    monkeypatch.setattr(talk_module, "connect", flaky)
    app.ok()
    assert refusing == []
    assert len(app.chats()) == 2
    app.talk.shutdown()
    assert app.chats() == []


@pytest.mark.parametrize("by, reason", [("owner", "ended"), ("recording", "recording")])
def test_a_talk_that_ended_as_its_chat_was_opened_says_so(
    app: App, monkeypatch: pytest.MonkeyPatch, by: str, reason: str
) -> None:
    chat_for = app.talk._chat_for

    def ended_meanwhile(session: TalkSession, chat_id: str | None) -> tuple[Chat, bool, bool]:
        found = chat_for(session, chat_id)
        if by == "recording":
            assert app.talk.end_for_recording() is True
        else:
            assert app.talk.end() == {"ok": True}
        app.until(lambda: session._rules.ended)
        return found

    monkeypatch.setattr(app.talk, "_chat_for", ended_meanwhile)
    assert refusal(app) == reason
    assert app.ended()["ended"] == by
    assert not app.mics[0].open


def test_an_end_that_is_still_on_its_way_counts_as_the_talk_opens(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(talk_module, "QUIET_S", 0.05)
    chat_for, go_on = app.talk._chat_for, threading.Event()

    def ending(session: TalkSession, chat_id: str | None) -> tuple[Chat, bool, bool]:
        step = session._step

        def later(event: Event) -> None:
            assert go_on.wait(WAIT_S)
            step(event)

        monkeypatch.setattr(session, "_step", later)
        assert app.talk.end() == {"ok": True}
        return chat_for(session, chat_id)

    monkeypatch.setattr(app.talk, "_chat_for", ending)
    reply = app.talk.start(None, True, "")
    go_on.set()
    assert reply == {"ok": False, "reason": "ended"}
    assert app.ended()["ended"] == "owner"


def test_a_recogniser_that_does_not_load_refuses_the_talk_that_opens(app: App) -> None:
    held = FakeMic()
    held.go_on.clear()
    app.next_mic = lambda: held
    app.ears.load_error = WorkerCrashed("died")
    replies: list[Any] = []
    starting = threading.Thread(target=lambda: replies.append(refusal(app)), daemon=True)
    starting.start()
    app.until(lambda: held.stops)
    held.go_on.set()
    starting.join(WAIT_S)
    assert replies == ["recogniser"]


def test_a_talk_starts_where_settings_say_and_its_switch_can_be_moved(app: App) -> None:
    app.meetings.change_settings(
        lambda s: s.model_copy(update={"talk": s.talk.model_copy(update={"starts_in": "meetings"})})
    )
    assert app.talk.start(None, True, "")["chat"]["mode"] == "meetings"
    assert app.talk.state()["mode"] == "meetings"
    assert app.talk.set_mode("general") == {"ok": True}
    assert not app.talk.set_mode("web")["ok"]
    app.until(lambda: app.talk.state()["mode"] == "general")
    app.talk.end()
    app.until(lambda: not app.talk.running)
    assert app.talk.start(None, True, "", "general")["chat"]["mode"] == "general"  # picked by hand
