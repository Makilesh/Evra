from pathlib import Path

import pytest

from evra.app import build_app, run_app
from evra.bridge.api import BridgeApi
from evra.bridge.events import EventBus
from evra.paths import AppPaths
from evra.store.db import connect
from evra.store.migrate import current_version
from evra.ui.titlebar import TitleBar


def test_build_app_creates_dirs_logs_and_migrated_db(tmp_path: Path) -> None:
    paths = AppPaths.under(tmp_path)
    app = build_app(paths, debug=False)
    assert paths.db_path.exists()
    conn = connect(paths.db_path)
    assert current_version(conn) == 10
    conn.close()
    assert (paths.log_dir / "evra.log").exists()
    assert app.api.app_info()["name"] == "Evra"


def test_run_app_without_built_ui_exits_2_with_hint(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = run_app(
        dev=False, debug=False, paths=AppPaths.under(tmp_path), web_dir=tmp_path / "missing"
    )
    assert code == 2
    assert "npm --prefix frontend run build" in capsys.readouterr().err


def test_run_app_opens_window_with_file_url(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html></html>", encoding="utf-8")
    calls: list[tuple[str, Path]] = []

    def fake_opener(
        *,
        url: str,
        api: BridgeApi,
        bus: EventBus,
        debug: bool,
        storage_dir: Path,
        theme: str,
        title_bar: object = None,
        tray: object = None,
    ) -> None:
        calls.append((url, storage_dir))
        assert isinstance(title_bar, TitleBar)  # the page colours the window's title bar

    paths = AppPaths.under(tmp_path / "home")
    code = run_app(dev=False, debug=False, paths=paths, web_dir=web, opener=fake_opener)
    assert code == 0
    [(url, storage_dir)] = calls
    assert url.startswith("file:///")
    assert storage_dir == paths.data_dir / "webview"


def test_the_window_opens_in_the_saved_theme(tmp_path: Path) -> None:
    from evra.config import Settings, save_settings

    themes: list[str] = []

    def fake_opener(
        *,
        url: str,
        api: BridgeApi,
        bus: EventBus,
        debug: bool,
        storage_dir: Path,
        theme: str,
        title_bar: object = None,
        tray: object = None,
    ) -> None:
        themes.append(theme)

    paths = AppPaths.under(tmp_path / "home")
    save_settings(paths.settings_file, Settings(theme="dark"))
    code = run_app(
        dev=False, debug=False, paths=paths, web_dir=_built_ui(tmp_path), opener=fake_opener
    )
    assert (code, themes) == (0, ["dark"])


def _built_ui(tmp_path: Path) -> Path:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<html></html>", encoding="utf-8")
    return web


def test_window_failure_is_logged_and_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken_opener(
        *,
        url: str,
        api: BridgeApi,
        bus: EventBus,
        debug: bool,
        storage_dir: Path,
        theme: str,
        title_bar: object = None,
        tray: object = None,
    ) -> None:
        raise RuntimeError("webview2 missing")

    paths = AppPaths.under(tmp_path / "home")
    code = run_app(
        dev=False, debug=False, paths=paths, web_dir=_built_ui(tmp_path), opener=broken_opener
    )
    assert code == 1
    err = capsys.readouterr().err
    assert "RuntimeError" in err and str(paths.log_dir / "evra.log") in err
    assert "Traceback" not in err
    log_text = (paths.log_dir / "evra.log").read_text(encoding="utf-8")
    assert '"exc_type": "RuntimeError"' in log_text
    assert "app_failed" in log_text


def test_startup_failure_in_database_is_logged_and_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    paths = AppPaths.under(tmp_path / "home")
    paths.db_path.mkdir(parents=True)  # a folder where the database file should be
    code = run_app(dev=False, debug=False, paths=paths, web_dir=_built_ui(tmp_path))
    assert code == 1
    assert "could not start" in capsys.readouterr().err
    assert "app_failed" in (paths.log_dir / "evra.log").read_text(encoding="utf-8")


def test_build_app_recovers_meetings_left_mid_way(tmp_path: Path) -> None:
    from evra.store.meetings import MeetingStore
    from evra.store.migrate import migrate

    paths = AppPaths.under(tmp_path)
    paths.ensure()
    conn = connect(paths.db_path)
    migrate(conn)
    mid = MeetingStore(conn).create_meeting(
        title="t", mode="one_on_one", situation="call_headphones", template="one_on_one"
    )
    conn.close()
    build_app(paths, debug=False)
    conn = connect(paths.db_path)
    try:
        assert MeetingStore(conn).get_meeting(mid)["state"] == "failed"
    finally:
        conn.close()


def test_closing_the_window_shuts_the_meeting_service_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evra.services.meetings import MeetingService

    closed: list[bool] = []
    monkeypatch.setattr(MeetingService, "shutdown", lambda self: closed.append(True))

    def fake_opener(
        *,
        url: str,
        api: BridgeApi,
        bus: EventBus,
        debug: bool,
        storage_dir: Path,
        theme: str,
        title_bar: object = None,
        tray: object = None,
    ) -> None:
        return None

    paths = AppPaths.under(tmp_path / "home")
    assert (
        run_app(
            dev=False, debug=False, paths=paths, web_dir=_built_ui(tmp_path), opener=fake_opener
        )
        == 0
    )
    assert closed == [True]


def test_recover_runs_at_start(tmp_path: Path) -> None:
    """Evra closed mid-answer: at the next start a question on the Ask tab, and an assistant
    answer still asking or streaming, are failed / interrupted, never answering forever."""
    from evra.store.chats import ChatStore
    from evra.store.meetings import MeetingStore
    from evra.store.migrate import migrate
    from evra.store.questions import QuestionStore

    paths = AppPaths.under(tmp_path)
    paths.ensure()
    conn = connect(paths.db_path)
    migrate(conn)
    mid = MeetingStore(conn).create_meeting(
        title="t", mode="one_on_one", situation="call_headphones", template="one_on_one"
    )
    qid = QuestionStore(conn).add(mid, "When?").id
    chats = ChatStore(conn)
    chat = chats.create(mode="general", title="Hi?")
    asking = chats.add(chat.id, role="assistant", mode="general", state="asking").id
    streaming = chats.add(chat.id, role="assistant", mode="general", state="streaming").id
    answered = chats.add(chat.id, role="assistant", mode="general", state="answered").id
    conn.close()
    build_app(paths, debug=False)
    conn = connect(paths.db_path)
    stored = QuestionStore(conn).get(qid)
    messages = {m.id: (m.state, m.reason) for m in ChatStore(conn).messages(chat.id)}
    conn.close()
    assert (stored.state, stored.reason) == ("failed", "interrupted")
    assert messages == {
        asking: ("failed", "interrupted"),
        streaming: ("failed", "interrupted"),
        answered: ("answered", None),
    }


def test_the_assistant_and_asking_share_one_job_at_a_time(tmp_path: Path) -> None:
    """The window's assistant calls reach the assistant service, which takes the same slot as
    asking: once the app is closing, a question there is refused like one on the Ask tab."""
    app = build_app(AppPaths.under(tmp_path), debug=False)
    assert app.api.ask_assistant(None, "general", "   ", True, None, None) == {
        "ok": False,
        "reason": "invalid",
    }
    assert app.api.list_chats() == [] and app.api.open_chat("nobody") is None
    app.asker.shutdown()
    assert app.api.ask_assistant(None, "general", "Hi?", True, None, None) == {
        "ok": False,
        "reason": "busy",
    }
    assert app.api.prepare_assistant("general") == {"ok": False}


def test_the_assistant_waits_for_a_recording_as_a_question_does(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RC9: one recording rule for both: while a recording stops, both are refused."""
    app = build_app(AppPaths.under(tmp_path), debug=False)
    monkeypatch.setattr(app.service, "state", lambda: {"state": "stopping"})
    refused = {"ok": False, "reason": "recording"}
    assert app.api.ask_assistant(None, "general", "Hi?", True, None, None) == refused
    assert app.api.ask_meeting("m", "When?") == refused


def test_asking_and_the_assistant_wait_for_a_note_job(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """RC11: one note-job check from app.py for both: while a note is written, both wait."""
    app = build_app(AppPaths.under(tmp_path), debug=False)
    monkeypatch.setattr(app.service, "state", lambda: {"state": "processing"})
    refused = {"ok": False, "reason": "note"}
    assert app.api.ask_assistant(None, "general", "Hi?", True, None, None) == refused
    assert app.api.ask_meeting("m", "When?") == refused


def test_one_slot_for_asking_the_assistant_and_the_note_job(tmp_path: Path) -> None:
    """app.py hands one slot to all three, so a note job waits for the question or the reply
    that holds it (DECISIONS "A note job waits for a question or a brief")."""
    app = build_app(AppPaths.under(tmp_path), debug=False)
    assert app.service._slot is app.asker._slot is app.assistant._slot


def test_closing_the_window_shuts_the_assistant_down(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evra.services.assistant import AssistantService

    closed: list[bool] = []
    monkeypatch.setattr(AssistantService, "shutdown", lambda self: closed.append(True))

    def fake_opener(
        *,
        url: str,
        api: BridgeApi,
        bus: EventBus,
        debug: bool,
        storage_dir: Path,
        theme: str,
        title_bar: object = None,
        tray: object = None,
    ) -> None:
        return None

    paths = AppPaths.under(tmp_path / "home")
    code = run_app(
        dev=False, debug=False, paths=paths, web_dir=_built_ui(tmp_path), opener=fake_opener
    )
    assert (code, closed) == (0, [True])


def test_web_sources_reach_the_assistant_only_while_web_answers_is_on(tmp_path: Path) -> None:
    from evra.config import Settings
    from evra.web.gather import WebSources

    app = build_app(AppPaths.under(tmp_path), debug=False)
    web = app.assistant._web
    assert web() is None  # off by default
    app.service._settings = Settings(web_answers=True)
    assert isinstance(web(), WebSources)
    app.service._settings = Settings(web_answers=False)
    assert web() is None


def test_documents_left_reading_are_requeued_before_the_reader_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reader never picks up a document a closed app left Reading before `recover()` has put
    it back to Waiting; and My meetings searches the service's own index."""
    from evra.services.documents import DocumentService

    order: list[str] = []
    monkeypatch.setattr(DocumentService, "recover", lambda self: order.append("recover"))
    monkeypatch.setattr(DocumentService, "start", lambda self: order.append("start"))
    app = build_app(AppPaths.under(tmp_path), debug=False)
    assert order == ["recover", "start"]
    assert not app.documents.reader.is_alive()  # built without starting it
    assert app.assistant._documents() is app.documents.index


def test_closing_the_window_stops_the_document_reader_before_the_meetings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evra.services.documents import DocumentService
    from evra.services.meetings import MeetingService

    closed: list[str] = []
    real = DocumentService.shutdown

    def shutdown(self: DocumentService) -> None:
        closed.append("documents")
        real(self)

    monkeypatch.setattr(DocumentService, "shutdown", shutdown)
    monkeypatch.setattr(MeetingService, "shutdown", lambda self: closed.append("meetings"))

    def fake_opener(
        *,
        url: str,
        api: BridgeApi,
        bus: EventBus,
        debug: bool,
        storage_dir: Path,
        theme: str,
        title_bar: object = None,
        tray: object = None,
    ) -> None:
        return None

    paths = AppPaths.under(tmp_path / "home")
    code = run_app(
        dev=False, debug=False, paths=paths, web_dir=_built_ui(tmp_path), opener=fake_opener
    )
    assert (code, closed) == (0, ["documents", "meetings"])


def test_the_voices_reach_the_window_and_wait_for_the_microphone(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Built without starting the voice worker or a sound; a recording or a mic check refuses a
    sample, and choices are saved with the other settings."""
    from evra.config import load_settings
    from evra.services import voices as voices_module
    from evra.services.meetings import MeetingService

    paths = AppPaths.under(tmp_path)
    app = build_app(paths, debug=False)
    state = app.api.voice_state()
    assert state is not None and (state["ready"], state["download_mb"]) == (False, 103)
    assert app.api.play_voice("voice-1") == {"ok": False, "reason": "not_ready"}
    assert app.api.set_voice("voice-2") == {"ok": True}
    assert load_settings(paths.settings_file).talk.voice == "voice-2"
    assert app.voices._worker._worker.alive is False  # type: ignore[attr-defined]

    monkeypatch.setattr(voices_module, "is_ready", lambda spec, models_dir: True)
    refused = {"ok": False, "reason": "recording"}
    for busy in ("loading", "recording", "stopping"):
        monkeypatch.setattr(app.service, "state", lambda busy=busy: {"state": busy})
        assert app.api.play_voice("voice-1") == refused
    monkeypatch.setattr(app.service, "state", lambda: {"state": "idle"})
    monkeypatch.setattr(MeetingService, "checking_mic", property(lambda self: True))
    assert app.api.play_voice("voice-1") == refused
    monkeypatch.setattr(MeetingService, "checking_mic", property(lambda self: False))
    with app.service._hush():  # the meeting service holds this very voice quiet
        assert app.api.play_voice("voice-1") == refused


def test_closing_the_window_quiets_the_voice_before_the_meetings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evra.services.meetings import MeetingService
    from evra.services.talk import TalkService
    from evra.services.voices import VoiceService

    closed: list[str] = []
    monkeypatch.setattr(TalkService, "shutdown", lambda self: closed.append("talk"))
    monkeypatch.setattr(VoiceService, "shutdown", lambda self: closed.append("voices"))
    monkeypatch.setattr(MeetingService, "shutdown", lambda self: closed.append("meetings"))
    code = run_app(
        dev=False,
        debug=False,
        paths=AppPaths.under(tmp_path / "home"),
        web_dir=_built_ui(tmp_path),
        opener=lambda **_: None,
    )
    assert (code, closed) == (0, ["talk", "voices", "meetings"])


def test_a_talk_shares_the_slot_the_microphone_and_the_unsaved_chats(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Built without starting a worker, a sound or a microphone."""
    from evra.services import voices as voices_module
    from evra.services.talk import TalkService

    app = build_app(AppPaths.under(tmp_path), debug=False)
    assert app.api.talk_state() == app.talk.state()
    assert app.talk._slot is app.assistant._slot and app.talk._memory is app.assistant._memory
    assert app.talk._synthesizer is app.voices._worker
    assert app.assistant._talk() is app.talk and app.service._talk() is app.talk
    assert app.api.talk_start(None) == {"ok": False, "reason": "no_voice"}
    monkeypatch.setattr(voices_module, "is_ready", lambda spec, models_dir: True)
    monkeypatch.setattr(TalkService, "running", property(lambda self: True))
    assert app.api.play_voice("voice-1") == {"ok": False, "reason": "recording"}


def test_a_running_talk_holds_the_reader_up_and_keeps_the_voice(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from evra.services.documents import DocumentService
    from evra.services.talk import TalkService

    asked: list[bool] = []
    monkeypatch.setattr(  # it may ask at once, so all it asks must be there
        DocumentService, "start", lambda self: asked.append(self.reader._busy())
    )
    app = build_app(AppPaths.under(tmp_path), debug=False)
    assert asked == [False]
    assert (app.documents.reader._busy(), app.voices._talking()) == (False, False)
    monkeypatch.setattr(TalkService, "running", True)
    assert (app.documents.reader._busy(), app.voices._talking()) == (True, True)


def test_a_recording_still_starting_as_the_window_closes_is_stopped_once_it_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its microphone must never stay open unseen: a stop while it loads does nothing."""
    import threading

    app = build_app(AppPaths.under(tmp_path), debug=False)
    monkeypatch.setattr("evra.app.SETTLES_S", 0.0)
    state, looks, stopped = ["loading"], [0], threading.Event()

    def stop() -> dict[str, object]:
        if state[0] == "recording":  # as the real one
            state[0] = "processing"
            stopped.set()
        return {"ok": True}

    def look() -> dict[str, str]:
        looks[0] += 1
        if looks[0] == 5:
            state[0] = "recording"
        return {"state": state[0]}

    monkeypatch.setattr(app.service, "state", look)
    monkeypatch.setattr(app.service, "stop", stop)
    app.tray.is_hidden = True
    app.tray._hidden()
    assert stopped.is_set() and state == ["processing"]
