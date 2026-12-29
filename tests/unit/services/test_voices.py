"""The voice service. The player is the real one on a made-up speaker (no sound), the voice is
made up too, and nothing is downloaded: `ensure` is injected."""

import errno
import ssl
import tarfile
import threading
import time
import urllib.error
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import structlog

from evra.capture.devices import MicList, refresh_devices
from evra.config import Settings, TalkSettings
from evra.constants import APP_NAME
from evra.modelstore import (
    MARKER,
    DiskFull,
    DownloadStopped,
    ModelError,
    ModelSpec,
    load_voices,
)
from evra.paths import AppPaths
from evra.services.voices import SAMPLE, VoiceService
from evra.speech.player import Player
from evra.speech.pocket import Speech
from tests.unit.services.test_meeting_service import Events, make
from tests.unit.speech.test_player import BLOCK, RATE, WAIT, FakeSpeaker

CATALOG = load_voices()
MB = 1_000_000


def put_on_disk(spec: ModelSpec, models_dir: Path) -> None:
    folder = spec.directory(models_dir)
    folder.mkdir(parents=True, exist_ok=True)
    for file in spec.files:
        (folder / file.name).write_bytes(b"x")
    (folder / MARKER).write_text("ok\n", encoding="utf-8")


class Voice:
    """Says each voice's sample as three blocks of that voice's number."""

    def __init__(self) -> None:
        self.said: list[tuple[str, str]] = []
        self.slow: dict[str, threading.Event] = {}  # a voice here waits for its event
        self.making = threading.Event()
        self.error: Exception | None = None
        self.idle_asked = threading.Event()
        self.stopped = threading.Event()

    def say(self, text: str, voice_id: str, *, timeout_s: float = 30.0) -> Speech:
        self.said.append((text, voice_id))
        self.making.set()
        if voice_id in self.slow:
            assert self.slow[voice_id].wait(WAIT)
        if self.error is not None:
            raise self.error
        return Speech(np.full(BLOCK * 3, int(voice_id[-1]), dtype=np.int16), RATE)

    def stop_if_idle(self) -> bool:
        self.idle_asked.set()
        return False

    def stop(self) -> None:
        self.stopped.set()


class GatedPlayer(Player):
    """The real player, held between being asked to play and hearing of any stop."""

    def __init__(self, speaker: FakeSpeaker) -> None:
        super().__init__(speaker)
        self.asked = threading.Event()
        self.gate = threading.Event()

    def play(self, speech: Speech) -> bool:
        self.asked.set()
        assert self.gate.wait(WAIT)
        return super().play(speech)


class Rig:
    def __init__(self, tmp_path: Path, *, ready: bool = True, **kwargs: Any) -> None:
        self.paths = AppPaths.under(tmp_path)
        self.paths.ensure()
        if ready:
            for spec in CATALOG.specs:
                put_on_disk(spec, self.paths.models_dir)
        self.settings = Settings()
        self.saves = True
        self.events = Events()
        self.speaker = FakeSpeaker()
        self.voice = Voice()
        self.busy = False
        self.player: Player = kwargs.pop("player", None) or Player(self.speaker)
        self.service = VoiceService(
            paths=self.paths,
            catalog=CATALOG,
            settings=lambda: self.settings,
            change_settings=self.change,
            emit=self.events,
            busy=kwargs.pop("busy", lambda: self.busy),
            synthesizer=self.voice,
            player=self.player,
            **kwargs,
        )

    def change(self, change: Callable[[Settings], Settings]) -> bool:
        self.settings = change(self.settings)
        return self.saves

    def states(self) -> list[dict[str, Any]]:
        return [p for n, p in list(self.events.items) if n == "voice.state"]

    def wait_playing(self, voice_id: str) -> None:
        self.events.wait_for("voice.state", playing=voice_id)

    def wait_download(self, state: str) -> dict[str, Any]:
        return wait_until(
            lambda: next((s for s in self.states() if s["download"]["state"] == state), None)
        )

    def heard(self) -> list[int]:
        """The voice each stream was opened for that got to say something."""
        return [int(s.written()[0]) for s in self.speaker.streams if len(s.written())]


def wait_until(look: Callable[[], Any]) -> Any:
    deadline = time.monotonic() + WAIT
    while not (found := look()):
        assert time.monotonic() < deadline, "it never came"
        threading.Event().wait(0.002)
    return found


def wait_for_samples() -> None:
    """Until every sample's thread has ended, whether it sounded or not."""
    for thread in threading.enumerate():
        if thread.name == "voice-sample":
            thread.join(WAIT)
            assert not thread.is_alive()


class HeldEmit:
    """The window's events, where the first state sent once `hold` is set waits for `go_on`."""

    def __init__(self, events: Events) -> None:
        self.events = events
        self.hold = threading.Event()
        self.held = threading.Event()
        self.go_on = threading.Event()

    def __call__(self, name: str, payload: Any) -> None:
        if self.hold.is_set() and not self.held.is_set():
            self.held.set()
            assert self.go_on.wait(WAIT)
        self.events(name, payload)


def on_thread(run: Callable[[], object]) -> threading.Event:
    done = threading.Event()

    def work() -> None:
        run()
        done.set()

    threading.Thread(target=work, daemon=True).start()
    return done


# --- the state ---------------------------------------------------------------------------


def test_the_state_before_anything_is_downloaded(tmp_path: Path) -> None:
    assert Rig(tmp_path, ready=False).service.state() == {
        "ready": False,
        "voice": "voice-1",
        "starts_in": "general",
        "voices": [{"id": f"voice-{n}", "name": f"Voice {n}"} for n in (1, 2, 3, 4)],
        "download_mb": 103,
        "download": {"state": "idle", "done": 0, "total": 0, "reason": ""},
        "playing": "",
        "credits": [spec.attribution for spec in CATALOG.specs],
    }


def test_a_saved_voice_that_is_gone_reads_as_the_first(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.settings = Settings(talk=TalkSettings(voice="voice-99"))
    assert rig.service.state()["voice"] == "voice-1"


def test_choices_are_saved_and_unknown_ones_refused(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    assert rig.service.set_voice("voice-3") == {"ok": True}
    assert rig.service.set_starts_in("meetings") == {"ok": True}
    assert rig.settings.talk == TalkSettings(voice="voice-3", starts_in="meetings")
    last = rig.states()[-1]
    assert (last["voice"], last["starts_in"]) == ("voice-3", "meetings")
    assert rig.service.set_voice("voice-99") == {"ok": False, "reason": "unknown"}
    assert rig.service.set_starts_in("web") == {"ok": False, "reason": "unknown"}
    assert rig.settings.talk == TalkSettings(voice="voice-3", starts_in="meetings")
    rig.saves = False
    assert rig.service.set_voice("voice-2") == {"ok": False, "reason": "not_saved"}


# --- the download ------------------------------------------------------------------------


def test_a_download_fetches_all_five_and_adds_up_their_bytes(tmp_path: Path) -> None:
    got: list[str] = []
    ticks = iter(range(1000))

    def ensure(spec: ModelSpec, models_dir: Path, *, progress: Any, stop: Any) -> Path:
        got.append(spec.id)
        real = 90 * MB if spec is CATALOG.engine else 2 * MB  # not what the catalogue says
        for done in (0, real // 2, real):
            progress(done, real)
        put_on_disk(spec, models_dir)
        return spec.directory(models_dir)

    rig = Rig(tmp_path, ready=False, ensure=ensure, clock=lambda: float(next(ticks)))
    assert rig.service.download() == {"ok": True}
    wait_until(lambda: rig.states() and rig.states()[-1]["ready"])
    assert got == [spec.id for spec in CATALOG.specs]
    last = rig.states()[-1]
    assert (last["download_mb"], last["download"]["state"]) == (0, "idle")
    running = [s["download"] for s in rig.states() if s["download"]["state"] == "running"]
    assert (running[0]["done"], running[0]["total"]) == (0, 103 * MB)
    assert (running[-1]["done"], running[-1]["total"]) == (98 * MB, 98 * MB)
    done = [d["done"] for d in running]
    assert done == sorted(done)


def test_only_what_is_missing_is_fetched(tmp_path: Path) -> None:
    got: list[str] = []

    def ensure(spec: ModelSpec, models_dir: Path, **_: Any) -> Path:
        got.append(spec.id)
        put_on_disk(spec, models_dir)
        return spec.directory(models_dir)

    rig = Rig(tmp_path, ready=False, ensure=ensure)
    for spec in (CATALOG.engine, CATALOG.voices[0].clip):
        put_on_disk(spec, rig.paths.models_dir)
    assert rig.service.state()["download_mb"] == 3
    rig.service.download()
    wait_until(lambda: rig.service.state()["ready"])
    assert got == ["voice-2", "voice-3", "voice-4"]


def test_progress_is_told_at_most_five_times_a_second(tmp_path: Path) -> None:
    now = [0.0]

    def ensure(spec: ModelSpec, models_dir: Path, *, progress: Any, stop: Any) -> Path:
        if spec is CATALOG.engine:
            for step in range(100):  # one second in all
                now[0] = 100 + step / 100
                progress(step, 100)
        put_on_disk(spec, models_dir)
        return spec.directory(models_dir)

    rig = Rig(tmp_path, ready=False, ensure=ensure, clock=lambda: now[0])
    rig.service.download()
    wait_until(lambda: rig.states() and rig.states()[-1]["ready"])
    assert len(rig.states()) <= 5 + 2  # and its start and its end


def test_a_stopped_download_keeps_its_part_and_goes_on_later(tmp_path: Path) -> None:
    waiting = threading.Event()
    go_on = threading.Event()

    def ensure(spec: ModelSpec, models_dir: Path, *, progress: Any, stop: Any) -> Path:
        part = models_dir / f"{spec.id}.part"
        if not go_on.is_set():
            part.write_bytes(b"half")
            waiting.set()
            assert stop.wait(WAIT)
            raise DownloadStopped("stopped")
        put_on_disk(spec, models_dir)
        return part

    rig = Rig(tmp_path, ready=False, ensure=ensure)
    assert rig.service.stop_download() == {"ok": False}
    rig.service.download()
    assert waiting.wait(WAIT)
    assert rig.service.download() == {"ok": False, "reason": "busy"}
    assert rig.service.stop_download() == {"ok": True}
    wait_until(lambda: rig.service.state()["download"]["state"] == "idle")
    assert (rig.paths.models_dir / f"{CATALOG.engine.id}.part").read_bytes() == b"half"
    assert rig.service.state()["ready"] is False
    go_on.set()
    assert rig.service.download() == {"ok": True}
    wait_until(lambda: rig.service.state()["ready"])


@pytest.mark.parametrize(
    ("error", "reason"),
    [
        (urllib.error.URLError("no route"), "offline"),
        (TimeoutError("read"), "offline"),
        (ConnectionResetError("cut off"), "offline"),
        (ssl.SSLError("record layer failure"), "offline"),
        (DiskFull("full"), "disk"),
        (OSError(errno.ENOSPC, "full"), "disk"),
        (ModelError("failed its checksum"), "checksum"),
        (EOFError("archive cut short"), "checksum"),
        (tarfile.ReadError("not an archive"), "checksum"),
        (PermissionError("in use"), "error"),
        (FileNotFoundError("the folder went"), "error"),
        (OSError(errno.EIO, "the disk"), "error"),
        (urllib.error.HTTPError("u", 404, "gone", None, None), "error"),  # type: ignore[arg-type]
        (RuntimeError("odd"), "error"),
    ],
)
def test_a_failed_download_says_why_and_can_be_tried_again(
    tmp_path: Path, error: Exception, reason: str
) -> None:
    fail = [True]

    def ensure(spec: ModelSpec, models_dir: Path, **_: Any) -> Path:
        if fail[0]:
            raise error
        put_on_disk(spec, models_dir)
        return spec.directory(models_dir)

    rig = Rig(tmp_path, ready=False, ensure=ensure)
    rig.service.download()
    assert rig.wait_download("failed")["download"]["reason"] == reason
    fail[0] = False
    assert rig.service.download() == {"ok": True}
    wait_until(lambda: rig.service.state()["ready"])
    assert rig.service.state()["download"] == {
        "state": "idle",
        "done": 0,
        "total": 0,
        "reason": "",
    }


# --- hearing a voice ---------------------------------------------------------------------


def test_a_voice_is_heard_on_a_thread_of_its_own(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.voice.slow["voice-2"] = threading.Event()
    assert rig.service.play("voice-2") == {"ok": True}  # though it is not made yet
    assert rig.service.state()["playing"] == "voice-2"
    rig.voice.slow["voice-2"].set()
    wait_until(lambda: rig.states()[-1]["playing"] == "" and rig.heard())
    assert rig.heard() == [2]
    assert f"Hello, I'm {APP_NAME}. So, what's on your mind today?" == SAMPLE
    assert rig.voice.said == [(SAMPLE, "voice-2")]
    assert "voice.failed" not in rig.events.names()


def test_a_sample_is_made_once(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    for times in (1, 2):
        rig.service.play("voice-2")
        wait_until(lambda n=times: len(rig.heard()) == n and not rig.service.state()["playing"])
    assert len(rig.voice.said) == 1


def test_a_play_is_refused_when_it_cannot_be(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    assert rig.service.play("voice-99") == {"ok": False, "reason": "unknown"}
    rig.busy = True
    assert rig.service.play("voice-1") == {"ok": False, "reason": "recording"}
    missing = Rig(tmp_path / "new", ready=False)
    assert missing.service.play("voice-1") == {"ok": False, "reason": "not_ready"}
    assert rig.voice.said == [] and rig.states() == []


def test_only_the_last_voice_is_heard_even_while_the_first_is_made(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    first = rig.voice.slow["voice-1"] = threading.Event()
    rig.service.play("voice-1")
    assert rig.voice.making.wait(WAIT)
    rig.service.play("voice-2")
    rig.service.play("voice-3")
    first.set()
    wait_until(lambda: rig.heard() and not rig.service.state()["playing"])
    assert rig.heard() == [3]
    assert [voice for _, voice in rig.voice.said] == ["voice-1", "voice-3"]  # 2 was never made


def test_a_second_play_ends_the_one_that_sounds(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.speaker.holds_at = 1
    rig.service.play("voice-1")
    assert rig.speaker.held.wait(WAIT)
    rig.speaker.holds_at = None
    rig.service.play("voice-2")
    wait_until(lambda: len(rig.heard()) == 2 and rig.states()[-1]["playing"] == "")
    assert rig.heard() == [1, 2]


def test_stop_ends_the_sample_at_once(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.speaker.holds_at = 1
    rig.service.play("voice-1")
    assert rig.speaker.held.wait(WAIT)
    assert rig.service.stop_playing() == {"ok": True}
    assert rig.speaker.streams[0].closed and rig.service.state()["playing"] == ""
    assert rig.service.stop_playing() == {"ok": True}  # nothing to stop is fine


def test_no_speaker_and_a_broken_voice_are_told_apart(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.speaker.open_error = RuntimeError("no device")
    rig.service.play("voice-1")
    assert rig.events.wait_for("voice.failed") == {"reason": "no_speaker"}
    assert rig.service.state()["playing"] == ""
    rig.speaker.open_error = None
    rig.voice.error = RuntimeError("the worker died")
    rig.service.play("voice-2")
    assert rig.events.wait_for("voice.failed", reason="error") == {"reason": "error"}
    assert rig.service.state()["playing"] == ""
    rig.voice.error = None
    rig.service.play("voice-2")  # and it can be tried again
    wait_until(rig.heard)


def fail_while_another_thread_tells(rig: Rig) -> tuple[HeldEmit, threading.Event]:
    """Voice 1 fails while a state from before that is still being sent."""
    emit = HeldEmit(rig.events)
    rig.service._emit = emit
    made = rig.voice.slow["voice-1"] = threading.Event()
    rig.voice.error = RuntimeError("the worker died")
    rig.service.play("voice-1")
    assert rig.voice.making.wait(WAIT)
    emit.hold.set()
    told = on_thread(lambda: rig.service.set_voice("voice-3"))
    assert emit.held.wait(WAIT)
    made.set()
    wait_for_samples()
    return emit, told


def test_a_failure_is_told_after_the_state_that_ends_its_sample(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    emit, told = fail_while_another_thread_tells(rig)
    emit.go_on.set()
    assert told.wait(WAIT)
    seen = [(name, payload.get("playing")) for name, payload in rig.events.items]
    assert seen[-2:] == [("voice.state", ""), ("voice.failed", None)]
    assert rig.events.names().count("voice.failed") == 1


def test_a_failure_is_not_told_once_a_newer_voice_is_pressed(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    emit, told = fail_while_another_thread_tells(rig)
    rig.voice.error = None
    assert rig.service.play("voice-2") == {"ok": True}
    emit.go_on.set()
    assert told.wait(WAIT)
    wait_until(lambda: rig.heard() and rig.states()[-1]["playing"] == "")
    wait_for_samples()
    assert rig.heard() == [2] and "voice.failed" not in rig.events.names()


@pytest.mark.parametrize("broken", ["_emit", "_settings"])
def test_a_state_that_cannot_be_sent_does_not_stop_the_later_ones(
    tmp_path: Path, broken: str
) -> None:
    rig = Rig(tmp_path)
    works = getattr(rig.service, broken)

    def breaks(*_: Any) -> Any:
        raise RuntimeError("Voice 3")

    setattr(rig.service, broken, breaks)
    with structlog.testing.capture_logs() as logs:
        assert rig.service.set_voice("voice-3") == {"ok": True}
    assert "voice_state_not_sent" in [entry["event"] for entry in logs]
    assert "Voice 3" not in repr(logs)
    setattr(rig.service, broken, works)
    rig.service.set_voice("voice-2")
    assert [state["voice"] for state in rig.states()] == ["voice-2"]


def test_a_stop_just_before_the_player_starts_still_wins(tmp_path: Path) -> None:
    """The player forgets a stop that comes before it has begun, so the service asks again."""
    rig = Rig(tmp_path)
    for stop in ("stop_playing", "quiet"):
        player = GatedPlayer(rig.speaker)
        rig.service._player = player
        rig.speaker.holds_at = 1  # it would sound for ever
        rig.service.play("voice-1")
        assert player.asked.wait(WAIT)
        done = on_thread(getattr(rig.service, stop))
        assert not done.wait(0.05)  # the player is still about to sound
        player.gate.set()
        assert done.wait(1.5)
        assert not player.playing and all(s.closed for s in rig.speaker.streams)
        assert rig.service.state()["playing"] == ""


def test_a_second_play_just_before_the_player_starts_still_wins(tmp_path: Path) -> None:
    speaker = FakeSpeaker()
    player = GatedPlayer(speaker)
    rig = Rig(tmp_path, player=player)
    rig.speaker = speaker
    rig.service.play("voice-1")
    assert player.asked.wait(WAIT)
    rig.service.play("voice-2")
    player.gate.set()
    wait_until(lambda: rig.heard()[-1:] == [2] and rig.states()[-1]["playing"] == "")


# --- quiet for the microphone ------------------------------------------------------------


def test_while_hushed_nothing_sounds_and_nothing_starts(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    rig.speaker.holds_at = 1
    rig.service.play("voice-1")
    assert rig.speaker.held.wait(WAIT)
    with rig.service.hushed() as quiet:
        assert quiet is True
        assert not rig.player.playing and rig.speaker.streams[0].closed
        assert rig.service.play("voice-2") == {"ok": False, "reason": "recording"}
        with rig.service.hushed():
            pass
        assert rig.service.play("voice-2") == {"ok": False, "reason": "recording"}
    assert rig.service.play("voice-2") == {"ok": True}


def test_a_sample_still_being_made_is_dropped_by_a_hush(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    made = rig.voice.slow["voice-1"] = threading.Event()
    rig.service.play("voice-1")
    assert rig.voice.making.wait(WAIT)
    with rig.service.hushed():  # does not wait for the voice, which may take long
        made.set()
    rig.service.play("voice-2")
    wait_until(lambda: rig.heard() and not rig.service.state()["playing"])
    assert rig.heard() == [2]


def test_a_recording_that_starts_as_play_asks_is_not_missed(tmp_path: Path) -> None:
    """`busy` said no just before a whole hush came and went: the play must not go on."""
    rig = Rig(tmp_path)

    def busy() -> bool:
        with rig.service.hushed():
            pass
        return False

    rig.service._busy = busy
    assert rig.service.play("voice-1") == {"ok": False, "reason": "recording"}
    assert rig.voice.said == []


def test_a_player_that_never_goes_quiet_holds_nothing_up_for_long(tmp_path: Path) -> None:
    player = GatedPlayer(FakeSpeaker())
    rig = Rig(tmp_path, player=player)
    rig.service.play("voice-1")
    assert player.asked.wait(WAIT)
    before = time.monotonic()
    with structlog.testing.capture_logs() as logs, rig.service.hushed() as quiet:
        assert quiet is False
        assert 1.9 <= time.monotonic() - before < 4
    assert [entry["event"] for entry in logs] == ["voice_not_quiet"]
    player.gate.set()


def test_listing_mics_and_playing_at_once_never_locks_up_or_frees_a_stream(
    tmp_path: Path,
) -> None:
    """The real meeting service and the real player: listing frees every open stream, so none
    may be open then, and neither service may wait for the other's lock."""
    meetings, _, _, _ = make(
        tmp_path / "meetings",
        hush=lambda: rig.service.hushed(),
        mic_lister=lambda: MicList("", ()),
        device_refresher=lambda: refresh(),
    )

    def busy() -> bool:
        threading.Event().wait(0.002)  # long enough for the two to meet
        return bool(meetings.state()["state"] != "idle")

    rig = Rig(tmp_path, busy=busy)
    open_at_refresh: list[int] = []

    def refresh() -> None:
        open_at_refresh.append(sum(not s.closed for s in rig.speaker.streams))
        refresh_devices(rig.speaker)

    def list_often() -> None:
        for _ in range(100):  # each time while a sample sounds
            wait_until(lambda: any(not s.closed for s in rig.speaker.streams))
            meetings.list_mics()
        listed.set()

    def play_often() -> None:
        while not listed.wait(0.001):
            rig.service.play("voice-1")
            rig.service.play("voice-2")

    listed = threading.Event()
    rig.speaker.holds_at = 1  # a sample sounds until it is stopped
    done = [on_thread(list_often), on_thread(play_often), on_thread(play_often)]
    assert all(d.wait(30) for d in done), "locked up"
    rig.service.quiet()
    assert open_at_refresh == [0] * 100
    assert not any(s.freed or s.used_after_free for s in rig.speaker.streams)


# --- closing -----------------------------------------------------------------------------


def test_closing_during_a_sample_and_a_download_is_prompt(tmp_path: Path) -> None:
    fetching = threading.Event()
    never = threading.Event()

    def ensure(spec: ModelSpec, models_dir: Path, **_: Any) -> Path:
        fetching.set()
        never.wait(WAIT)  # a server that says nothing hears no stop
        return models_dir

    rig = Rig(tmp_path, ensure=ensure)
    rig.speaker.holds_at = 1
    rig.service.play("voice-1")
    assert rig.speaker.held.wait(WAIT)
    (CATALOG.engine.directory(rig.paths.models_dir) / MARKER).unlink()
    rig.service.download()
    assert fetching.wait(WAIT)
    before = time.monotonic()
    rig.service.shutdown()
    assert time.monotonic() - before < 2
    never.set()
    assert rig.speaker.streams[0].closed and rig.voice.stopped.is_set()
    assert rig.service.play("voice-1")["ok"] is False
    assert rig.service.download() == {"ok": False, "reason": "closing"}


def test_closing_does_not_wait_for_a_voice_being_made(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    made = rig.voice.slow["voice-1"] = threading.Event()
    held = threading.Event()
    rig.voice.stop = lambda: held.wait(WAIT) and None  # type: ignore[method-assign]
    rig.service.play("voice-1")
    assert rig.voice.making.wait(WAIT)
    before = time.monotonic()
    rig.service.shutdown()
    assert time.monotonic() - before < 2
    made.set()
    held.set()
    wait_for_samples()
    assert rig.heard() == [] and "voice.failed" not in rig.events.names()


def test_no_voice_is_made_once_closing(tmp_path: Path) -> None:
    """A sample waits for the one being made, and stopping the worker ends that one."""
    rig = Rig(tmp_path)
    made = rig.voice.slow["voice-1"] = threading.Event()
    rig.service.play("voice-1")
    assert rig.voice.making.wait(WAIT)
    rig.service.play("voice-2")
    rig.voice.stop = made.set  # type: ignore[method-assign]
    quiet = rig.service.quiet

    def late_quiet(within_s: float) -> None:
        wait_for_samples()
        quiet(within_s)

    rig.service.quiet = late_quiet  # type: ignore[method-assign, assignment]
    rig.service.shutdown()
    assert [voice for _, voice in rig.voice.said] == ["voice-1"]


def test_the_worker_is_let_go_when_idle(tmp_path: Path) -> None:
    rig = Rig(tmp_path, idle_check_s=0.005)
    assert rig.voice.idle_asked.wait(WAIT)
    rig.service.shutdown()


def test_a_talk_keeps_the_worker_loaded(tmp_path: Path) -> None:
    looked = threading.Semaphore(0)

    def talking() -> bool:
        looked.release()
        return True

    rig = Rig(tmp_path, idle_check_s=0.005, talking=talking)
    for _ in range(3):
        assert looked.acquire(timeout=WAIT)
    assert not rig.voice.idle_asked.is_set()
    rig.service.shutdown()


def test_the_log_says_nothing_of_the_voice_or_the_words(tmp_path: Path) -> None:
    rig = Rig(tmp_path)
    with structlog.testing.capture_logs() as logs:
        rig.service.set_voice("voice-3")
        rig.service.set_starts_in("meetings")
        rig.voice.error = RuntimeError(SAMPLE)
        rig.service.play("voice-3")
        rig.events.wait_for("voice.failed")
        rig.service.download()
        wait_until(lambda: rig.service.state()["download"]["state"] == "idle")
        rig.service.shutdown()
    assert logs
    for secret in ("voice-", "Voice 3", "mind", "meetings"):
        assert secret not in repr(logs)
