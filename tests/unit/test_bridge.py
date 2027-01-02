import json
import sqlite3
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
import structlog

from evra.bridge.api import BridgeApi
from evra.bridge.events import EventBus, build_emit_script
from evra.capture.devices import MicList
from evra.config import LlmSettings, ReminderSettings, Settings
from evra.notes.extract import CheckedItem
from evra.notes.validate import CheckedNote
from evra.store.db import connect
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.store.notes import NoteStore
from evra.ui.titlebar import TitleBar


class FakeWindow:
    def __init__(self) -> None:
        self.scripts: list[str] = []

    def run_js(self, script: str) -> Any:
        self.scripts.append(script)
        return None


class StubControl:
    mic_name = "Headset (realme Buds Air7)"

    def __init__(self) -> None:
        self.calls: list[tuple[str, object]] = []
        self.web_answers = False
        self.reminders = ReminderSettings()

    def start(self, mic_name: str) -> dict[str, Any]:
        self.calls.append(("start", mic_name))
        return {"ok": True, "meeting_id": "m"}

    def stop(self) -> dict[str, Any]:
        self.calls.append(("stop", None))
        return {"ok": True}

    def write_note(self, meeting_id: str) -> dict[str, Any]:
        self.calls.append(("write_note", meeting_id))
        return {"ok": True}

    def state(self) -> dict[str, Any]:
        return {"state": "idle"}

    @property
    def settings(self) -> Settings:
        return Settings(web_answers=self.web_answers, reminders=self.reminders)

    def change_settings(self, change: Callable[[Settings], Settings]) -> bool:
        self.reminders = change(self.settings).reminders
        return True

    def set_web_answers(self, on: bool) -> bool:
        self.calls.append(("set_web_answers", on))
        self.web_answers = on
        return True

    def set_theme(self, theme: str) -> bool:
        self.calls.append(("set_theme", theme))
        return True

    def set_note_model(self, model: str) -> bool:
        self.calls.append(("set_note_model", model))
        return True

    def note_models(self) -> dict[str, Any]:
        return {"ok": True, "models": ["gemma4:12b", "qwen3.5:9b"]}

    def set_owner_name(self, name: str) -> bool:
        self.calls.append(("set_owner_name", name))
        return True

    def choose_mic(self, mic_name: str) -> bool:
        self.calls.append(("choose_mic", mic_name))
        return True

    def check_mic(self, mic_name: str) -> dict[str, Any]:
        self.calls.append(("check_mic", mic_name))
        return {"ok": True}

    def stop_mic_check(self) -> dict[str, Any]:
        self.calls.append(("stop_mic_check", None))
        return {"ok": True}


def _api(tmp_path: Path, bus: EventBus | None = None, **kwargs: Any) -> tuple[BridgeApi, Path]:
    db = tmp_path / "evra.db"
    conn = connect(db)
    migrate(conn)
    conn.close()
    api = BridgeApi(
        app_name="Evra",
        version="0.1.0",
        bus=bus or EventBus(),
        control=kwargs.pop("control", StubControl()),
        db_path=db,
        **kwargs,
    )
    return api, db


def _meeting(db: Path, title: str = "Weekly 1:1") -> str:
    conn: sqlite3.Connection = connect(db)
    try:
        return MeetingStore(conn).create_meeting(
            title=title, mode="one_on_one", situation="call_headphones", template="one_on_one"
        )
    finally:
        conn.close()


def _payload_from(script: str) -> Any:
    prefix = 'window.__evraEmit && window.__evraEmit("app.hello", '
    assert script.startswith(prefix) and script.endswith(");")
    return json.loads(script[len(prefix) : -2])


def test_api_surface_is_only_the_intended_methods(tmp_path: Path) -> None:
    api = _api(tmp_path)[0]
    public = sorted(n for n in dir(api) if not n.startswith("_"))
    assert public == [
        "add_documents",
        "app_info",
        "ask_assistant",
        "ask_meeting",
        "assistant_starters",
        "check_mic",
        "check_setup",
        "choose",
        "choose_mic",
        "continue_chat",
        "delete_chat",
        "download_voices",
        "get_meeting",
        "get_settings",
        "guess_owner_name",
        "list_chats",
        "list_documents",
        "list_meetings",
        "list_mics",
        "list_note_models",
        "list_people",
        "list_promises",
        "open_chat",
        "open_data_folder",
        "open_document",
        "open_link",
        "open_mic_settings",
        "ping",
        "play_voice",
        "prepare_ask",
        "prepare_assistant",
        "recording_state",
        "regenerate",
        "remind_of_task",
        "remove_document",
        "remove_person",
        "rename_chat",
        "rename_meeting",
        "rename_person",
        "request_hello",
        "save_notes",
        "set_in_tray",
        "set_item_status",
        "set_meeting_person",
        "set_note_model",
        "set_owner_name",
        "set_reminder_time",
        "set_talk_starts_in",
        "set_theme",
        "set_title_bar",
        "set_voice",
        "set_web_answers",
        "set_with_windows",
        "setup_state",
        "skip_setup",
        "start_ollama",
        "start_recording",
        "start_setup",
        "stop_mic_check",
        "stop_recording",
        "stop_reply",
        "stop_setup",
        "stop_voice",
        "stop_voice_download",
        "talk_end",
        "talk_mode",
        "talk_say",
        "talk_skip",
        "talk_start",
        "talk_state",
        "undo_task",
        "voice_state",
        "write_chat_note",
        "write_note",
    ]


def test_ping_and_app_info(tmp_path: Path) -> None:
    api = _api(tmp_path)[0]
    assert api.ping("hello") == {"reply": "pong: hello"}
    assert api.app_info() == {"name": "Evra", "version": "0.1.0"}


def test_request_hello_pushes_event_to_window(tmp_path: Path) -> None:
    bus = EventBus()
    window = FakeWindow()
    bus.attach(window)
    _api(tmp_path, bus=bus)[0].request_hello()
    [script] = window.scripts
    assert _payload_from(script) == {"message": "Python is connected"}


def test_emit_without_window_returns_false() -> None:
    assert EventBus().emit("app.hello", {"a": 1}) is False


@pytest.mark.parametrize(
    "payload",
    [
        {"text": 'she said "stop"'},
        {"text": "line one\nline two\r\n\ttab"},
        {"text": "</script><script>alert(1)</script>"},
        {"text": "தமிழ் हिन्दी 中文 🎙️", "sep": "\u2028\u2029"},
        {"nested": {"list": [1, 2.5, None, True]}},
    ],
)
def test_emit_script_round_trips_awkward_payloads(payload: dict[str, Any]) -> None:
    script = build_emit_script("app.hello", payload)
    assert script.isascii()
    assert _payload_from(script) == payload


@pytest.mark.parametrize("name", ["", "App.Hello", "a b", "x" * 65, "1abc", "a;alert(1)"])
def test_invalid_event_names_rejected(name: str) -> None:
    with pytest.raises(ValueError):
        build_emit_script(name, {})


def test_meetings_are_listed_and_opened_as_json(tmp_path: Path) -> None:
    api, db = _api(tmp_path)
    mid = _meeting(db)
    [summary] = api.list_meetings()
    assert (summary["id"], summary["title"], summary["has_note"]) == (mid, "Weekly 1:1", False)
    detail = api.get_meeting(mid)
    assert detail is not None and detail["meeting"]["id"] == mid
    json.dumps(detail)
    assert api.get_meeting("nope") is None
    assert api.get_meeting(42) is None  # type: ignore[arg-type]


def test_mics_include_the_remembered_choice(tmp_path: Path) -> None:
    api, _ = _api(tmp_path, mic_lister=lambda: MicList("Headset", ("Headset", "Array")))
    assert api.list_mics() == {
        "default": "Headset",
        "mics": ["Headset", "Array"],
        "chosen": "Headset (realme Buds Air7)",
    }


def test_mics_that_cannot_be_listed_fall_back_to_the_default(tmp_path: Path) -> None:
    def broken() -> MicList:
        raise OSError("PortAudio not initialised")

    api, _ = _api(tmp_path, mic_lister=broken)
    assert api.list_mics() == {"default": "", "mics": [], "chosen": "Headset (realme Buds Air7)"}


def test_rename_tidies_the_title_and_refuses_bad_input(tmp_path: Path) -> None:
    api, db = _api(tmp_path)
    mid = _meeting(db)
    assert api.rename_meeting(mid, "  Sync   with Priya ") == {"ok": True}
    assert api.list_meetings()[0]["title"] == "Sync with Priya"
    assert api.rename_meeting(mid, "   ") == {"ok": False}
    assert api.rename_meeting(mid, 5) == {"ok": False}  # type: ignore[arg-type]
    assert api.rename_meeting("nope", "x") == {"ok": False}


def test_an_item_is_ticked_and_bad_input_is_refused(tmp_path: Path) -> None:
    api, db = _api(tmp_path)
    mid = _meeting(db)
    conn = connect(db)
    try:
        vid = MeetingStore(conn).create_transcript_version(mid, kind="live", model="fake")
        generation = NoteStore(conn).save_generation(
            meeting_id=mid,
            transcript_version_id=vid,
            note=CheckedNote((), (), 0, 0, {}),
            provider="fake",
            model="fake:1b",
            prompt_version="a0-v1+a4-v1",
            template="one_on_one",
            tokens_in=1,
            tokens_out=1,
            items=[CheckedItem("action_item", "Send the quote", ("u1",), "You", None, 0.9)],
        )
        [item] = ItemStore(conn).for_generation(generation)
    finally:
        conn.close()
    assert api.set_item_status(item.id, "done") == {"ok": True}
    for item_id, status in [(item.id, "finished"), ("nope", "open"), (5, "done"), (item.id, None)]:
        assert api.set_item_status(item_id, status) == {"ok": False}  # type: ignore[arg-type]
    conn = connect(db)
    try:
        assert ItemStore(conn).for_generation(generation)[0].status == "done"
    finally:
        conn.close()


NOTE_LINE = {
    "id": "l1",
    "text": "Budget approved",
    "captured_at": 1_790_600_005_000,
    "pasted": False,
}


def test_save_notes_refuses_bad_shapes(tmp_path: Path) -> None:
    api, db = _api(tmp_path)
    mid = _meeting(db)
    refused_lists: list[Any] = [None, "l1", {"lines": [NOTE_LINE]}, (NOTE_LINE,)]
    refused_entries: list[Any] = [
        "Budget approved",
        5,
        None,
        NOTE_LINE | {"id": 5},
        NOTE_LINE | {"text": None},
        NOTE_LINE | {"captured_at": "now"},
        NOTE_LINE | {"captured_at": 1.5},
        NOTE_LINE | {"captured_at": True},
        NOTE_LINE | {"pasted": "yes"},
        NOTE_LINE | {"pasted": 1},
        {k: v for k, v in NOTE_LINE.items() if k != "pasted"},
        NOTE_LINE | {"id": "has space"},  # the store's own rules
        NOTE_LINE | {"text": "x" * 4_001},
    ]
    with structlog.testing.capture_logs() as logs:
        for lines in refused_lists:
            assert api.save_notes(mid, lines) == {"ok": False}
        for entry in refused_entries:
            assert api.save_notes(mid, [entry]) == {"ok": False}
        assert api.save_notes(5, [NOTE_LINE]) == {"ok": False}  # type: ignore[arg-type]
        assert api.save_notes("nope", [NOTE_LINE]) == {"ok": False}
    assert "budget" not in json.dumps(logs).lower()  # a note line is content (RB37)
    detail = api.get_meeting(mid)
    assert detail is not None and detail["notes"] == []  # nothing refused was saved


def test_notes_are_saved_and_come_back_with_the_meeting(tmp_path: Path) -> None:
    api, db = _api(tmp_path)
    mid = _meeting(db)
    untimed = NOTE_LINE | {"id": "l2", "text": "Ask about Dana", "captured_at": None}
    with structlog.testing.capture_logs() as logs:
        assert api.save_notes(mid, [NOTE_LINE, untimed]) == {"ok": True}
    assert "budget" not in json.dumps(logs).lower()  # never the lines themselves (RB43)
    detail = api.get_meeting(mid)
    assert detail is not None
    assert [(n["id"], n["text"], n["pasted"]) for n in detail["notes"]] == [
        ("l1", "Budget approved", False),
        ("l2", "Ask about Dana", False),
    ]
    assert api.save_notes(mid, []) == {"ok": True}  # every line deleted
    again = api.get_meeting(mid)
    assert again is not None and again["notes"] == []


def test_recording_calls_go_to_the_service_and_bad_input_is_refused(tmp_path: Path) -> None:
    control = StubControl()
    api, _ = _api(tmp_path, control=control)
    assert api.start_recording("Headset") == {"ok": True, "meeting_id": "m"}
    assert api.start_recording(None) == {"ok": False, "reason": "invalid"}  # type: ignore[arg-type]
    assert api.stop_recording() == {"ok": True}
    assert api.write_note("m") == {"ok": True}
    assert api.write_note(["m"]) == {"ok": False}  # type: ignore[arg-type]
    assert api.recording_state() == {"state": "idle"}
    assert control.calls == [("start", "Headset"), ("stop", None), ("write_note", "m")]


def test_events_after_the_window_is_gone_are_dropped(tmp_path: Path) -> None:
    class ClosedWindow:
        def run_js(self, script: str) -> Any:
            raise RuntimeError("window destroyed")

    bus = EventBus()
    bus.attach(ClosedWindow())
    assert bus.emit("recording.state", {"state": "idle"}) is False
    window = FakeWindow()
    bus.attach(window)
    bus.detach()
    assert bus.emit("recording.state", {"state": "idle"}) is False
    assert window.scripts == []


def test_event_text_cannot_close_the_script() -> None:
    script = build_emit_script("transcript.utterance", {"text": "</script><b>x</b>"})
    assert "</script>" not in script


def test_settings_show_the_theme_note_model_folder_and_version(tmp_path: Path) -> None:
    api, db = _api(tmp_path)
    assert api.get_settings() == {
        "theme": "light",
        "note_model": "gemma4:12b",
        "default_note_model": "gemma4:12b",
        "embedding_model": "qwen3-embedding:0.6b",
        "engine": "external",
        "setup_profile": "",
        "owner_name": "",
        "web_answers": False,
        "remind_at": "09:00",
        "in_tray": True,
        "with_windows": False,
        "data_dir": str(db.parent),
        "version": "0.1.0",
        "ollama_app": False,
    }


class StubOllama:
    """The owner's Ollama, as the engine starts it."""

    def __init__(self, installed: bool, result: str) -> None:
        self.installed = installed
        self.result = result
        self.starts: list[LlmSettings] = []

    def can_start_owner(self, settings: LlmSettings) -> bool:
        return self.installed and settings.engine == "external"

    def start_owner(self, settings: LlmSettings) -> str:
        self.starts.append(settings)
        return self.result


def test_the_owners_ollama_can_be_started_from_the_window(tmp_path: Path) -> None:
    ollama = StubOllama(installed=True, result="started")
    api, _ = _api(tmp_path, ollama=ollama)
    assert api.get_settings()["ollama_app"] is True
    assert api.start_ollama() == {"ok": True, "result": "started"}
    assert len(ollama.starts) == 1


def test_an_ollama_that_did_not_start_says_why(tmp_path: Path) -> None:
    api, _ = _api(tmp_path, ollama=StubOllama(installed=True, result="no_answer"))
    assert api.start_ollama() == {"ok": False, "result": "no_answer"}
    api, _ = _api(tmp_path / "none")
    assert api.start_ollama() == {"ok": False, "result": "not_installed"}


def test_the_owner_name_is_kept_tidy_and_never_logged(tmp_path: Path) -> None:
    control = StubControl()
    api, _ = _api(tmp_path, control=control)
    with structlog.testing.capture_logs() as logs:
        assert api.set_owner_name("  Sam   Rivera ") == {"ok": True, "name": "Sam Rivera"}
        assert api.set_owner_name("Sam\nRivera") == {"ok": True, "name": "Sam Rivera"}
        assert api.set_owner_name("") == {"ok": True, "name": ""}
    assert control.calls == [
        ("set_owner_name", "Sam Rivera"),
        ("set_owner_name", "Sam Rivera"),
        ("set_owner_name", ""),
    ]
    assert "Sam" not in json.dumps(logs, default=str)
    assert [entry.get("named") for entry in logs] == [True, True, False]


@pytest.mark.parametrize("name", [None, 7, "x" * 41, "Sam\x07", "Sam\x00"])
def test_a_name_that_cannot_be_kept_is_refused(tmp_path: Path, name: Any) -> None:
    control = StubControl()
    api, _ = _api(tmp_path, control=control)
    assert api.set_owner_name(name) == {"ok": False}
    assert control.calls == []


def test_the_name_windows_has_is_offered_tidied(tmp_path: Path) -> None:
    api, _ = _api(tmp_path, name_guesser=lambda: "  Sam   Rivera ")
    assert api.guess_owner_name() == {"name": "Sam Rivera"}


def _failing(error: Exception) -> Callable[[], str]:
    def guesser() -> str:
        raise error

    return guesser


@pytest.mark.parametrize(
    "guesser",
    [
        lambda: "",  # a local account with no full name
        lambda: "sam@outlook.com",  # an account's email is not a name
        lambda: "PC\\sam",  # nor is a login with its domain
        lambda: "x" * 41,  # longer than a name Evra keeps
        _failing(OSError("sam")),
    ],
)
def test_no_name_is_offered_unless_windows_has_a_real_one(
    tmp_path: Path, guesser: Callable[[], str]
) -> None:
    api, _ = _api(tmp_path, name_guesser=guesser)
    with structlog.testing.capture_logs() as logs:
        assert api.guess_owner_name() == {"name": ""}
    assert "sam" not in json.dumps(logs, default=str).lower()


def test_asking_windows_for_the_name_never_fails() -> None:
    from evra.bridge.api import windows_display_name

    assert isinstance(windows_display_name(), str)


def test_windows_display_name_is_empty_off_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    from evra.bridge.api import windows_display_name

    monkeypatch.setattr(sys, "platform", "linux")
    assert windows_display_name() == ""


def test_the_mic_check_and_the_mic_choice_go_to_the_meeting_service(tmp_path: Path) -> None:
    control = StubControl()
    api, _ = _api(tmp_path, control=control)
    assert api.check_mic("Headset (realme Buds Air7)") == {"ok": True}
    assert api.stop_mic_check() == {"ok": True}
    assert api.choose_mic("Headset (realme Buds Air7)") == {"ok": True}
    assert api.check_mic(3) == {"ok": False, "reason": "invalid"}  # type: ignore[arg-type]
    assert api.check_mic("m" * 201) == {"ok": False, "reason": "invalid"}
    assert api.choose_mic(None) == {"ok": False}  # type: ignore[arg-type]
    assert control.calls == [
        ("check_mic", "Headset (realme Buds Air7)"),
        ("stop_mic_check", None),
        ("choose_mic", "Headset (realme Buds Air7)"),
    ]


def test_set_web_answers_saves_and_reports(tmp_path: Path) -> None:
    control = StubControl()
    api, _ = _api(tmp_path, control=control)
    assert api.get_settings()["web_answers"] is False
    assert api.set_web_answers(True) == {"ok": True}
    assert api.get_settings()["web_answers"] is True
    assert api.set_web_answers("on") == {"ok": False}  # type: ignore[arg-type]
    assert api.set_web_answers(1) == {"ok": False}  # type: ignore[arg-type]
    assert control.calls == [("set_web_answers", True)]


def test_the_theme_is_light_dark_or_match_windows(tmp_path: Path) -> None:
    control = StubControl()
    api, _ = _api(tmp_path, control=control)
    assert api.set_theme("dark") == {"ok": True}
    assert api.set_theme("system") == {"ok": True}
    assert api.set_theme("sepia") == {"ok": False}
    assert api.set_theme(1) == {"ok": False}  # type: ignore[arg-type]
    assert control.calls == [("set_theme", "dark"), ("set_theme", "system")]


def test_note_model_names_are_checked_before_they_are_saved(tmp_path: Path) -> None:
    control = StubControl()
    api, _ = _api(tmp_path, control=control)
    assert api.set_note_model("qwen3.5:9b") == {"ok": True}
    assert api.set_note_model("hf.co/someone/model:Q4_K_M") == {"ok": True}
    for bad in ["", " gemma", "x" * 201, "rm -rf /", "a\nb", 5]:
        assert api.set_note_model(bad) == {"ok": False}  # type: ignore[arg-type]
    assert control.calls == [
        ("set_note_model", "qwen3.5:9b"),
        ("set_note_model", "hf.co/someone/model:Q4_K_M"),
    ]


def test_note_models_come_from_ollama_through_the_service(tmp_path: Path) -> None:
    api, _ = _api(tmp_path)
    assert api.list_note_models() == {"ok": True, "models": ["gemma4:12b", "qwen3.5:9b"]}


def test_the_data_folder_opens_where_the_meetings_are(tmp_path: Path) -> None:
    opened: list[Path] = []
    api, db = _api(tmp_path, folder_opener=opened.append)
    assert api.open_data_folder() == {"ok": True}
    assert opened == [db.parent]


def test_a_data_folder_that_cannot_open_says_so(tmp_path: Path) -> None:
    def refuse(path: Path) -> None:
        raise OSError("no explorer")

    api, _ = _api(tmp_path, folder_opener=refuse)
    assert api.open_data_folder() == {"ok": False}


def test_set_note_model_refuses_cloud(tmp_path: Path) -> None:
    control = StubControl()
    api, _ = _api(tmp_path, control=control)
    assert api.set_note_model("gemma4:cloud") == {"ok": False}
    assert api.set_note_model("gemma4:31b-cloud") == {"ok": False}
    assert control.calls == []


class StubAsker:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def ask(self, meeting_id: object, question: object) -> dict[str, Any]:
        self.calls.append(("ask", (meeting_id, question)))
        return {"ok": True, "question": {"id": "q"}}

    def prepare(self, meeting_id: object) -> dict[str, Any]:
        self.calls.append(("prepare", (meeting_id,)))
        return {"ok": True}


def test_ask_meeting_passes_through(tmp_path: Path) -> None:
    asker = StubAsker()
    api = _api(tmp_path, asker=asker)[0]
    assert api.ask_meeting("m1", "When?") == {"ok": True, "question": {"id": "q"}}
    assert api.prepare_ask("m1") == {"ok": True}
    assert asker.calls == [("ask", ("m1", "When?")), ("prepare", ("m1",))]


def test_prepare_ask_refuses_non_strings(tmp_path: Path) -> None:
    asker = StubAsker()
    api = _api(tmp_path, asker=asker)[0]
    assert api.prepare_ask(5) == {"ok": False}  # type: ignore[arg-type]
    assert api.ask_meeting(5, "q") == {"ok": False, "reason": "invalid"}  # type: ignore[arg-type]
    assert api.ask_meeting("m", None) == {"ok": False, "reason": "invalid"}  # type: ignore[arg-type]
    assert asker.calls == []


class StubAssistant:
    """Records each call the bridge makes on it, by name, and answers with that name."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[object, ...]]] = []

    def __getattr__(self, name: str) -> Callable[..., Any]:
        def call(*args: object) -> Any:
            self.calls.append((name, args))
            return [{"id": "c1"}] if name == "list_chats" else {"ok": True, "call": name}

        return call


# the bridge's call, its arguments, and the service's call they become
PASSED: list[tuple[str, tuple[object, ...], str]] = [
    ("open_chat", ("c1",), "open_chat"),
    ("assistant_starters", (), "starters"),
    ("ask_assistant", (None, "meetings", "Overdue?", True, "overdue", "p1"), "ask"),
    ("ask_assistant", ("c1", "general", "Hi?", False, None, None), "ask"),
    ("stop_reply", ("m1",), "stop"),
    ("regenerate", ("m1", "shorter"), "regenerate"),
    ("choose", ("m1", "chip", 0, "Only overdue"), "choose"),
    ("rename_chat", ("c1", "Budget"), "rename"),
    ("delete_chat", ("c1",), "delete"),
    ("continue_chat", ("c1",), "continue_chat"),
    ("prepare_assistant", ("general",), "prepare"),
]
INVALID = {"ok": False, "reason": "invalid"}
WRONG_TYPES: list[tuple[str, tuple[object, ...], object]] = [
    ("open_chat", (5,), None),
    ("ask_assistant", (5, "general", "Hi?", True, None, None), INVALID),
    ("ask_assistant", (None, 5, "Hi?", True, None, None), INVALID),
    ("ask_assistant", (None, "general", None, True, None, None), INVALID),
    ("ask_assistant", (None, "general", "Hi?", "yes", None, None), INVALID),
    ("ask_assistant", (None, "general", "Hi?", True, 5, None), INVALID),
    ("ask_assistant", (None, "general", "Hi?", True, None, ["p1"]), INVALID),
    ("stop_reply", (5,), INVALID),
    ("regenerate", (5, "again"), INVALID),
    ("regenerate", ("m1", None), INVALID),
    ("choose", (5, "chip", 0, "Only overdue"), INVALID),
    ("choose", ("m1", 5, 0, "Only overdue"), INVALID),
    ("choose", ("m1", "chip", "0", "Only overdue"), INVALID),
    ("choose", ("m1", "chip", True, "Only overdue"), INVALID),
    ("choose", ("m1", "chip", 0, None), INVALID),
    ("rename_chat", (5, "Budget"), INVALID),
    ("rename_chat", ("c1", 5), INVALID),
    ("delete_chat", (None,), INVALID),
    ("continue_chat", (["c1"],), INVALID),
    ("prepare_assistant", (5,), {"ok": False}),
]


def test_assistant_calls_pass_through(tmp_path: Path) -> None:
    assistant = StubAssistant()
    api = _api(tmp_path, assistant=assistant)[0]
    assert api.list_chats() == [{"id": "c1"}]
    for name, args, call in PASSED:
        assert getattr(api, name)(*args) == {"ok": True, "call": call}, name
    assert assistant.calls == [("list_chats", ())] + [(c, a) for _, a, c in PASSED]


def test_bridge_refuses_wrong_types(tmp_path: Path) -> None:
    assistant = StubAssistant()
    api = _api(tmp_path, assistant=assistant)[0]
    for name, args, refused in WRONG_TYPES:
        assert getattr(api, name)(*args) == refused, (name, args)
    assert assistant.calls == []  # refused before the service is asked
    alone = _api(tmp_path / "alone")[0]  # no assistant: nothing to list, open or start
    assert (alone.list_chats(), alone.open_chat("c1")) == ([], None)
    assert not any(alone.assistant_starters().values())
    for name, args, _ in PASSED[2:]:
        assert getattr(alone, name)(*args) in (INVALID, {"ok": False}), name


def test_person_page_and_write_brief_are_gone(tmp_path: Path) -> None:
    api = _api(tmp_path)[0]
    assert not hasattr(api, "person_page") and not hasattr(api, "write_brief")
    with pytest.raises(TypeError):
        _api(tmp_path / "people", people=object())  # no people service to hand it


class StubSetup:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def state(self) -> dict[str, Any]:
        return {"done": False, "profile": "", "run": {"state": "idle"}, "check": None}

    def check(self) -> dict[str, Any]:
        self.calls.append(("check",))
        return {"recommended": "best", "options": []}

    def start(self, profile_id: str) -> dict[str, Any]:
        self.calls.append(("start", profile_id))
        return {"ok": True}

    def stop(self) -> dict[str, Any]:
        self.calls.append(("stop",))
        return {"ok": True}

    def skip(self) -> dict[str, Any]:
        self.calls.append(("skip",))
        return {"ok": True}


def test_setup_calls_go_to_the_setup_service(tmp_path: Path) -> None:
    setup = StubSetup()
    api, _ = _api(tmp_path, setup=setup)
    assert api.setup_state()["done"] is False
    assert api.check_setup() == {"ok": True, "recommended": "best", "options": []}
    assert api.start_setup("light") == {"ok": True}
    assert api.stop_setup() == {"ok": True}
    assert api.skip_setup() == {"ok": True}
    assert setup.calls == [("check",), ("start", "light"), ("stop",), ("skip",)]


@pytest.mark.parametrize("profile", [None, 3, "", "Best", "best; rm", "a" * 40, "../x"])
def test_a_setup_choice_of_the_wrong_shape_is_refused(tmp_path: Path, profile: Any) -> None:
    setup = StubSetup()
    api, _ = _api(tmp_path, setup=setup)
    assert api.start_setup(profile) == {"ok": False, "reason": "invalid"}
    assert setup.calls == []


def test_without_a_setup_service_the_app_counts_as_set_up(tmp_path: Path) -> None:
    api, _ = _api(tmp_path)
    assert api.setup_state()["done"] is True
    assert api.check_setup() == {"ok": False}
    assert api.start_setup("best") == {"ok": False, "reason": "invalid"}
    assert api.stop_setup() == {"ok": False} and api.skip_setup() == {"ok": False}


def test_a_blocked_microphone_opens_windows_microphone_settings(tmp_path: Path) -> None:
    opened: list[str] = []
    api, _ = _api(tmp_path, settings_opener=opened.append)
    assert api.open_mic_settings() == {"ok": True}
    assert opened == ["ms-settings:privacy-microphone"]

    def refuse(page: str) -> None:
        raise OSError("no shell")

    api, _ = _api(tmp_path / "b", settings_opener=refuse)
    assert api.open_mic_settings() == {"ok": False}


def test_open_link_opens_only_web_links(tmp_path: Path) -> None:
    opened: list[str] = []
    api, _ = _api(tmp_path, open_url=opened.append)
    assert api.open_link("https://en.wikipedia.org/wiki/Okapi") == {"ok": True}
    assert opened == ["https://en.wikipedia.org/wiki/Okapi"]
    opened.clear()
    for bad in (
        "file:///C:/Windows",
        "javascript:alert(1)",
        "ms-settings:",
        "https://",
        "https://a.b/ x",
        "https://a.b/\x00x",
        "https://a.b/\nx",
        "https://a.b/\u00a0x",
        "https://a.b/\u2003x",
        "https://evil.com\\@good.com",
        "https://a.b/\\x",
        42,
    ):
        assert api.open_link(bad) == {"ok": False}  # type: ignore[arg-type]
    assert opened == []
    assert api.open_link("https://user@host.com/x") == {"ok": True}


def test_a_link_that_cannot_open_says_so(tmp_path: Path) -> None:
    def refuse(url: str) -> None:
        raise OSError("no browser")

    api, _ = _api(tmp_path, open_url=refuse)
    assert api.open_link("https://a.b/c") == {"ok": False}


def test_the_page_colours_the_windows_title_bar(tmp_path: Path) -> None:
    calls: list[tuple[int, int, int]] = []
    bar = TitleBar(
        set_attribute=lambda hwnd, attribute, value: calls.append((hwnd, attribute, value)) or 0
    )
    bar.attach(9)
    api, _ = _api(tmp_path, title_bar=bar)
    assert api.set_title_bar(True) == {"ok": True}
    assert len(calls) == 3  # caption, text and border
    assert api.set_title_bar("dark") == {"ok": False}  # not a boolean
    assert len(calls) == 3


class StubVoices:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def state(self) -> dict[str, Any]:
        return {"ready": True}

    def _did(self, *call: str) -> dict[str, Any]:
        self.calls.append(call)
        return {"ok": True}

    def download(self) -> dict[str, Any]:
        return self._did("download")

    def stop_download(self) -> dict[str, Any]:
        return self._did("stop_download")

    def play(self, voice_id: str) -> dict[str, Any]:
        return self._did("play", voice_id)

    def stop_playing(self) -> dict[str, Any]:
        return self._did("stop_playing")

    def set_voice(self, voice_id: str) -> dict[str, Any]:
        return self._did("set_voice", voice_id)

    def set_starts_in(self, where: str) -> dict[str, Any]:
        return self._did("set_starts_in", where)


def test_voice_calls_go_to_the_voice_service_and_bad_input_is_refused(tmp_path: Path) -> None:
    voices = StubVoices()
    api, _ = _api(tmp_path, voices=voices)
    assert api.voice_state() == {"ready": True}
    assert api.download_voices() == {"ok": True}
    assert api.stop_voice_download() == {"ok": True}
    assert api.play_voice("voice-2") == {"ok": True}
    assert api.stop_voice() == {"ok": True}
    assert api.set_voice("voice-3") == {"ok": True}
    assert api.set_talk_starts_in("meetings") == {"ok": True}
    for call in (api.play_voice, api.set_voice, api.set_talk_starts_in):
        for bad in (None, 3, ["voice-1"], True):
            assert call(bad) == {"ok": False, "reason": "invalid"}  # type: ignore[arg-type]
    assert voices.calls == [
        ("download",),
        ("stop_download",),
        ("play", "voice-2"),
        ("stop_playing",),
        ("set_voice", "voice-3"),
        ("set_starts_in", "meetings"),
    ]


class StubTalk:
    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []

    def _did(self, *call: object) -> dict[str, Any]:
        self.calls.append(call)
        return {"ok": True}

    def start(
        self, chat_id: object, save: object, mic_name: str, mode: object = None
    ) -> dict[str, Any]:
        return self._did("start", chat_id, save, mic_name, mode)

    def set_mode(self, mode: object) -> dict[str, Any]:
        return self._did("mode", mode)

    def say(self, text: object) -> dict[str, Any]:
        return self._did("say", text)

    def skip(self) -> dict[str, Any]:
        return self._did("skip")

    def end(self) -> dict[str, Any]:
        return self._did("end")

    def state(self) -> dict[str, Any]:
        return {"state": "ended"}


def test_talk_calls_go_to_the_talk_service_and_bad_input_is_refused(tmp_path: Path) -> None:
    talk = StubTalk()
    api, _ = _api(tmp_path, talk=talk)
    assert api.talk_start(None) == api.talk_start("c1", False, "meetings") == {"ok": True}
    assert api.talk_mode("general") == {"ok": True}
    assert api.talk_say("Hi") == api.talk_skip() == api.talk_end() == {"ok": True}
    assert api.talk_state() == {"state": "ended"}
    invalid = {"ok": False, "reason": "invalid"}
    assert api.talk_start(3) == api.talk_start(None, "yes") == invalid  # type: ignore[arg-type]
    assert api.talk_say(None) == invalid  # type: ignore[arg-type]
    mic = StubControl().mic_name
    assert talk.calls == [
        ("start", None, True, mic, None),
        ("start", "c1", False, mic, "meetings"),
        ("mode", "general"),
        ("say", "Hi"),
        ("skip",),
        ("end",),
    ]


def test_without_a_talk_service_talk_calls_are_refused(tmp_path: Path) -> None:
    api, _ = _api(tmp_path)
    refused = {"ok": False, "reason": "invalid"}
    assert api.talk_start(None) == api.talk_say("Hi") == api.talk_skip() == refused
    assert api.talk_end() == refused
    assert api.talk_state() is None


def test_without_a_voice_service_voice_calls_are_refused(tmp_path: Path) -> None:
    api, _ = _api(tmp_path)
    assert api.voice_state() is None
    refused = {"ok": False, "reason": "invalid"}
    assert api.download_voices() == api.stop_voice_download() == api.stop_voice() == refused
    assert api.play_voice("voice-1") == api.set_voice("voice-1") == refused
    assert api.set_talk_starts_in("general") == refused
