import json
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, closing, contextmanager
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import structlog

from evra.asr.engine import Segment
from evra.audio import devices_lock
from evra.audio.vad import SpeechSegmenter
from evra.capture.devices import MicList
from evra.capture.fake import FakeSource
from evra.capture.session import CaptureSession
from evra.capture.sources import DEVICES_BUSY_HINT, MicUnavailableError
from evra.config import LlmSettings, Settings, SetupSettings, load_settings
from evra.llm.provider import ChatMessage, ChatResult, LlmModelMissing, LlmProvider, LlmUnavailable
from evra.modelstore import ModelError
from evra.notes.title import TITLE_TIMEOUT_S, has_placeholder_title
from evra.paths import AppPaths
from evra.services import meetings
from evra.services.meetings import MeetingService
from evra.services.slot import JobSlot
from evra.store.chats import ChatStore
from evra.store.db import connect
from evra.store.meetings import MeetingStore, Utterance
from evra.store.migrate import migrate
from evra.store.notes import NoteStore
from evra.transcribe.recording import LiveRecording, RecordingResult
from tests.unit.audio.test_vad import FakeVad
from tests.unit.notes.fakes import FakeProvider, title_reply

GOOD = json.dumps(
    {"summary": [{"text": "Some words were said.", "citations": ["u:1"]}], "sections": []}
)
NO_ITEMS = json.dumps({"items": []})
NOTE = [GOOD, NO_ITEMS, NO_ITEMS, NO_ITEMS]  # the note (A1), then its three lists (A4-A6)


def note_then_title(titler: LlmProvider) -> Callable[[LlmSettings], LlmProvider]:
    """The note call gets a note; the title call, made with its own short settings, goes to
    `titler`."""
    return lambda s: titler if s.timeout_s == TITLE_TIMEOUT_S else FakeProvider(NOTE)


def wait_for_threads(name: str, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while any(t.name == name for t in threading.enumerate()):
        assert time.monotonic() < deadline, f"{name} did not finish"
        time.sleep(0.01)


def wait_for_note_jobs(timeout: float = 10.0) -> None:
    """Naming runs on the note job's thread after `note.ready`: when it ends, so has naming."""
    wait_for_threads("note-writer", timeout)


class GatedRecording:
    """A real recording whose stop (the transcript drain) first waits for `gate`, and notes
    whether it had opened by then."""

    def __init__(self, live: LiveRecording, gate: threading.Event, seen: list[bool]) -> None:
        self._live, self._gate, self._seen = live, gate, seen
        self.meeting_id: str | None = None
        self.started_at_ms: int | None = None

    def start(self) -> str:
        meeting_id = self._live.start()
        self.meeting_id, self.started_at_ms = self._live.meeting_id, self._live.started_at_ms
        return meeting_id

    def stop(self, *, state: str = "ready") -> RecordingResult:
        self._seen.append(self._gate.wait(5))
        return self._live.stop(state=state)


class NumberAsr:
    def transcribe(self, pcm: np.ndarray) -> list[Segment]:
        return [Segment(0, len(pcm) * 1000 // 16_000, "words", ())]


class FakeKit:
    def __init__(
        self,
        paths: AppPaths,
        *,
        speech: bool = True,
        mic_error: Exception | None = None,
        prepare_error: Exception | None = None,
        prepare_delay: float = 0.0,
        drain_gate: threading.Event | None = None,
    ) -> None:
        self.paths, self.speech = paths, speech
        self.drain_gate = drain_gate
        self.gate_open_at_drain: list[bool] = []
        self.mic_error, self.prepare_error, self.prepare_delay = (
            mic_error,
            prepare_error,
            prepare_delay,
        )
        self.mics: list[object] = []
        self.refreshes: list[bool] = []
        self.closed = False
        self.releases = 0

    def prepare(self) -> None:
        time.sleep(self.prepare_delay)
        if self.prepare_error is not None:
            raise self.prepare_error

    def new_recording(
        self,
        mic: int | str | None,
        *,
        title: str,
        situation: str,
        on_utterance: Callable[[Utterance], None] | None = None,
        on_level: Callable[[int, float], None] | None = None,
        refresh: bool = True,
    ) -> LiveRecording | GatedRecording:
        self.mics.append(mic)
        self.refreshes.append(refresh)
        if self.mic_error is not None:
            raise self.mic_error
        tone = (0.3 * np.sin(np.arange(16_000 * 3) / 5)).astype(np.float32)
        session = CaptureSession(
            FakeSource(tone, 16_000, name="mic"),
            FakeSource(tone, 16_000, name="out", pads_silence=True),
        )
        script = [(3_200, 9_600)] if self.speech else []
        segmenters = {
            0: SpeechSegmenter(0, FakeVad(script=script)),
            1: SpeechSegmenter(1, FakeVad(script=[])),
        }
        live = LiveRecording(
            session=session,
            segmenters=segmenters,
            asr=NumberAsr(),
            db_path=self.paths.db_path,
            title=title,
            situation=situation,
            on_utterance=on_utterance,
            on_level=on_level,
        )
        if self.drain_gate is None:
            return live
        return GatedRecording(live, self.drain_gate, self.gate_open_at_drain)

    def release_if_idle(self) -> bool:
        self.releases += 1
        return True

    def close(self) -> None:
        self.closed = True


class Events:
    def __init__(self) -> None:
        self.items: list[tuple[str, dict[str, Any]]] = []
        self._cond = threading.Condition()

    def __call__(self, name: str, payload: Mapping[str, Any]) -> bool:
        with self._cond:
            self.items.append((name, dict(payload)))
            self._cond.notify_all()
        return True

    def wait_for(self, name: str, timeout: float = 10.0, **match: Any) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        with self._cond:
            while True:
                for n, p in self.items:
                    if n == name and all(p.get(k) == v for k, v in match.items()):
                        return p
                left = deadline - time.monotonic()
                if left <= 0:
                    raise AssertionError(f"no {name} {match}; got {[n for n, _ in self.items]}")
                self._cond.wait(left)

    def names(self) -> list[str]:
        with self._cond:
            return [n for n, _ in self.items]

    def states(self) -> list[str]:
        with self._cond:
            return [p["state"] for n, p in self.items if n == "recording.state"]


class Down(FakeProvider):
    def chat_json(
        self, model: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> ChatResult:
        raise LlmUnavailable("down")


class NoModel(FakeProvider):
    def chat_json(
        self, model: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
    ) -> ChatResult:
        raise LlmModelMissing(model)


def make(
    tmp_path: Path,
    provider: Callable[[LlmSettings], LlmProvider] | None = None,
    idle_check_s: float = 60.0,
    slot: JobSlot | None = None,
    settings: Settings | None = None,
    mic_check_for: Callable[[Callable[[float], None]], Any] | None = None,
    hush: Callable[[], AbstractContextManager[bool]] | None = None,
    mic_lister: Callable[[], MicList] | None = None,
    device_refresher: Callable[[], None] | None = None,
    talk: Callable[[], Any] | None = None,
    **kit: Any,
) -> tuple[MeetingService, Events, FakeKit, AppPaths]:
    paths = AppPaths.under(tmp_path)
    paths.ensure()
    conn = connect(paths.db_path)
    migrate(conn)
    conn.close()
    events, fake_kit = Events(), FakeKit(paths, **kit)
    optional: dict[str, Any] = {
        "mic_check_for": mic_check_for,
        "hush": hush,
        "mic_lister": mic_lister,
        "device_refresher": device_refresher,
        "talk": talk,
    }
    service = MeetingService(
        paths=paths,
        settings=settings or Settings(),
        emit=events,
        kit=fake_kit,
        provider_factory=provider or (lambda settings: FakeProvider(NOTE)),
        level_interval_s=0.02,
        idle_check_s=idle_check_s,
        slot=slot,
        **{name: value for name, value in optional.items() if value is not None},
    )
    return service, events, fake_kit, paths


def _db(paths: AppPaths) -> tuple[MeetingStore, NoteStore, Callable[[], None]]:
    conn = connect(paths.db_path)
    return MeetingStore(conn), NoteStore(conn), conn.close


def test_a_full_run_streams_the_transcript_and_writes_the_note(tmp_path: Path) -> None:
    service, events, kit, paths = make(tmp_path)
    reply = service.start("")
    assert reply["ok"] is True
    mid = reply["meeting_id"]
    line = events.wait_for("transcript.utterance")
    assert (line["meeting_id"], line["speaker"], line["text"]) == (mid, "You", "words")
    assert service.stop() == {"ok": True}
    events.wait_for("note.ready", meeting_id=mid)
    events.wait_for("recording.state", state="idle")
    assert events.states() == ["loading", "recording", "stopping", "processing", "idle"]
    finished = events.wait_for("recording.finished")
    assert finished["meeting_id"] == mid and finished["utterances"] >= 1
    assert events.wait_for("promises.changed") == {}  # its action items were saved with it
    names = events.names()
    assert names.index("note.stage") < names.index("note.ready") < names.index("promises.changed")
    meetings, notes, close = _db(paths)
    try:
        assert meetings.get_meeting(mid)["state"] == "ready"
        assert notes.current_note(mid) is not None
    finally:
        close()
    assert kit.mics == [None]


def test_levels_are_pushed_only_while_recording(tmp_path: Path) -> None:
    service, events, _, _ = make(tmp_path)
    service.start("")
    deadline = time.monotonic() + 5  # capture warms up for 200 ms before frames flow
    while not any(p["you"] > 0 for n, p in list(events.items) if n == "recording.levels"):
        assert time.monotonic() < deadline, "no level above zero arrived"
        time.sleep(0.02)
    levels = [p for n, p in list(events.items) if n == "recording.levels"]
    assert all(0.0 <= p["you"] <= 1.0 and 0.0 <= p["them"] <= 1.0 for p in levels)
    service.stop()
    events.wait_for("recording.state", state="idle")
    count = events.names().count("recording.levels")
    time.sleep(0.1)
    assert events.names().count("recording.levels") == count


def test_a_missing_mic_fails_before_any_meeting_exists(tmp_path: Path) -> None:
    error = MicUnavailableError("microphone 'Headset' is not connected", "Pick it again.")
    service, events, _, paths = make(tmp_path, mic_error=error)
    assert service.start("Headset") == {
        "ok": False,
        "error": "microphone 'Headset' is not connected",
        "hint": "Pick it again.",
    }
    assert events.states() == ["loading", "idle"]
    meetings, _, close = _db(paths)
    try:
        assert meetings.latest_meeting_id() is None
    finally:
        close()


def test_a_model_that_will_not_load_is_explained(tmp_path: Path) -> None:
    service, events, _, _ = make(tmp_path, prepare_error=ModelError("checksum mismatch"))
    reply = service.start("")
    assert reply["ok"] is False and "ModelError" in reply["error"]
    assert events.states() == ["loading", "idle"]


def test_record_twice_and_stop_while_idle_are_refused(tmp_path: Path) -> None:
    service, events, _, _ = make(tmp_path)
    assert service.stop() == {"ok": False}
    assert events.states() == ["idle"]
    assert service.start("")["ok"] is True
    assert service.start("") == {"ok": False, "reason": "busy"}
    assert events.states()[-1] == "recording"
    events.wait_for("transcript.utterance")  # let one line through, so a note is written
    service.stop()
    events.wait_for("note.ready")


def test_two_record_clicks_at_once_make_one_recording(tmp_path: Path) -> None:
    service, events, kit, _ = make(tmp_path, prepare_delay=0.2)
    replies: list[dict[str, Any]] = []
    threads = [threading.Thread(target=lambda: replies.append(service.start(""))) for _ in "ab"]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(r["ok"] for r in replies) == [False, True]
    assert len(kit.mics) == 1
    events.wait_for("transcript.utterance")  # let one line through, so a note is written
    service.stop()
    events.wait_for("note.ready")


def test_a_failed_note_keeps_the_transcript_and_says_why(tmp_path: Path) -> None:
    service, events, _, paths = make(tmp_path, provider=lambda s: Down([]))
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    service.stop()
    assert events.wait_for("note.failed") == {"meeting_id": mid, "reason": "ollama_down"}
    events.wait_for("recording.state", state="idle")
    wait_for_note_jobs()
    assert "promises.changed" not in events.names()  # nothing was saved
    meetings, notes, close = _db(paths)
    try:
        assert meetings.get_meeting(mid)["state"] == "ready"
        version = meetings.current_transcript_version(mid)
        assert version is not None and meetings.utterances(version)
        assert notes.current_note(mid) is None
    finally:
        close()


def test_a_missing_model_is_named(tmp_path: Path) -> None:
    service, events, _, _ = make(tmp_path, provider=lambda s: NoModel([]))
    service.start("")
    events.wait_for("transcript.utterance")
    service.stop()
    failed = events.wait_for("note.failed")
    assert (failed["reason"], failed["model"]) == ("model_missing", "gemma4:12b")


def test_retry_writes_the_note_for_a_finished_meeting(tmp_path: Path) -> None:
    back = threading.Event()

    class ComesBack(FakeProvider):  # Ollama is down for the first note, then comes back
        def chat_json(
            self, model: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any]
        ) -> ChatResult:
            if not back.is_set():
                raise LlmUnavailable("down")
            return super().chat_json(model, messages, schema)

    service, events, _, _ = make(tmp_path, provider=lambda s: ComesBack(NOTE))
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.failed")
    events.wait_for("recording.state", state="idle")
    back.set()
    assert service.write_note(mid) == {"ok": True}
    events.wait_for("note.ready", meeting_id=mid)


def test_a_new_meeting_is_named_from_its_note_once_the_note_is_out(tmp_path: Path) -> None:
    named = FakeProvider([title_reply("Search migration status")])
    service, events, _, paths = make(tmp_path, provider=note_then_title(named))
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    service.stop()
    renamed = events.wait_for("meeting.renamed", meeting_id=mid)
    assert renamed == {"meeting_id": mid, "title": "Search migration status"}
    items = list(events.items)
    note_at = next(i for i, (n, _) in enumerate(items) if n == "note.ready")
    idle_at = max(
        i for i, (n, p) in enumerate(items) if n == "recording.state" and p["state"] == "idle"
    )
    named_at = next(i for i, (n, _) in enumerate(items) if n == "meeting.renamed")
    assert note_at < idle_at < named_at  # the note and Record never wait for the title
    meetings, _, close = _db(paths)
    try:
        assert meetings.get_meeting(mid)["title"] == "Search migration status"
    finally:
        close()


def test_a_title_that_cannot_be_written_keeps_the_placeholder(tmp_path: Path) -> None:
    service, events, _, paths = make(tmp_path, provider=note_then_title(Down([])))
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready", meeting_id=mid)
    wait_for_note_jobs()
    assert "meeting.renamed" not in events.names()
    meetings, _, close = _db(paths)
    try:
        assert has_placeholder_title(meetings.get_meeting(mid)["title"])
    finally:
        close()


def test_stop_starts_loading_the_note_model_while_the_transcript_drains(tmp_path: Path) -> None:
    asked = threading.Event()

    class Warming(FakeProvider):
        def load(self, model: str) -> None:
            super().load(model)
            asked.set()

    warming = Warming(NOTE)
    service, events, kit, _ = make(tmp_path, provider=lambda s: warming, drain_gate=asked)
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    assert service.stop() == {"ok": True}
    assert kit.gate_open_at_drain == [True]  # the load was asked for while the drain ran
    assert warming.loaded == ["gemma4:12b"]
    events.wait_for("note.ready", meeting_id=mid)


def test_stop_does_not_wait_for_the_note_model_to_load(tmp_path: Path) -> None:
    release = threading.Event()
    loaded: list[str] = []

    class SlowLoad(FakeProvider):
        def load(self, model: str) -> None:
            release.wait(5)
            loaded.append(model)

    service, events, _, _ = make(tmp_path, provider=lambda s: SlowLoad(NOTE))
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    assert service.stop() == {"ok": True}
    assert loaded == []  # Stop came back while the model was still loading
    events.wait_for("note.ready", meeting_id=mid)  # and the note did not wait for it either
    release.set()


def test_a_warm_up_that_fails_is_logged_and_the_note_still_comes(tmp_path: Path) -> None:
    class DownForLoading(FakeProvider):
        def load(self, model: str) -> None:
            raise LlmUnavailable("down")

    service, events, _, _ = make(tmp_path, provider=lambda s: DownForLoading(NOTE))
    with structlog.testing.capture_logs() as logs:
        mid = service.start("")["meeting_id"]
        events.wait_for("transcript.utterance")
        assert service.stop() == {"ok": True}
        events.wait_for("note.ready", meeting_id=mid)
        wait_for_threads("note-model-warmup")
    assert any(
        e["event"] == "note_model_not_warmed" and e["reason"] == "LlmUnavailable" for e in logs
    )


def test_no_speech_means_no_note(tmp_path: Path) -> None:
    service, events, _, _ = make(tmp_path, speech=False)
    mid = service.start("")["meeting_id"]
    time.sleep(0.3)
    service.stop()
    assert events.wait_for("note.failed") == {"meeting_id": mid, "reason": "no_transcript"}


@pytest.mark.parametrize("profile", ["later", "transcripts"])
def test_with_no_ai_model_set_up_a_recording_keeps_its_transcript_and_gets_no_note(
    tmp_path: Path, profile: str
) -> None:
    asked: list[str] = []  # every provider Evra makes: the warm-up's and the note's

    def provider(settings: LlmSettings) -> LlmProvider:
        asked.append(settings.model)
        return FakeProvider(NOTE)

    setup = SetupSettings(done=True, profile=profile)
    service, events, _, paths = make(tmp_path, provider=provider, settings=Settings(setup=setup))
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    assert service.stop() == {"ok": True}
    events.wait_for("recording.state", state="idle")
    assert events.states() == ["loading", "recording", "stopping", "idle"]
    assert "note.stage" not in events.names() and "note.failed" not in events.names()
    assert service.write_note(mid) == {"ok": False}  # the Write note button is hidden too
    meetings, notes, close = _db(paths)
    try:
        assert meetings.get_meeting(mid)["state"] == "ready"
        assert notes.current_note(mid) is None
    finally:
        close()
    assert asked == []


def test_closing_the_window_while_recording_saves_the_meeting(tmp_path: Path) -> None:
    service, events, kit, paths = make(tmp_path)
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    service.shutdown()
    assert kit.closed
    assert "note.stage" not in events.names()
    assert service.start("") == {"ok": False, "reason": "closing"}
    meetings, _, close = _db(paths)
    try:
        assert meetings.get_meeting(mid)["state"] == "ready"
        version = meetings.current_transcript_version(mid)
        assert version is not None and meetings.utterances(version)
    finally:
        close()


def test_closing_while_loading_starts_nothing(tmp_path: Path) -> None:
    service, _, kit, paths = make(tmp_path, prepare_delay=0.3)
    replies: list[dict[str, Any]] = []
    thread = threading.Thread(target=lambda: replies.append(service.start("")))
    thread.start()
    time.sleep(0.1)
    service.shutdown()
    thread.join()
    assert replies == [{"ok": False, "reason": "closing"}]
    assert kit.mics == []
    meetings, _, close = _db(paths)
    try:
        assert meetings.latest_meeting_id() is None
    finally:
        close()


def test_the_chosen_mic_is_remembered(tmp_path: Path) -> None:
    service, events, kit, paths = make(tmp_path)
    service.start("Headset (realme Buds Air7)")
    assert kit.mics == ["Headset (realme Buds Air7)"]
    assert service.mic_name == "Headset (realme Buds Air7)"
    assert load_settings(paths.settings_file).mic_name == "Headset (realme Buds Air7)"
    events.wait_for("transcript.utterance")  # let one line through, so a note is written
    service.stop()
    events.wait_for("note.ready")


def test_the_mic_list_is_refreshed_only_while_nothing_records(tmp_path: Path) -> None:
    refreshed: list[bool] = []
    service, events, _, _ = make(tmp_path)
    service._refresh_devices = lambda: refreshed.append(True)  # type: ignore[method-assign]
    service._list_mics = lambda: MicList("Array", ("Array", "Headset"))  # type: ignore[method-assign]
    assert service.list_mics() == MicList("Array", ("Array", "Headset"))
    assert refreshed == [True]
    service.start("")
    service.list_mics()  # an open stream must never be cut by re-enumerating devices
    assert refreshed == [True]
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready")


def test_an_unexpected_start_error_returns_to_idle(tmp_path: Path) -> None:
    service, events, kit, _ = make(tmp_path, mic_error=RuntimeError("onnxruntime failed"))
    assert service.start("") == {
        "ok": False,
        "error": "Could not start recording (RuntimeError).",
        "hint": "",
    }
    assert events.states() == ["loading", "idle"]
    kit.mic_error = None
    assert service.start("")["ok"] is True  # not stuck in "loading"
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready")


def test_choosing_a_mic_keeps_settings_edited_while_the_app_runs(tmp_path: Path) -> None:
    from evra.config import save_settings

    service, events, _, paths = make(tmp_path)
    save_settings(paths.settings_file, Settings(llm=LlmSettings(model="qwen3.5:9b")))
    service.start("Headset (realme Buds Air7)")
    saved = load_settings(paths.settings_file)
    assert (saved.mic_name, saved.llm.model) == ("Headset (realme Buds Air7)", "qwen3.5:9b")
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready")


def test_theme_and_note_model_are_saved_without_losing_other_settings(tmp_path: Path) -> None:
    from evra.config import save_settings

    service, _, _, paths = make(tmp_path)
    save_settings(paths.settings_file, Settings(mic_name="Headset (realme Buds Air7)"))
    assert service.set_theme("dark") is True
    assert service.set_note_model("qwen3.5:9b") is True
    saved = load_settings(paths.settings_file)
    assert (saved.theme, saved.llm.model, saved.mic_name) == (
        "dark",
        "qwen3.5:9b",
        "Headset (realme Buds Air7)",
    )
    assert service.settings == saved


def test_the_next_note_is_written_by_the_chosen_model(tmp_path: Path) -> None:
    used: list[str] = []

    def provider(settings: LlmSettings) -> LlmProvider:
        used.append(settings.model)
        return FakeProvider(NOTE)

    service, events, _, _ = make(tmp_path, provider=provider)
    service.set_note_model("qwen3.5:9b")
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready", meeting_id=mid)
    wait_for_note_jobs()
    wait_for_threads("note-model-warmup")
    assert used == ["qwen3.5:9b"] * 3  # the warm-up at Stop, the note, then its title


def test_note_models_are_the_ones_installed_in_ollama(tmp_path: Path) -> None:
    timeouts: list[float] = []

    def provider(settings: LlmSettings) -> LlmProvider:
        timeouts.append(settings.timeout_s)
        return FakeProvider([])

    service, *_ = make(tmp_path, provider=provider)
    assert service.note_models() == {"ok": True, "models": ["fake:1b"]}
    assert timeouts and timeouts[0] <= 5  # a settings list never waits minutes for Ollama


def test_a_quiet_ollama_gives_no_note_models(tmp_path: Path) -> None:
    class Quiet(FakeProvider):
        def installed_models(self) -> list[str]:
            raise LlmUnavailable("down")

    service, *_ = make(tmp_path, provider=lambda settings: Quiet([]))
    assert service.note_models() == {"ok": False, "models": []}


@pytest.mark.parametrize(
    ("search_model", "listed_as"),
    [
        ("qwen3-embedding:0.6b", "qwen3-embedding:0.6b"),
        ("nomic-embed-text", "nomic-embed-text:latest"),  # an untagged name is listed as :latest
    ],
)
def test_the_search_model_is_never_offered_as_a_note_model(
    tmp_path: Path, search_model: str, listed_as: str
) -> None:
    """Setup puts the search model in the same Ollama, but it only embeds: chosen as the note
    model, every note after it would fail."""

    class Installed(FakeProvider):
        def installed_models(self) -> list[str]:
            return sorted(["gemma4:12b", listed_as])

    settings = Settings(llm=LlmSettings(embedding_model=search_model))
    service, *_ = make(tmp_path, provider=lambda s: Installed([]), settings=settings)
    assert service.note_models() == {"ok": True, "models": ["gemma4:12b"]}


def test_speech_recognition_is_unloaded_only_while_idle(tmp_path: Path) -> None:
    service, events, kit, _ = make(tmp_path, idle_check_s=0.03)
    time.sleep(0.2)
    assert kit.releases > 0  # idle: the worker may go after its idle timeout (BUILD.md §4.2)
    service.start("")
    events.wait_for("transcript.utterance")
    during = kit.releases
    time.sleep(0.2)
    assert kit.releases == during  # never while recording
    service.stop()
    events.wait_for("note.ready")
    service.shutdown()
    after = kit.releases
    time.sleep(0.15)
    assert kit.releases == after  # and never after the window closed


# --- the welcome card's mic check --------------------------------------------------------------


class FakeMicCheck:
    def __init__(self, on_level: Callable[[float], None], error: Exception | None = None) -> None:
        self.on_level, self.error = on_level, error
        self.running = False
        self.started: list[str] = []
        self.stops = 0

    def start(self, mic_name: str) -> None:
        if self.error is not None:
            raise self.error
        self.started.append(mic_name)
        self.running = True

    def stop(self) -> None:
        self.stops += 1
        self.running = False


def make_checked(
    tmp_path: Path, error: Exception | None = None
) -> tuple[MeetingService, Events, FakeMicCheck, AppPaths]:
    checks: list[FakeMicCheck] = []

    def check_for(on_level: Callable[[float], None]) -> FakeMicCheck:
        checks.append(FakeMicCheck(on_level, error))
        return checks[-1]

    service, events, _, paths = make(tmp_path, mic_check_for=check_for)
    return service, events, checks[0], paths


def test_a_mic_check_sends_only_how_loud_it_is(tmp_path: Path) -> None:
    service, events, check, _ = make_checked(tmp_path)
    assert service.check_mic("Headset (realme Buds Air7)") == {"ok": True}
    assert check.started == ["Headset (realme Buds Air7)"]
    check.on_level(0.51234)
    assert events.wait_for("mic.level") == {"level": 0.512}
    assert service.stop_mic_check() == {"ok": True}
    assert check.running is False


def test_a_mic_that_cannot_open_says_why_and_what_to_do(tmp_path: Path) -> None:
    from evra.capture.sources import MIC_PRIVACY_HINT

    error = MicUnavailableError("could not open microphone 'Headset'", MIC_PRIVACY_HINT)
    service, _, _, _ = make_checked(tmp_path, error)
    assert service.check_mic("Headset") == {
        "ok": False,
        "reason": "mic",
        "error": "could not open microphone 'Headset'",
        "hint": MIC_PRIVACY_HINT,
    }


def test_no_mic_check_while_recording(tmp_path: Path) -> None:
    service, events, check, _ = make_checked(tmp_path)
    service.start("")
    assert service.check_mic("") == {"ok": False, "reason": "busy"}
    assert check.started == []
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready")


def test_a_record_lets_go_of_the_checked_mic_first(tmp_path: Path) -> None:
    service, events, check, _ = make_checked(tmp_path)
    service.check_mic("")
    assert service.start("")["ok"] is True
    assert check.running is False
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready")


def test_the_devices_are_not_listed_again_while_a_mic_is_checked(tmp_path: Path) -> None:
    """Listing again closes every open stream, the check's too."""
    refreshed: list[bool] = []
    service, _, _, _ = make_checked(tmp_path)
    service._refresh_devices = lambda: refreshed.append(True)  # type: ignore[method-assign]
    service._list_mics = lambda: MicList("Array", ("Array",))  # type: ignore[method-assign]
    service.check_mic("")
    service.list_mics()
    assert refreshed == []
    service.stop_mic_check()
    service.list_mics()
    assert refreshed == [True]


def test_the_devices_are_not_listed_again_while_a_checked_mic_opens(tmp_path: Path) -> None:
    """The check counts from before its microphone opens, not from when it is open."""
    service, _, check, _ = make_checked(tmp_path)
    opening, refreshed, listed = (threading.Event() for _ in range(3))
    under_it: list[bool] = []

    def open_slowly(mic_name: str) -> None:
        opening.set()
        under_it.append(refreshed.wait(0.2))
        check.running = True

    def list_them() -> None:
        service.list_mics()
        listed.set()

    check.start = open_slowly  # type: ignore[method-assign]
    service._refresh_devices = refreshed.set  # type: ignore[method-assign]
    service._list_mics = lambda: MicList("Array", ("Array",))  # type: ignore[method-assign]
    checking = threading.Thread(target=service.check_mic, args=("",), daemon=True)
    checking.start()
    assert opening.wait(10)
    threading.Thread(target=list_them, daemon=True).start()
    checking.join(10)
    assert listed.wait(10), "locked up"
    assert under_it == [False]
    assert not refreshed.is_set()


@pytest.mark.parametrize("ended_by", ["owner", "record"])
def test_the_devices_are_not_listed_again_while_a_checked_mic_closes(
    tmp_path: Path, ended_by: str
) -> None:
    service, _, check, _ = make_checked(tmp_path)
    closing, refreshed = threading.Event(), threading.Event()
    under_it: list[bool] = []

    def close_slowly() -> None:
        check.running = False
        if not under_it:
            closing.set()
            under_it.append(refreshed.wait(0.2))

    service._refresh_devices = refreshed.set  # type: ignore[method-assign]
    service._list_mics = lambda: MicList("Array", ("Array",))  # type: ignore[method-assign]
    if ended_by == "record":  # it starts while the check's microphone opens
        opened = check.start

        def open_during_record(mic_name: str) -> None:
            opened(mic_name)
            service._state = "loading"

        check.start = open_during_record  # type: ignore[method-assign]
    check.stop = close_slowly  # type: ignore[method-assign]

    def check_and_end() -> None:
        service.check_mic("")
        if ended_by == "owner":
            service.stop_mic_check()

    ending = threading.Thread(target=check_and_end, daemon=True)
    ending.start()
    assert closing.wait(10)
    service._state = "idle"  # that recording failed at once
    service.list_mics()
    ending.join(10)
    assert under_it == [False]


def _hold_devices(held: threading.Event, let_go: threading.Event) -> None:
    with devices_lock.SOUND_DEVICES:
        held.set()
        let_go.wait(10)


def test_mics_never_listed_are_asked_for_once_more(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An empty list would read as a PC without a microphone."""
    monkeypatch.setattr(meetings, "LIST_WAIT_S", 0.05)
    found = MicList("Array", ("Array",))
    held, let_go = threading.Event(), threading.Event()
    holder = threading.Thread(target=_hold_devices, args=(held, let_go), daemon=True)
    service, *_ = make(tmp_path, mic_lister=lambda: found, device_refresher=lambda: None)
    warned: list[str] = []

    def busy(event: str, **_: object) -> None:  # the first try has failed: the device is free
        if event == "mics_not_listed":
            warned.append(event)
            let_go.set()
            holder.join(10)

    monkeypatch.setattr(meetings.log, "warning", busy, raising=False)
    holder.start()
    assert held.wait(10)
    assert service.list_mics() == found
    assert warned == ["mics_not_listed"]


def test_a_busy_sound_device_keeps_no_one_waiting_for_the_mic_list(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(meetings, "LIST_WAIT_S", 0.3)
    listed: list[bool] = []

    def lister() -> MicList:
        listed.append(True)
        return MicList("Array", ("Array",))

    service, *_ = make(tmp_path, mic_lister=lister, device_refresher=lambda: None)
    assert service.list_mics() == MicList("Array", ("Array",))
    held, let_go = threading.Event(), threading.Event()
    threading.Thread(target=_hold_devices, args=(held, let_go), daemon=True).start()
    assert held.wait(10)
    answers: list[MicList] = []
    listing = threading.Thread(target=lambda: answers.append(service.list_mics()), daemon=True)
    listing.start()
    began = time.monotonic()
    listing.join(0.1)
    assert service.state()["state"] == "idle"
    assert time.monotonic() - began < 0.25  # the state is told while the list still waits
    listing.join(5)
    assert answers == [MicList("Array", ("Array",))]  # as it was
    assert listed == [True]
    let_go.set()


def test_a_record_gives_up_on_a_checked_mic_that_does_not_close(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(devices_lock, "RECORD_WAIT_S", 0.1)
    service, _, check, _ = make_checked(tmp_path)
    service.check_mic("")
    closed = threading.Event()
    check.stop = lambda: closed.wait(10) and None  # type: ignore[method-assign]
    assert service.start("") == {
        "ok": False,
        "error": "Windows is still busy with another sound device.",
        "hint": DEVICES_BUSY_HINT,
    }
    assert service.state()["state"] == "idle"
    closed.set()


def test_a_check_that_waited_while_a_record_started_opens_no_mic(tmp_path: Path) -> None:
    """The recording lists the devices again, which would free the check's stream."""
    waiting, go_on = threading.Event(), threading.Event()

    @contextmanager
    def hush() -> Iterator[bool]:
        if threading.current_thread().name == "checking":
            waiting.set()
            assert go_on.wait(10)
        yield True

    checks: list[FakeMicCheck] = []

    def check_for(on_level: Callable[[float], None]) -> FakeMicCheck:
        checks.append(FakeMicCheck(on_level))
        return checks[-1]

    service, events, _, _ = make(tmp_path, mic_check_for=check_for, hush=hush)
    replies: list[dict[str, Any]] = []
    checking = threading.Thread(
        target=lambda: replies.append(service.check_mic("")), name="checking", daemon=True
    )
    checking.start()
    assert waiting.wait(10)
    assert service.start("")["ok"] is True
    go_on.set()
    checking.join(10)
    assert replies == [{"ok": False, "reason": "busy"}]
    assert checks[0].started == []
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready")


def test_closing_ends_the_mic_check(tmp_path: Path) -> None:
    service, _, check, _ = make_checked(tmp_path)
    service.check_mic("")
    service.shutdown()
    assert check.running is False
    assert service.check_mic("") == {"ok": False, "reason": "closing"}


def test_the_owner_name_and_the_mic_are_saved_without_losing_other_settings(
    tmp_path: Path,
) -> None:
    from evra.config import save_settings

    service, _, _, paths = make(tmp_path)
    save_settings(paths.settings_file, Settings(theme="dark"))
    assert service.set_owner_name("Sam Rivera") is True
    assert service.choose_mic("Headset (realme Buds Air7)") is True
    saved = load_settings(paths.settings_file)
    assert (saved.owner_name, saved.mic_name, saved.theme) == (
        "Sam Rivera",
        "Headset (realme Buds Air7)",
        "dark",
    )
    assert service.mic_name == "Headset (realme Buds Air7)"


def test_web_answers_are_saved_without_losing_other_settings(tmp_path: Path) -> None:
    from evra.config import save_settings

    service, _, _, paths = make(tmp_path)
    save_settings(paths.settings_file, Settings(theme="dark"))
    assert service.set_web_answers(True) is True
    assert service.settings.web_answers is True
    saved = load_settings(paths.settings_file)
    assert (saved.web_answers, saved.theme) == (True, "dark")


class Hush:
    """Notes what the meeting service does while Evra's voice is held quiet."""

    def __init__(self, quiet: bool = True) -> None:
        self.quiet = quiet
        self.on = False
        self.times = 0

    @contextmanager
    def __call__(self) -> Iterator[bool]:
        self.times += 1
        self.on = True
        yield self.quiet
        self.on = False


def test_the_voice_is_held_quiet_while_devices_are_listed_again(tmp_path: Path) -> None:
    hush, seen = Hush(), []
    service, _, _, _ = make(
        tmp_path,
        hush=hush,
        mic_lister=lambda: MicList("", ()),
        device_refresher=lambda: seen.append(hush.on),
    )
    service.list_mics()
    assert (seen, hush.on) == ([True], False)


def test_devices_are_not_listed_again_under_a_voice_that_still_sounds(tmp_path: Path) -> None:
    """That frees the stream it plays on. A list a little old will do, and a recording goes on."""
    refreshed: list[bool] = []
    service, events, _, _ = make(
        tmp_path,
        hush=Hush(quiet=False),
        mic_lister=lambda: MicList("Array", ("Array",)),
        device_refresher=lambda: refreshed.append(True),
    )
    with structlog.testing.capture_logs() as logs:
        assert service.list_mics() == MicList("Array", ("Array",))
    assert refreshed == []
    assert [(e["event"], e["log_level"]) for e in logs] == [("devices_not_refreshed", "warning")]
    assert service.start("")["ok"] is True
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready")


@pytest.mark.parametrize("quiet", [True, False])
def test_a_recording_lists_devices_again_only_when_the_voice_is_quiet(
    tmp_path: Path, quiet: bool
) -> None:
    """Listing again frees the stream a voice still sounds on. The recording starts anyway."""
    service, events, kit, _ = make(tmp_path, hush=Hush(quiet=quiet))
    with structlog.testing.capture_logs() as logs:
        assert service.start("")["ok"] is True
    assert kit.refreshes == [quiet]
    skipped = [(e["error"], e["log_level"]) for e in logs if e["event"] == "devices_not_refreshed"]
    assert skipped == ([] if quiet else [("voice_not_quiet", "warning")])
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready")


def test_the_voice_is_not_held_quiet_while_speech_recognition_loads(tmp_path: Path) -> None:
    hush, seen = Hush(), []
    service, events, kit, _ = make(tmp_path, hush=hush)
    kit.prepare = lambda: seen.append(hush.on)  # type: ignore[method-assign]
    assert service.start("")["ok"] is True
    assert (seen, hush.times) == ([False], 1)
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready")


def test_the_voice_is_held_quiet_while_the_mic_check_opens(tmp_path: Path) -> None:
    hush, seen = Hush(), []

    class Check(FakeMicCheck):
        def start(self, mic_name: str) -> None:
            seen.append((hush.on, service.checking_mic))
            super().start(mic_name)

    service, _, _, _ = make(tmp_path, hush=hush, mic_check_for=Check)
    assert service.check_mic("") == {"ok": True}
    assert (seen, hush.on, service.checking_mic) == ([(True, False)], False, True)
    service.stop_mic_check()
    assert service.checking_mic is False


def test_a_recording_holds_the_voice_quiet_until_it_says_loading(tmp_path: Path) -> None:
    at_start: list[str] = []
    at_end: list[str] = []

    @contextmanager
    def hush() -> Iterator[bool]:
        at_start.append(service.state()["state"])  # and the service's lock is free
        yield True
        at_end.append(service.state()["state"])

    service, events, _, _ = make(tmp_path, hush=hush)
    assert service.start("")["ok"] is True
    assert (at_start, at_end) == (["idle"], ["loading"])
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready")


def test_the_note_of_a_chat_is_written_in_its_meeting(tmp_path: Path) -> None:
    service, events, _, paths = make(tmp_path, provider=lambda s: FakeProvider(NOTE))
    with closing(connect(paths.db_path)) as conn:
        chats = ChatStore(conn)
        talked, typed = (chats.create(mode="general", title=t).id for t in ("The launch", "Typed"))
        chats.add(
            talked,
            role="user",
            mode="general",
            state="sent",
            text="Some words were said.",
            spoken_ms=900,
        )
        chats.add(typed, role="user", mode="general", state="sent", text="Some words were said.")
    assert service.write_chat_note(typed) == {"ok": False}
    assert service.write_chat_note("gone") == {"ok": False}
    reply = service.write_chat_note(talked)
    assert reply["ok"] is True
    assert service.write_chat_note(talked) == {"ok": False}  # one note at a time
    events.wait_for("note.ready", meeting_id=reply["meeting_id"])
    events.wait_for("recording.state", state="idle")
    assert service.write_chat_note(talked)["meeting_id"] == reply["meeting_id"]
    events.wait_for("recording.state", state="idle")
