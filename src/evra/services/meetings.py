"""The window's meeting flow (M3c spec §3.1): one recording at a time, then its note
(BUILD.md §7.3, D16), whose stages are announced as it goes: linking the owner's typed notes
("linking", when there are some), writing, then listing the items; for a long call, reading
each part ("part:2:6"), then putting the note together ("combining").

Bridge calls arrive on their own threads (pywebview), so the state lives under one lock and
nothing slow, and no event, runs while holding it. Events carry transcript text only to the
user's own window; logs get codes and counts.
"""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager, closing, contextmanager, nullcontext
from datetime import datetime
from typing import Any, Literal, Protocol

import structlog

from evra.audio import devices_lock
from evra.audio.devices_lock import SOUND_DEVICES, held_within
from evra.capture.devices import MicList, list_mics, refresh_devices
from evra.capture.mic_check import LevelListener, MicCheck
from evra.capture.sources import CaptureError, devices_busy
from evra.config import LlmSettings, Settings, Theme, load_settings, save_settings
from evra.llm.ollama import OllamaProvider, listed_names
from evra.llm.provider import LlmError, LlmModelMissing, LlmProvider
from evra.modelstore import ModelError
from evra.notes.chat_copy import NoTalk, copy_chat
from evra.notes.job import failure_reason, write_and_save
from evra.notes.semantic import Embedder, SemanticCheck
from evra.notes.templates import load_template
from evra.notes.title import name_meeting, placeholder_title, title_settings
from evra.notes.writer import NoteError, NoTranscript
from evra.paths import AppPaths
from evra.services.slot import JobSlot
from evra.services.views import utterance_view
from evra.store.db import connect
from evra.store.meetings import MeetingStore, Utterance
from evra.store.notepad import NotepadStore
from evra.transcribe.recording import RecordingResult
from evra.workers.protocol import WorkerCrashed, WorkerError

log = structlog.get_logger(__name__)

State = Literal["idle", "loading", "recording", "stopping", "processing"]
Emit = Callable[[str, Mapping[str, Any]], object]
LIST_MODELS_TIMEOUT_S = 3.0
LIST_WAIT_S = 1.0  # for a sound device that is just opening or closing


class Recording(Protocol):
    meeting_id: str | None
    started_at_ms: int | None

    def start(self) -> str: ...

    def stop(self, *, state: str = "ready") -> RecordingResult: ...


class Kit(Protocol):
    def prepare(self) -> None: ...

    def new_recording(
        self,
        mic: int | str | None,
        *,
        title: str,
        situation: str,
        on_utterance: Callable[[Utterance], None] | None = None,
        on_level: Callable[[int, float], None] | None = None,
        refresh: bool = True,
    ) -> Recording: ...

    def release_if_idle(self) -> bool: ...

    def close(self) -> None: ...


class MicChecker(Protocol):
    """The welcome card's mic check (`evra.capture.mic_check.MicCheck`)."""

    @property
    def running(self) -> bool: ...

    def start(self, mic_name: str) -> None: ...

    def stop(self) -> None: ...


class TalkGate(Protocol):
    """The Talk service (`evra.services.talk.TalkService`), as the microphone's other users see
    it. None of these is called while a lock is held but `_mic_opening`."""

    @property
    def running(self) -> bool: ...

    def devices_free(self) -> bool: ...

    def end_for_recording(self) -> bool: ...


class _NoTalk:
    running = False

    def devices_free(self) -> bool:
        return True

    def end_for_recording(self) -> bool:
        return True


def _mic_check(on_level: LevelListener) -> MicChecker:
    return MicCheck(on_level=on_level)


class MeetingService:
    def __init__(
        self,
        *,
        paths: AppPaths,
        settings: Settings,
        emit: Emit,
        kit: Kit,
        provider_factory: Callable[[LlmSettings], LlmProvider] = OllamaProvider,
        level_interval_s: float = 0.1,
        mic_lister: Callable[[], MicList] = list_mics,
        device_refresher: Callable[[], None] = refresh_devices,
        idle_check_s: float = 60.0,
        slot: JobSlot | None = None,
        mic_check_for: Callable[[LevelListener], MicChecker] = _mic_check,
        hush: Callable[[], AbstractContextManager[bool]] = lambda: nullcontext(True),
        talk: Callable[[], TalkGate] = _NoTalk,
    ) -> None:
        self._paths = paths
        self._settings = settings
        self._emit = emit
        self._kit = kit
        self._provider_factory = provider_factory
        self._slot = slot  # asking's and the Assistant's: a note job waits for it to be free
        self._level_interval = level_interval_s
        self._list_mics = mic_lister
        self._mics: MicList | None = None  # as last listed
        self._refresh_devices = device_refresher
        # Evra's own voice is quiet while this is held: always taken before the lock below,
        # since it waits for a sample to end. It says whether the voice did go quiet
        self._hush = hush
        # A talk has the microphone from before it opens (`opening_for_talk`) until it is over. A
        # Record ends it; a mic check and a note are refused while it runs
        self._talk = talk
        # Held while the mic check or a talk opens or closes its microphone and while devices are
        # listed again, which frees every open stream: always taken after the hush and before the
        # lock below. A Record passes through it once the state says "loading", before it opens one
        self._mic_opening = threading.Lock()
        self._lock = threading.Lock()
        self._settings_lock = threading.Lock()
        self._state: State = "idle"
        self._meeting_id: str | None = None
        self._started_at: int | None = None
        self._recording: Recording | None = None
        self._closing = False
        self._levels = [0.0, 0.0]
        self._ticker_stop = threading.Event()
        self._ticker: threading.Thread | None = None
        self._idle_check = idle_check_s
        self._idle_stop = threading.Event()
        self._mic_check = mic_check_for(self._on_mic_level)
        threading.Thread(target=self._unload_when_idle, name="idle-unloader", daemon=True).start()

    @property
    def mic_name(self) -> str:
        return self._settings.mic_name

    @property
    def settings(self) -> Settings:
        return self._settings

    # --- settings --------------------------------------------------------------------------

    def set_theme(self, theme: Theme) -> bool:
        return self._change_settings(lambda s: s.model_copy(update={"theme": theme}))

    def set_note_model(self, model: str) -> bool:
        """The model for the next note; a note being written keeps the one it started with."""
        return self._change_settings(
            lambda s: s.model_copy(update={"llm": s.llm.model_copy(update={"model": model})})
        )

    def set_owner_name(self, name: str) -> bool:
        """What Evra calls the owner, already cleaned (`config.clean_owner_name`); "" for none."""
        return self._change_settings(lambda s: s.model_copy(update={"owner_name": name}))

    def set_web_answers(self, on: bool) -> bool:
        """Whether General may look things up on the allowed web sources."""
        return self._change_settings(lambda s: s.model_copy(update={"web_answers": on}))

    def choose_mic(self, mic_name: str) -> bool:
        """The microphone the next recording uses, by name ("" = Windows default), as the
        rail's picker keeps it once a recording starts."""
        if mic_name == self._settings.mic_name:
            return True
        return self._change_settings(lambda s: s.model_copy(update={"mic_name": mic_name}))

    def note_models(self) -> dict[str, Any]:
        """The models installed in Ollama. Asked with a short timeout: a settings list must
        never wait minutes for an Ollama that is starting or busy."""
        quick = self._settings.llm.model_copy(update={"timeout_s": LIST_MODELS_TIMEOUT_S})
        try:
            models = self._provider_factory(quick).installed_models()
        except LlmError as exc:
            log.info("note_models_not_listed", reason=type(exc).__name__)
            return {"ok": False, "models": []}
        # setup puts the search model in this same Ollama, but it only embeds: chosen as the
        # note model, every note after it would fail
        search = listed_names(self._settings.llm.embedding_model)
        return {"ok": True, "models": [model for model in models if model not in search]}

    def state(self) -> dict[str, Any]:
        with self._lock:
            return self._payload()

    def list_mics(self) -> MicList:
        """The mics as they are now. While Windows is busy with a device, the list as it last
        was; before there is one, they are asked for once more, since an empty list would read as
        a PC without a microphone."""
        mics = self._mics_now()
        if mics is None and self._mics is None:
            mics = self._mics_now()
        return mics or self._mics or MicList("", ())

    def _mics_now(self) -> MicList | None:
        """None while Windows is busy with a device. Devices are enumerated again only while
        nothing records, no mic is being checked and no talk has one: re-enumerating closes open
        streams, so `_mic_opening` keeps the mic of a check, a talk and a Record from opening
        meanwhile, and the hush keeps Evra's voice from sounding. Should the voice sound on, the
        list may be a little old: better than freeing its stream."""
        with self._hush() as quiet, held_within(self._mic_opening, LIST_WAIT_S) as still:
            # asked before the devices are held: closing a talk's stream needs them
            unused = still and not self._mic_check.running and self._talk().devices_free()
            with held_within(SOUND_DEVICES, LIST_WAIT_S if still else 0) as free:
                if not (still and free):
                    log.warning("mics_not_listed", error="devices_busy")
                    return None
                if unused and not self._check_refused():
                    self._list_devices_again(quiet)
                self._mics = self._list_mics()
                return self._mics

    def _list_devices_again(self, quiet: bool) -> None:
        """The caller holds `_mic_opening` and SOUND_DEVICES, and no other stream is open."""
        if not quiet:
            log.warning("devices_not_refreshed", error="voice_not_quiet")
            return
        try:
            self._refresh_devices()
        except Exception as exc:
            log.warning("devices_not_refreshed", error=type(exc).__name__)

    @contextmanager
    def opening_for_talk(self) -> Iterator[str]:
        """The moment a talk opens its microphone in, with Evra's voice quiet, a mic check ended
        and the devices listed again. Gives why it must not ("busy", "closing"), or "". A Record
        that comes meanwhile waits for the end of it, then ends the talk. A CaptureError when
        Windows stays busy with another sound device."""
        with (
            self._hush() as quiet,
            held_within(self._mic_opening, devices_lock.RECORD_WAIT_S) as still,
        ):
            if not still:
                raise devices_busy()
            refused = self._check_refused()
            if not refused:
                self._mic_check.stop()
                with held_within(SOUND_DEVICES, devices_lock.RECORD_WAIT_S) as free:
                    if not free:
                        raise devices_busy()
                    self._list_devices_again(quiet)
            yield refused

    # --- the welcome card's mic check ------------------------------------------------------

    @property
    def checking_mic(self) -> bool:
        return self._mic_check.running

    def check_mic(self, mic_name: str) -> dict[str, Any]:
        """Measure `mic_name` ("" = Windows default): its loudness comes as `mic.level` events
        until stop_mic_check, a Record, a talk or the window closing. Nothing is recorded. Refused
        while a recording, a talk or a note runs ("busy"); a mic that can't be opened says why, with
        the fix ("mic")."""
        try:
            # hushed until `checking_mic` says so, or it would hear Evra's voice
            with self._hush(), self._mic_opening:
                refused = self._check_refused() or ("busy" if self._talk().running else "")
                if refused:
                    return {"ok": False, "reason": refused}
                self._mic_check.start(mic_name)
        except CaptureError as exc:
            log.info("mic_check_failed", error=type(exc).__name__)
            return {"ok": False, "reason": "mic", "error": str(exc), "hint": exc.hint}
        except Exception as exc:  # a sound stack that fails some other way: say so plainly
            log.warning("mic_check_failed", error=type(exc).__name__)
            return {"ok": False, "reason": "mic", "error": type(exc).__name__, "hint": ""}
        refused = self._check_refused()  # a Record that started meanwhile ends the check
        if refused:
            self._end_mic_check()
            return {"ok": False, "reason": refused}
        return {"ok": True}

    def stop_mic_check(self) -> dict[str, Any]:
        self._end_mic_check()
        return {"ok": True}

    def _end_mic_check(self) -> bool:
        """End the check that runs, or is just opening. False when its microphone has not closed
        within RECORD_WAIT_S: it does so later, and devices are not listed again before that."""

        def end() -> None:
            with self._mic_opening:
                self._mic_check.stop()

        ending = threading.Thread(target=end, name="mic-check-closer", daemon=True)
        ending.start()
        ending.join(devices_lock.RECORD_WAIT_S)
        return not ending.is_alive()

    def _check_refused(self) -> str:
        with self._lock:
            return "closing" if self._closing else "" if self._state == "idle" else "busy"

    def _on_mic_level(self, level: float) -> None:  # the mic check's thread
        self._emit("mic.level", {"level": round(level, 3)})

    # --- recording -------------------------------------------------------------------------

    def start(self, mic_name: str) -> dict[str, Any]:
        self._talk().end_for_recording()  # recording goes before everything
        # Evra's voice stays quiet until the state says "loading", which then refuses it
        with self._hush() as quiet, self._lock:
            refused = "closing" if self._closing else "" if self._state == "idle" else "busy"
            payload = self._payload() if refused else self._set("loading")
        self._announce(payload)
        if refused:
            return {"ok": False, "reason": refused}
        try:
            if not self._end_mic_check():  # the welcome card's check lets go of the microphone
                raise devices_busy()
            # a talk that was opening as the state changed is ended here, and none opens now
            quiet = self._talk().end_for_recording() and quiet
            if not quiet:  # as in list_mics: better a list a little old than a freed stream
                log.warning("devices_not_refreshed", error="voice_not_quiet")
            self._kit.prepare()
            if self._is_closing():  # the window closed while speech recognition loaded
                return self._back_to_idle({"ok": False, "reason": "closing"})
            recording = self._kit.new_recording(
                mic_name or None,
                title=placeholder_title(datetime.now()),
                situation=self._settings.default_situation,
                on_utterance=self._on_utterance,
                on_level=self._on_level,
                refresh=quiet,
            )
            meeting_id = recording.start()
        except CaptureError as exc:
            log.info("recording_not_started", error=type(exc).__name__)
            return self._back_to_idle({"ok": False, "error": str(exc), "hint": exc.hint})
        except (ModelError, WorkerError, WorkerCrashed, OSError) as exc:
            log.warning("recording_not_started", error=type(exc).__name__)
            message = f"Could not start recording ({type(exc).__name__}): {exc}"
            return self._back_to_idle({"ok": False, "error": message, "hint": ""})
        except Exception as exc:  # anything else must not leave the service stuck in "loading"
            log.warning("recording_not_started", error=type(exc).__name__)
            message = f"Could not start recording ({type(exc).__name__})."
            return self._back_to_idle({"ok": False, "error": message, "hint": ""})
        with self._lock:
            closing = self._closing
            if not closing:
                self._recording = recording
                payload = self._set("recording", meeting_id, recording.started_at_ms)
        if closing:  # the window closed while capture was opening: keep what exists
            recording.stop(state="ready")
            return self._back_to_idle({"ok": False, "reason": "closing"})
        self._remember_mic(mic_name)
        self._start_ticker()
        self._announce(payload)
        return {"ok": True, "meeting_id": meeting_id}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            recording = self._recording if self._state == "recording" else None
            if recording is not None:
                payload = self._set("stopping", self._meeting_id, self._started_at)
            else:
                payload = self._payload()
        self._announce(payload)
        if recording is None:
            return {"ok": False}
        self._stop_ticker()
        # after "Set up later" or "Transcripts only" no AI model is set up: no warm-up, no note
        notes_off = self._settings.setup.notes_off
        if not notes_off:
            self._warm_note_model()
        try:
            result = recording.stop(state="ready" if notes_off else "processing")
        except Exception as exc:  # capture failed while closing: the meeting is still kept
            log.warning("recording_stop_failed", error=type(exc).__name__)
            if recording.meeting_id is not None:
                self._finish(recording.meeting_id)
            with self._lock:
                self._recording = None
            return self._back_to_idle({"ok": False})
        with self._lock:
            self._recording = None
        hints = list(result.health.hints) if result.health is not None else []
        self._emit(
            "recording.finished",
            {
                "meeting_id": result.meeting_id,
                "utterances": result.utterances,
                "failed_segments": result.stats.failures,
                "hints": hints,
            },
        )
        if notes_off:
            log.info("note_not_written", reason="not_set_up")
            return self._back_to_idle({"ok": True})
        with self._lock:
            closing = self._closing
            if not closing:
                payload = self._set("processing", result.meeting_id)
        if closing:  # never write a note while the app shuts down
            self._finish(result.meeting_id)
            return self._back_to_idle({"ok": True})
        self._announce(payload)
        self._start_note_job(result.meeting_id)
        return {"ok": True}

    # --- notes -----------------------------------------------------------------------------

    def _warm_note_model(self) -> None:
        """Have Ollama load the note model while the transcript drains: loading is about 20 s
        of an hour-long call's note. Nothing waits for it; if it fails, the note loads the
        model itself. Speech recognition runs on the CPU, so the two never share the GPU."""
        llm = self._settings.llm

        def warm() -> None:
            try:
                self._provider_factory(llm).load(llm.model)
            except Exception as exc:  # Ollama is down or busy: the note says so if it matters
                log.info("note_model_not_warmed", reason=type(exc).__name__)

        threading.Thread(target=warm, name="note-model-warmup", daemon=True).start()

    def write_note(self, meeting_id: str) -> dict[str, Any]:
        with self._lock:
            idle = self._state == "idle" and not self._closing
            allowed = idle and not self._settings.setup.notes_off  # no model, no note
            payload = self._set("processing", meeting_id) if allowed else self._payload()
        if allowed and self._talk().running:  # asked after: a talk that starts looks for a note
            allowed = False
            with self._lock:
                payload = self._set("idle")
        self._announce(payload)
        if not allowed:
            return {"ok": False}
        self._start_note_job(meeting_id)
        return {"ok": True}

    def write_chat_note(self, chat_id: str) -> dict[str, Any]:
        """Copy a chat with a talk in it into its meeting, and write the note."""
        with self._lock:
            idle = self._state == "idle" and not self._closing
        if not idle or self._settings.setup.notes_off or self._talk().running:
            return {"ok": False}
        try:
            with closing(connect(self._paths.db_path)) as conn:
                meeting_id = copy_chat(conn, chat_id)
        except (KeyError, NoTalk, sqlite3.Error) as exc:
            log.warning("chat_not_copied", error=type(exc).__name__)
            return {"ok": False}
        return {**self.write_note(meeting_id), "meeting_id": meeting_id}

    def _start_note_job(self, meeting_id: str) -> None:
        first = self._first_stage(meeting_id)
        self._emit("note.stage", {"meeting_id": meeting_id, "stage": first})
        threading.Thread(
            target=self._note_job, args=(meeting_id, first), name="note-writer", daemon=True
        ).start()

    def _first_stage(self, meeting_id: str) -> str:
        """The job's first stage, shown at once (BUILD.md §7.3): "linking" when the owner typed
        notes, which are linked before the note's chats (RB35), else "writing"."""
        try:
            conn = connect(self._paths.db_path)
            try:
                typed = NotepadStore(conn).has_lines(meeting_id)
            finally:
                conn.close()
        except sqlite3.Error as exc:  # e.g. busy: Stop must not fail; the job says it as it goes
            log.warning("note_stage_not_read", error=type(exc).__name__)
            return "writing"
        return "linking" if typed else "writing"

    def _note_job(self, meeting_id: str, first: str) -> None:
        llm = self._settings.llm  # the note and its title use the same model
        # A question or a reply started before this job ends first, for at most asking's longest
        # wait (BUILD.md §8.3); none starts meanwhile, as both refuse while a note is written.
        if self._slot is not None and self._slot.wait_free(llm.ask_timeout_s) == "closing":
            log.info("note_not_written", reason="closing")  # as at Stop while the app closes
            self._finish(meeting_id)
            self._back_to_idle({})
            return
        try:
            conn = connect(self._paths.db_path)
            try:
                event = self._write(conn, meeting_id, llm, first)
                MeetingStore(conn).finish_meeting(meeting_id, state="ready")
            finally:
                conn.close()
        except Exception as exc:  # e.g. the database is busy: say so and stay usable
            log.warning("note_job_failed", error=type(exc).__name__)
            event = ("note.failed", {"meeting_id": meeting_id, "reason": "llm_error"})
        with self._lock:
            payload = self._set("idle")
        self._emit(*event)
        self._announce(payload)
        if event[0] == "note.ready":
            self._emit("promises.changed", {})  # its action items were saved with it
            self._name(meeting_id, llm)

    def _name(self, meeting_id: str, llm: LlmSettings) -> None:
        """Name the meeting from its new note (A8). It runs once the note is shown and Record
        is back, so neither waits for a title; if it fails, the placeholder stays."""
        try:
            conn = connect(self._paths.db_path)
            try:
                settings = title_settings(llm)
                provider = self._provider_factory(settings)
                title = name_meeting(
                    conn, meeting_id, provider=provider, model=llm.model, settings=settings
                )
            finally:
                conn.close()
        except LlmError as exc:  # Ollama went away or gave up: the placeholder stays
            log.info("meeting_not_named", reason=type(exc).__name__)
            return
        except Exception as exc:  # e.g. a busy database
            log.warning("meeting_not_named", error=type(exc).__name__)
            return
        if title is not None:
            self._emit("meeting.renamed", {"meeting_id": meeting_id, "title": title})

    def _write(
        self, conn: sqlite3.Connection, meeting_id: str, llm: LlmSettings, first: str
    ) -> tuple[str, dict[str, Any]]:
        store = MeetingStore(conn)
        meeting = store.get_meeting(meeting_id)
        if meeting["conversation_id"] is not None:  # a talk's: with what was said since
            copy_chat(conn, str(meeting["conversation_id"]))
            meeting = store.get_meeting(meeting_id)  # as long as it is now
        version_id = store.current_transcript_version(meeting_id)
        utterances = store.utterances(version_id) if version_id else []
        shown = [first]  # _start_note_job showed it already

        def on_stage(stage: str) -> None:  # each stage once, in order (D16)
            if stage != shown[-1]:
                shown.append(stage)
                self._emit("note.stage", {"meeting_id": meeting_id, "stage": stage})

        try:
            if version_id is None or not utterances:
                raise NoTranscript("no transcript")
            provider = self._provider_factory(llm)
            write_and_save(
                conn,
                meeting=meeting,
                version_id=version_id,
                utterances=utterances,
                template=load_template(str(meeting["template"])),
                provider=provider,
                model=llm.model,
                settings=llm,
                # the same Ollama embeds: the typed lines' links before the chats (RB35), the
                # check's batch once every chat call is done (BUILD.md §8.3)
                semantic=SemanticCheck(Embedder(provider, llm.embedding_model)),
                on_stage=on_stage,
                morning=self._settings.reminders.morning,
            )
        except (LlmError, NoteError) as exc:
            reason = failure_reason(exc)
            log.info("note_not_written", reason=reason)
            failed: dict[str, Any] = {"meeting_id": meeting_id, "reason": reason}
            if isinstance(exc, LlmModelMissing):
                failed["model"] = exc.model
            return "note.failed", failed
        return "note.ready", {"meeting_id": meeting_id}

    # --- shutdown --------------------------------------------------------------------------

    def shutdown(self) -> None:
        """The window closed: save a running recording (no note), then stop the ASR worker."""
        with self._lock:
            self._closing = True
            recording = self._recording if self._state == "recording" else None
            self._recording = None
        self._end_mic_check()
        self._stop_ticker()
        if recording is not None:
            try:
                recording.stop(state="ready")
            except Exception as exc:
                log.warning("recording_stop_failed", error=type(exc).__name__)
            with self._lock:
                self._set("idle")
        self._idle_stop.set()
        self._kit.close()

    def _unload_when_idle(self) -> None:
        """Let speech recognition free its memory while nothing records (BUILD.md §4.2)."""
        while not self._idle_stop.wait(self._idle_check):
            with self._lock:
                idle = self._state == "idle" and not self._closing
            if idle:
                try:
                    self._kit.release_if_idle()
                except Exception as exc:
                    log.warning("worker_not_released", error=type(exc).__name__)

    # --- helpers ---------------------------------------------------------------------------

    def _payload(self) -> dict[str, Any]:  # the caller holds the lock
        payload: dict[str, Any] = {"state": self._state}
        if self._meeting_id is not None:
            payload["meeting_id"] = self._meeting_id
            payload["started_at"] = self._started_at
        return payload

    def _set(
        self, state: State, meeting_id: str | None = None, started_at: int | None = None
    ) -> dict[str, Any]:  # the caller holds the lock
        self._state, self._meeting_id, self._started_at = state, meeting_id, started_at
        return self._payload()

    def _announce(self, payload: dict[str, Any]) -> None:
        self._emit("recording.state", payload)

    def _back_to_idle(self, reply: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            payload = self._set("idle")
        self._announce(payload)
        return reply

    def _is_closing(self) -> bool:
        with self._lock:
            return self._closing

    def _finish(self, meeting_id: str) -> None:
        try:
            conn = connect(self._paths.db_path)
            try:
                MeetingStore(conn).finish_meeting(meeting_id, state="ready")
            finally:
                conn.close()
        except Exception as exc:
            log.warning("meeting_not_finished", error=type(exc).__name__)

    def _remember_mic(self, mic_name: str) -> None:
        if mic_name != self._settings.mic_name:
            self._change_settings(lambda s: s.model_copy(update={"mic_name": mic_name}))

    def change_settings(self, change: Callable[[Settings], Settings]) -> bool:
        """Change settings from elsewhere in the app (first-run setup), as Settings does."""
        return self._change_settings(change)

    def _change_settings(self, change: Callable[[Settings], Settings]) -> bool:
        """Change one value and save. The file is read again first, so settings edited while
        the app runs are kept; the lock keeps two changes from crossing."""
        with self._settings_lock:
            self._settings = change(load_settings(self._paths.settings_file))
            try:
                save_settings(self._paths.settings_file, self._settings)
            except OSError as exc:
                log.warning("settings_not_saved", error=type(exc).__name__)
                return False
            return True

    def _on_utterance(self, utterance: Utterance) -> None:  # the transcriber's thread
        self._emit(
            "transcript.utterance",
            {"meeting_id": utterance.meeting_id, **utterance_view(utterance)},
        )

    def _on_level(self, channel: int, level: float) -> None:  # the capture thread
        if channel in (0, 1):
            self._levels[channel] = level

    def _start_ticker(self) -> None:
        self._levels = [0.0, 0.0]
        self._ticker_stop.clear()
        self._ticker = threading.Thread(target=self._tick, name="level-meter", daemon=True)
        self._ticker.start()

    def _tick(self) -> None:
        while not self._ticker_stop.wait(self._level_interval):
            you, them = self._levels
            self._emit("recording.levels", {"you": round(you, 3), "them": round(them, 3)})

    def _stop_ticker(self) -> None:
        self._ticker_stop.set()
        ticker, self._ticker = self._ticker, None
        if ticker is not None:
            ticker.join(timeout=1)
