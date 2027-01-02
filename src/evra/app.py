"""Application container and startup (BUILD.md §4)."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Protocol

import structlog

from evra import __version__
from evra.bridge.api import BridgeApi
from evra.bridge.events import EventBus
from evra.config import Settings, Theme, debug_enabled, load_settings
from evra.constants import APP_NAME
from evra.logging_setup import LOG_FILE_NAME, configure_logging
from evra.modelstore import load_voices
from evra.paths import AppPaths, resolve_paths
from evra.services.ask import AskService
from evra.services.assistant import AssistantService
from evra.services.documents import DocumentService
from evra.services.meetings import MeetingService
from evra.services.slot import JobSlot
from evra.services.talk import TalkService
from evra.services.voices import VoiceService
from evra.setup import catalog as setup_catalog
from evra.setup.engine import Engine, engine_for
from evra.setup.service import SetupService
from evra.speech.player import Player
from evra.store.chats import MemoryChats
from evra.store.db import connect
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.transcribe.recording import RecordingKit
from evra.ui.titlebar import TitleBar
from evra.ui.window import WEB_DIR, UiNotBuiltError, open_main_window, resolve_ui_url
from evra.web.gather import WebSources
from evra.web.http import WebHttp
from evra.workers.tts import TtsClient

log = structlog.get_logger(__name__)


class WindowOpener(Protocol):
    def __call__(
        self,
        *,
        url: str,
        api: BridgeApi,
        bus: EventBus,
        debug: bool,
        storage_dir: Path,
        theme: Theme,
        title_bar: TitleBar | None = None,
    ) -> None: ...


@dataclass
class App:
    paths: AppPaths
    settings: Settings
    bus: EventBus
    api: BridgeApi
    debug: bool
    service: MeetingService
    asker: AskService
    assistant: AssistantService
    documents: DocumentService
    voices: VoiceService
    talk: TalkService
    setup: SetupService
    engine: Engine
    title_bar: TitleBar


def build_app(paths: AppPaths, *, debug: bool) -> App:
    paths.ensure()
    configure_logging(paths.log_dir, debug=debug)
    settings = load_settings(paths.settings_file)
    conn = connect(paths.db_path)
    try:
        schema = migrate(conn)
        ItemStore(conn).fill_due_dates()
        recovered = MeetingStore(conn).recover_after_restart()
    finally:
        conn.close()
    bus = EventBus()
    slot = JobSlot()  # one question or reply at a time (BUILD.md §8.3); a note job waits for it
    catalog = setup_catalog.load()
    # the owner's Ollama, or Evra's own copy once first-run setup installed it (llm.engine)
    engine = engine_for(paths, catalog.engine.release)
    service = MeetingService(
        paths=paths,
        settings=settings,
        emit=bus.emit,
        kit=RecordingKit(paths),
        slot=slot,
        provider_factory=engine.provider,
        hush=lambda: voices.hushed(),  # made below
        talk=lambda: talk,  # made below
    )

    def recording_busy() -> bool:
        """A recording loads, runs or stops: no question or reply calls the model meanwhile."""
        return service.state()["state"] in ("loading", "recording", "stopping")

    def note_busy() -> bool:
        """The note job runs (speakers, linking, the note, its lists): a question or a reply
        waits for it, as diarization and the model never share the GPU (BUILD.md §8.3). The
        title call after the note does not count, since the note is on screen by then."""
        state: str = service.state()["state"]
        return state == "processing"

    asker = AskService(
        paths=paths,
        llm=lambda: service.settings.llm,
        emit=bus.emit,
        recording_busy=recording_busy,
        note_busy=note_busy,
        slot=slot,
        title_gives_way=lambda: assistant.take_from_title(),  # made just below
        provider_factory=engine.provider,
    )
    asker.recover()
    http = WebHttp()  # Web answers: one guarded client and its five sources, used while it is on
    web = WebSources(http, today=date.today)

    def web_answers() -> WebSources | None:
        return web if service.settings.web_answers else None

    memory = MemoryChats()  # the chats that are not saved: the Assistant's, a talk's too
    assistant = AssistantService(
        paths=paths,
        llm=lambda: service.settings.llm,
        emit=bus.emit,
        recording_busy=recording_busy,
        note_busy=note_busy,
        slot=slot,
        provider_factory=engine.provider,
        web=web_answers,
        documents=lambda: documents.index,  # made just below
        memory=memory,
        talk=lambda: talk,  # made below
    )
    assistant.recover()  # an answer a closed app left being written did not finish
    documents = DocumentService(
        paths=paths,
        emit=bus.emit,
        llm=lambda: service.settings.llm,
        recording_busy=lambda: recording_busy() or talk.running,  # made below
        note_busy=note_busy,
        provider_factory=engine.provider,
        start_reader=False,
    )
    documents.recover()  # a document a closed app left Reading waits again
    voice_catalog = load_voices()
    voice_worker = TtsClient.for_models(paths.models_dir, voice_catalog)
    voices = VoiceService(
        paths=paths,
        catalog=voice_catalog,
        settings=lambda: service.settings,
        change_settings=service.change_settings,
        emit=bus.emit,
        busy=lambda: recording_busy() or service.checking_mic or talk.running,
        synthesizer=voice_worker,
        player=Player(),
        talking=lambda: talk.running,
    )
    talk = TalkService(
        paths=paths,
        settings=lambda: service.settings,
        emit=bus.emit,
        slot=slot,
        memory=memory,
        take=assistant.take,
        note_busy=note_busy,
        opening=service.opening_for_talk,
        voice_ready=lambda: voices.ready,
        voice_id=lambda: voices.chosen,
        voice=voice_worker,
        provider_factory=engine.provider,
        web=web_answers,
    )
    documents.start()  # the reader asks whether a talk runs, so only now
    setup = SetupService(
        paths=paths,
        catalog=catalog,
        engine=engine,
        settings=lambda: service.settings,
        change_settings=service.change_settings,
        emit=bus.emit,
        busy=lambda: recording_busy() or note_busy(),
    )
    setup.adopt_existing_install()  # an install from before first-run setup keeps its Ollama
    engine.start_in_background(service.settings.llm)  # so the first note does not wait for it
    title_bar = TitleBar()  # the window's, in the page's colours
    api = BridgeApi(
        app_name=APP_NAME,
        version=__version__,
        bus=bus,
        control=service,
        asker=asker,
        assistant=assistant,
        setup=setup,
        ollama=engine,
        documents=documents,
        voices=voices,
        talk=talk,
        pick_files=pick_document_files,
        title_bar=title_bar,
        db_path=paths.db_path,
        mic_lister=service.list_mics,
    )
    log.info("app_started", version=__version__, schema_version=schema, recovered=recovered)
    return App(
        paths=paths,
        settings=settings,
        bus=bus,
        api=api,
        debug=debug,
        service=service,
        asker=asker,
        assistant=assistant,
        documents=documents,
        voices=voices,
        talk=talk,
        setup=setup,
        engine=engine,
        title_bar=title_bar,
    )


def pick_document_files() -> list[str] | None:
    """Windows' file picker for the Documents page; None when cancelled. The window is looked
    up now, not when the bridge is built (the bridge is made first)."""
    import webview  # here: loads pythonnet/WebView2 only when a picker is needed

    if not webview.windows:
        return None
    chosen = webview.windows[0].create_file_dialog(
        webview.FileDialog.OPEN,
        allow_multiple=True,
        file_types=("Documents (*.pdf;*.docx;*.pptx;*.txt;*.md)",),
    )
    return list(chosen) if chosen else None


def run_app(
    *,
    dev: bool,
    debug: bool,
    paths: AppPaths | None = None,
    web_dir: Path | None = None,
    opener: WindowOpener = open_main_window,
) -> int:
    try:
        url = resolve_ui_url(dev=dev, web_dir=web_dir or WEB_DIR)
    except UiNotBuiltError as exc:
        print(exc, file=sys.stderr)
        return 2
    paths = paths or resolve_paths()
    try:
        app = build_app(paths, debug=debug or debug_enabled())
        try:
            opener(
                url=url,
                api=app.api,
                bus=app.bus,
                debug=app.debug,
                storage_dir=app.paths.data_dir / "webview",
                theme=app.service.settings.theme,
                title_bar=app.title_bar,
            )
        finally:  # the window is closed: save a running recording, stop the workers
            app.bus.detach()
            app.talk.shutdown()  # first, so nothing is heard once the window is gone,
            app.voices.shutdown()  # and before the voice it speaks with
            app.asker.shutdown()
            app.assistant.shutdown()
            app.setup.shutdown()
            app.documents.shutdown()  # the reader stops reading (a bounded wait)
            app.service.shutdown()
            app.engine.stop()  # last: the services above may still be finishing a call
    except Exception as exc:
        # Log the details (redacted per §9.1) and give the user one readable line.
        log.exception("app_failed")
        log_file = paths.log_dir / LOG_FILE_NAME
        print(
            f"{APP_NAME} could not start ({type(exc).__name__}). Details are in {log_file}",
            file=sys.stderr,
        )
        return 1
    return 0
