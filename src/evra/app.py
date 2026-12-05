"""Application container and startup (BUILD.md §4)."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

import structlog

from evra import __version__
from evra.bridge.api import BridgeApi
from evra.bridge.events import EventBus
from evra.config import Settings, Theme, debug_enabled, load_settings
from evra.constants import APP_NAME
from evra.logging_setup import LOG_FILE_NAME, configure_logging
from evra.paths import AppPaths, resolve_paths
from evra.services.ask import AskService
from evra.services.assistant import AssistantService
from evra.services.meetings import MeetingService
from evra.services.slot import JobSlot
from evra.setup import catalog as setup_catalog
from evra.setup.engine import Engine, engine_for
from evra.setup.service import SetupService
from evra.store.db import connect
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.transcribe.recording import RecordingKit
from evra.ui.window import WEB_DIR, AppWindows, UiNotBuiltError, open_windows, resolve_ui_url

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
        windows: AppWindows,
        first_run: bool,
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
    setup: SetupService
    engine: Engine
    windows: AppWindows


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
    assistant = AssistantService(
        paths=paths,
        llm=lambda: service.settings.llm,
        emit=bus.emit,
        recording_busy=recording_busy,
        note_busy=note_busy,
        slot=slot,
        provider_factory=engine.provider,
    )
    assistant.recover()  # an answer a closed app left being written did not finish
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
    windows = AppWindows(theme=lambda: service.settings.theme)
    api = BridgeApi(
        app_name=APP_NAME,
        version=__version__,
        bus=bus,
        control=service,
        asker=asker,
        assistant=assistant,
        setup=setup,
        db_path=paths.db_path,
        mic_lister=service.list_mics,
        windows=windows,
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
        setup=setup,
        engine=engine,
        windows=windows,
    )


def run_app(
    *,
    dev: bool,
    debug: bool,
    paths: AppPaths | None = None,
    web_dir: Path | None = None,
    opener: WindowOpener = open_windows,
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
            # Until setup is behind the owner, the welcome window opens instead of the main one.
            opener(
                url=url,
                api=app.api,
                bus=app.bus,
                debug=app.debug,
                storage_dir=app.paths.data_dir / "webview",
                theme=app.service.settings.theme,
                windows=app.windows,
                first_run=not app.service.settings.setup.done,
            )
        finally:  # the window is closed: save a running recording, stop the workers
            app.bus.detach()
            app.asker.shutdown()
            app.assistant.shutdown()
            app.setup.shutdown()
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
