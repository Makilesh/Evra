"""Evra's voices: downloaded when the owner asks, one chosen, each heard as a short sample.

The window hears `voice.state` (the whole state, whenever it changes) and `voice.failed` (a
sample that could not be heard), which comes after the state that ends the sample. A sample is
made in the voice worker and played on a thread of its own.

Nothing may sound while a microphone opens, and no sound stream may be open while devices are
listed again (that frees it under the player). `hushed()` gives the meeting service such a
moment. Each play takes a new turn, and stopping takes one too, so a sample whose turn has
passed is never played. The player forgets a stop that comes before it has begun, so whoever
wants quiet asks until the sample's thread has left the player.

`_lock` is held for moments only, never while calling `busy`, `emit`, `settings` or
`change_settings`: the meeting service may wait for quiet as it answers those.
"""

from __future__ import annotations

import ssl
import tarfile
import threading
import time
import urllib.error
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

import structlog

from evra.config import Settings
from evra.constants import APP_NAME
from evra.modelstore import (
    DiskFull,
    DownloadStopped,
    ModelError,
    Voice,
    VoiceCatalog,
    ensure_model,
    is_disk_full,
    is_ready,
    missing_mb,
)
from evra.paths import AppPaths
from evra.speech.player import NoSpeaker, Player
from evra.speech.pocket import Speech
from evra.workers.tts import Synthesizer

log = structlog.get_logger(__name__)

SAMPLE = f"Hello, I'm {APP_NAME}. So, what's on your mind today?"
PROGRESS_EVERY_S = 0.2
# The longest a recording waits for a sample to end. One that doesn't end is still opening its
# speaker, or closing it, and the recording then waits for the device itself (RECORD_WAIT_S)
QUIET_S = 2.0
CLOSE_S = 1.5  # the longest closing the window waits, for all of it together
STOP_AGAIN_S = 0.01
MB = 1_000_000

DownloadState = Literal["idle", "running", "stopping", "failed"]
Reason = Literal["", "offline", "disk", "checksum", "error"]


class VoiceWorker(Synthesizer, Protocol):
    """The voice worker's client (`evra.workers.tts.TtsClient`)."""

    def stop_if_idle(self) -> bool: ...

    def stop(self) -> None: ...


@dataclass
class Download:
    state: DownloadState = "idle"
    done: int = 0  # bytes, over every part this download fetches
    total: int = 0  # by the catalogue's sizes until the server says each part's own
    reason: Reason = ""


class VoiceService:
    def __init__(
        self,
        *,
        paths: AppPaths,
        catalog: VoiceCatalog,
        settings: Callable[[], Settings],
        change_settings: Callable[[Callable[[Settings], Settings]], bool],
        emit: Callable[[str, Mapping[str, Any]], object],
        busy: Callable[[], bool],  # a recording or a mic check uses the microphone
        synthesizer: VoiceWorker,
        player: Player,
        ensure: Callable[..., Path] = ensure_model,
        clock: Callable[[], float] = time.monotonic,
        idle_check_s: float = 60.0,
    ) -> None:
        self._models_dir = paths.models_dir
        self._catalog = catalog
        self._settings = settings
        self._change_settings = change_settings
        self._emit = emit
        self._busy = busy
        self._worker = synthesizer
        self._player = player
        self._ensure = ensure
        self._clock = clock
        self._idle_check = idle_check_s

        self._lock = threading.Condition()  # guards everything below but _made
        self._turn = 0
        self._playing = ""  # the voice pressed last, from the press until its sample ends
        self._sounding: set[int] = set()  # the turns whose threads are in the player
        self._hushing = 0  # how many hold the voice quiet now
        self._hushes = 0  # how many ever have
        self._closing = False
        self._download = Download()
        self._download_stop = threading.Event()
        self._download_thread: threading.Thread | None = None
        self._told_progress = 0.0
        self._announcing = False
        self._changed = False
        self._failure: tuple[int, str] | None = None  # a turn and why, still to be told

        self._making = threading.Lock()  # one sample is made at a time; guards _made
        self._made: dict[str, Speech] = {}
        self._idle_stop = threading.Event()
        threading.Thread(target=self._unload_when_idle, name="voice-unloader", daemon=True).start()

    # --- what the window asks ------------------------------------------------------------

    def state(self) -> dict[str, Any]:
        talk = self._settings().talk
        missing = missing_mb(self._catalog.specs, self._models_dir)
        ready = self._ready()
        with self._lock:
            download, playing = asdict(self._download), self._playing
        return {
            "ready": ready,
            "voice": self._catalog.voice(talk.voice).id,
            "starts_in": talk.starts_in,
            "voices": [{"id": v.id, "name": v.name} for v in self._catalog.voices],
            "download_mb": missing,
            "download": download,
            "playing": playing,
            "credits": [spec.attribution for spec in self._catalog.specs],
        }

    def set_voice(self, voice_id: str) -> dict[str, Any]:
        if self._known(voice_id) is None:
            return {"ok": False, "reason": "unknown"}
        return self._choose({"voice": voice_id})

    def set_starts_in(self, where: str) -> dict[str, Any]:
        """Where Talk starts: "general" or "meetings"."""
        if where not in ("general", "meetings"):
            return {"ok": False, "reason": "unknown"}
        return self._choose({"starts_in": where})

    def download(self) -> dict[str, Any]:
        """Fetch what is missing of the engine and the voices, on a thread of its own."""
        with self._lock:
            if self._closing:
                return {"ok": False, "reason": "closing"}
            if self._download.state in ("running", "stopping"):
                return {"ok": False, "reason": "busy"}
            self._download = Download("running")
            self._download_stop = stop = threading.Event()
            self._download_thread = threading.Thread(
                target=self._fetch, args=(stop,), name="voice-download", daemon=True
            )
            self._download_thread.start()
        log.info("voices_download_started")
        return {"ok": True}

    def stop_download(self) -> dict[str, Any]:
        """Stop the download; what was fetched stays for the next one."""
        with self._lock:
            if self._download.state != "running":
                return {"ok": False}
            self._download.state = "stopping"
            self._download_stop.set()
        self._announce()
        return {"ok": True}

    def play(self, voice_id: str) -> dict[str, Any]:
        """Let the owner hear a voice, ending the sample before it. Returns at once."""
        voice = self._known(voice_id)
        if voice is None:
            return {"ok": False, "reason": "unknown"}
        if not self._ready():
            return {"ok": False, "reason": "not_ready"}
        # `busy` is asked without the lock. A hush that comes and goes meanwhile may have been
        # a recording starting just after the answer, so the play is refused then too.
        with self._lock:
            hushes, refused = self._hushes, self._hushing > 0
        refused = refused or self._busy()
        with self._lock:
            if self._closing:
                return {"ok": False, "reason": "closing"}
            if refused or self._hushes != hushes:
                return {"ok": False, "reason": "recording"}
            self._turn += 1
            self._playing = voice.id
            threading.Thread(
                target=self._sample, args=(voice, self._turn), name="voice-sample", daemon=True
            ).start()
        self._announce()
        return {"ok": True}

    def stop_playing(self) -> dict[str, Any]:
        self.quiet()
        return {"ok": True}

    # --- quiet ---------------------------------------------------------------------------

    def quiet(self, within_s: float = QUIET_S) -> bool:
        """Stop the sample and wait until none sounds or is about to: False if one still does.
        One still being made is dropped, not waited for."""
        with self._lock:
            self._turn += 1
            turn, was_playing, self._playing = self._turn, self._playing, ""
        silent = self._end_before(turn, within_s)
        if was_playing:
            self._announce()
        if not silent:
            log.warning("voice_not_quiet", seconds=within_s)
        return silent

    @contextmanager
    def hushed(self) -> Iterator[bool]:
        """No sample can start until this ends, and none sounds: False if one still does."""
        with self._lock:
            self._hushing += 1
            self._hushes += 1
        try:
            yield self.quiet()
        finally:
            with self._lock:
                self._hushing -= 1

    def shutdown(self) -> None:
        """The window closed. What was fetched stays; a download or a voice that does not end
        in time is left to its daemon thread or process, which ends with Evra."""
        until = time.monotonic() + CLOSE_S
        with self._lock:
            self._closing = True
            self._turn += 1  # a sample waiting for its voice would start the worker again
            self._download_stop.set()
            downloading = self._download_thread
        self._idle_stop.set()
        stopping = threading.Thread(target=self._worker.stop, name="voice-stop", daemon=True)
        stopping.start()
        self.quiet(CLOSE_S)
        for thread in (downloading, stopping):
            if thread is not None:
                thread.join(max(0.0, until - time.monotonic()))

    # --- a sample ------------------------------------------------------------------------

    def _sample(self, voice: Voice, turn: int) -> None:
        failed = ""
        try:
            self._end_before(turn, QUIET_S)
            speech = self._speech(voice, turn)
            if speech is not None:
                self._sound(speech, turn)
        except NoSpeaker:
            failed = "no_speaker"
        except Exception as exc:
            failed = "error"
            log.warning("voice_not_made", error=type(exc).__name__)
        with self._lock:
            if self._turn != turn:  # stopped, or another voice is on: this one says nothing
                return
            self._playing = ""
            self._failure = (turn, failed) if failed else None
        if failed:
            log.info("voice_not_heard", reason=failed)
        self._announce()

    def _speech(self, voice: Voice, turn: int) -> Speech | None:
        """The voice's sample, made once and kept; None when its turn passed while it waited."""
        with self._making:
            with self._lock:
                if self._turn != turn:
                    return None
            if voice.id not in self._made:
                self._made[voice.id] = self._worker.say(SAMPLE, voice.id)
            return self._made[voice.id]

    def _sound(self, speech: Speech, turn: int) -> None:
        with self._lock:
            if self._turn != turn:
                return
            self._sounding.add(turn)
        try:
            self._player.play(speech)
        finally:
            with self._lock:
                self._sounding.discard(turn)
                self._lock.notify_all()

    def _end_before(self, turn: int, within_s: float) -> bool:
        """End every sample older than `turn`, leaving a newer one alone. False when one still
        sounds after `within_s`."""
        until = time.monotonic() + within_s
        with self._lock:
            while any(older < turn for older in self._sounding):
                if time.monotonic() >= until:
                    return False
                self._player.stop()
                self._lock.wait(STOP_AGAIN_S)
        return True

    # --- the download --------------------------------------------------------------------

    def _fetch(self, stop: threading.Event) -> None:
        ended = Download()
        try:
            self._fetch_missing(stop)
        except DownloadStopped:
            pass
        except Exception as exc:
            ended = Download("failed", reason=_reason(exc))
            if ended.reason == "error":
                log.exception("voices_download_failed")
        with self._lock:
            if ended.state == "failed":  # how far it came
                ended.done, ended.total = self._download.done, self._download.total
            self._download = ended
        log.info("voices_download_ended", state=ended.state, reason=ended.reason)
        self._announce()

    def _fetch_missing(self, stop: threading.Event) -> None:
        missing = [s for s in self._catalog.specs if not is_ready(s, self._models_dir)]
        sizes = {spec.id: spec.size_mb * MB for spec in missing}
        fetched = dict.fromkeys(sizes, 0)

        def count() -> None:
            with self._lock:
                self._download.done = sum(fetched.values())
                self._download.total = sum(sizes.values())

        count()
        self._told_progress = self._clock()
        self._announce()
        for spec in missing:
            if stop.is_set():
                raise DownloadStopped("stopped")

            def progress(done: int, total: int, part: str = spec.id) -> None:
                fetched[part] = done
                sizes[part] = max(total or sizes[part], done)
                count()
                now = self._clock()
                if now - self._told_progress >= PROGRESS_EVERY_S:
                    self._told_progress = now
                    self._announce()

            self._ensure(spec, self._models_dir, progress=progress, stop=stop)
            fetched[spec.id] = sizes[spec.id]
            count()

    # --- helpers -------------------------------------------------------------------------

    def _known(self, voice_id: str) -> Voice | None:
        return next((v for v in self._catalog.voices if v.id == voice_id), None)

    def _ready(self) -> bool:
        return all(is_ready(spec, self._models_dir) for spec in self._catalog.specs)

    def _choose(self, talk: dict[str, str]) -> dict[str, Any]:
        """Save one of Talk's choices, already checked."""
        saved = self._change_settings(
            lambda s: s.model_copy(update={"talk": s.talk.model_copy(update=talk)})
        )
        log.info("talk_choice_set", saved=saved)
        self._announce()
        return {"ok": True} if saved else {"ok": False, "reason": "not_saved"}

    def _announce(self) -> None:
        """Send the whole state. Only one thread sends at a time, and it sends again when
        something changed meanwhile, so the last state the window hears is the true one. A
        failure follows the state that ends its sample, unless a newer press took over."""
        with self._lock:
            self._changed = True
            if self._announcing:
                return
            self._announcing = True
        while True:
            with self._lock:
                if not self._changed:
                    self._announcing = False
                    return
                self._changed = False
                failure, self._failure = self._failure, None
            try:
                self._emit("voice.state", self.state())
                if failure is not None:
                    turn, reason = failure
                    with self._lock:
                        latest = self._turn == turn
                    if latest:
                        self._emit("voice.failed", {"reason": reason})
            except Exception as exc:  # one lost state must not silence the later ones
                log.warning("voice_state_not_sent", error=type(exc).__name__)

    def _unload_when_idle(self) -> None:
        """Let the voice worker free its memory while nothing is said (BUILD.md §4.2)."""
        while not self._idle_stop.wait(self._idle_check):
            try:
                self._worker.stop_if_idle()
            except Exception as exc:
                log.warning("worker_not_released", error=type(exc).__name__)


def _reason(exc: Exception) -> Reason:
    """Why a download failed, for the window."""
    if isinstance(exc, DiskFull) or (isinstance(exc, OSError) and is_disk_full(exc)):
        return "disk"
    if isinstance(exc, ModelError | tarfile.TarError | EOFError):  # a wrong or cut-short file
        return "checksum"
    if isinstance(exc, urllib.error.HTTPError):  # a URLError, but the internet is there
        return "error"
    network = urllib.error.URLError | TimeoutError | ConnectionError | ssl.SSLError
    return "offline" if isinstance(exc, network) else "error"
