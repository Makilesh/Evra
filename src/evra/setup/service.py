"""First-run setup: check the PC, suggest a setup, download what it needs, check that it runs.

The window's setup page drives it through the bridge (`setup_*` calls) and hears it through
two events: `setup.state` (the whole run, whenever a step starts or ends) and
`setup.progress` (one step's bytes, a few times a second). Nothing is downloaded until the
owner chooses a setup and starts it. Downloads run on one thread; stopping keeps what was
fetched (the speech archive's part, the engine files already checked, Ollama's partial model
files), so starting again carries on.
"""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path
from typing import Any, Literal

import structlog

from evra.config import LlmSettings, Settings, SetupSettings
from evra.llm.admin import OllamaAdmin, PullFailed, version_at_least
from evra.llm.cancel import Cancel
from evra.llm.provider import EngineFailed, LlmCancelled, LlmError
from evra.modelstore import (
    DiskFull,
    DownloadStopped,
    ModelError,
    ensure_model,
    is_disk_full,
    is_ready,
)
from evra.paths import AppPaths
from evra.setup import hardware, verify
from evra.setup.catalog import Catalog, Profile
from evra.setup.engine import Engine, models_on_disk
from evra.setup.install import groups_for, install, installed_groups, remove_other_versions
from evra.setup.recommend import TRANSCRIPTS, Have, Option, lighter, options, recommend

log = structlog.get_logger(__name__)

StepKind = Literal["speech", "engine", "note_model", "embedding_model", "check"]
StepState = Literal["waiting", "active", "done", "failed"]
RunState = Literal["idle", "running", "stopping", "stopped", "failed", "done"]
Failure = Literal["network", "disk", "not_found", "engine", "damaged", "check", "busy", "error"]
LATER = "later"  # the owner put setup off: notes stay off until they set it up in Settings
PROGRESS_EVERY_S = 0.25
MB = 1_000_000
# A note model on the processor reads slowly: one pass of an hour-long call took 524 s on a
# laptop's (DECISIONS.md, first-run setup), and a question reads the whole call too. A slower PC
# must not time out where this one did not.
CPU_TIMEOUT_S = 1800.0
CPU_ASK_TIMEOUT_S = 900.0


@dataclass
class Step:
    id: str
    kind: StepKind
    model: str = ""
    state: StepState = "waiting"
    done: int = 0  # bytes
    total: int = 0  # bytes; 0 until known
    stage: str = ""  # "unpacking", "checking": after a download, before the step is done


@dataclass
class Check:
    hardware: hardware.Hardware
    free_mb: int
    engine_kind: Literal["external", "managed"]
    engine_available: bool  # Evra can run its own copy here (an x64 PC)
    found_version: str  # the owner's Ollama's version, "" when none answered
    found_usable: bool
    found_installed: bool  # Ollama is installed for this user, answering or not
    have: Have
    choices: list[Option]
    recommended: str

    def to_dict(self) -> dict[str, Any]:
        gpu = self.hardware.best_gpu()
        return {
            "pc": {
                "gpu": gpu.name if gpu else "",
                "gpu_vendor": gpu.vendor if gpu else "",
                "gpu_mb": gpu.vram_mb if gpu else 0,
                "ram_mb": self.hardware.ram_mb,
                "cores": self.hardware.cores,
                "free_mb": self.free_mb,
                "arch": self.hardware.arch,
            },
            "engine": {
                "kind": self.engine_kind,
                "available": self.engine_available,
                "found": self.found_version,
                "usable": self.found_usable,
                "installed": self.found_installed,
                "download_mb": self.have.engine_mb,  # 0 with the owner's Ollama, or once installed
            },
            "options": [asdict(o) for o in self.choices],
            "recommended": self.recommended,
            "speech_mb": self.have.speech_missing_mb,
        }


@dataclass
class Run:
    state: RunState = "idle"
    profile: str = ""
    steps: list[Step] = field(default_factory=list)
    failure: Failure | None = None
    result: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "state": self.state,
            "profile": self.profile,
            "steps": [asdict(s) for s in self.steps],
            "failure": self.failure,
            "result": self.result,
        }


class SetupService:
    def __init__(
        self,
        *,
        paths: AppPaths,
        catalog: Catalog,
        engine: Engine,
        settings: Callable[[], Settings],
        change_settings: Callable[[Callable[[Settings], Settings]], bool],
        emit: Callable[[str, Mapping[str, Any]], object],
        busy: Callable[[], bool] = lambda: False,
        probe: Callable[[], hardware.Hardware] = hardware.probe,
        free_mb: Callable[[Path], int] = hardware.free_mb,
        admin: Callable[[str], OllamaAdmin] = OllamaAdmin,
        check_speech: Callable[[Path], bool] = verify.check_speech,
        get_speech: Callable[..., Path] = ensure_model,
        install_engine: Callable[..., Path] = install,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._paths = paths
        self._catalog = catalog
        self._engine = engine
        self._settings = settings
        self._change_settings = change_settings
        self._emit = emit
        self._busy = busy
        self._probe = probe
        self._free_mb = free_mb
        self._admin = admin
        self._check_speech = check_speech
        self._get_speech_model = get_speech
        self._install_engine = install_engine
        self._clock = clock
        self._lock = threading.Lock()
        self._check: Check | None = None
        self._run = Run()
        self._stop = threading.Event()
        self._cancel: Cancel | None = None
        self._thread: threading.Thread | None = None
        self._last_progress: dict[str, float] = {}

    @property
    def engine_dir(self) -> Path:
        return self._paths.engine_dir

    # --- what the window asks ------------------------------------------------------------

    def state(self) -> dict[str, Any]:
        setup = self._settings().setup
        with self._lock:
            return {
                "done": setup.done,
                "profile": setup.profile,
                "run": self._run.to_dict(),
                "check": self._check.to_dict() if self._check else None,
            }

    def check(self) -> dict[str, Any]:
        """Look at the PC and at what it already has. Downloads nothing; takes a second or
        two (more when an Ollama of the owner's is slow to answer)."""
        found = self._look()
        with self._lock:
            self._check = found
        log.info(
            "setup_checked",
            recommended=found.recommended,
            engine=found.engine_kind,
            free_mb=found.free_mb,
        )
        return found.to_dict()

    def start(self, profile_id: str) -> dict[str, Any]:
        """Download and check what `profile_id` needs, on a thread of its own."""
        if self._busy():
            return {"ok": False, "reason": "busy"}
        with self._lock:
            if self._run.state in ("running", "stopping"):
                return {"ok": False, "reason": "running"}
        found = self._look()  # again: a stopped run may have fetched some of it already
        option = next((o for o in found.choices if o.id == profile_id), None)
        if option is None:
            return {"ok": False, "reason": "unknown"}
        if not option.fits_disk:
            return {"ok": False, "reason": "disk"}
        profile = self._catalog.profile(profile_id)
        with self._lock:
            if self._run.state in ("running", "stopping"):  # another start won the race
                return {"ok": False, "reason": "running"}
            self._check = found
            self._stop.clear()
            self._run = Run(state="running", profile=profile_id, steps=self._plan(found, profile))
            payload = self._run.to_dict()
            self._thread = threading.Thread(
                target=self._work, args=(found, profile), name="setup", daemon=True
            )
            self._thread.start()
        self._emit("setup.state", payload)
        log.info("setup_started", profile=profile_id, engine=found.engine_kind)
        return {"ok": True}

    def stop(self) -> dict[str, Any]:
        """Stop the downloads; what was fetched stays for the next start."""
        with self._lock:
            if self._run.state != "running":
                return {"ok": False}
            self._run.state = "stopping"
            self._stop.set()
            if self._cancel is not None:
                self._cancel.set()
            payload = self._run.to_dict()
        self._emit("setup.state", payload)
        return {"ok": True}

    def skip(self) -> dict[str, Any]:
        """Set up later: the app opens, recording works (its speech models download on the
        first recording), and notes stay off until the owner sets them up in Settings."""
        with self._lock:
            if self._run.state in ("running", "stopping"):
                return {"ok": False}
            found = self._check
        external = found is not None and found.engine_kind == "external"
        ok = self._change_settings(
            lambda s: s.model_copy(
                update={
                    "llm": s.llm.model_copy(
                        update={"engine": "external" if external else "managed"}
                    ),
                    "setup": SetupSettings(done=True, profile=LATER),
                }
            )
        )
        log.info("setup_skipped", saved=ok)
        return {"ok": ok}

    def wait(self, timeout_s: float | None = None) -> bool:
        """Wait for the run to end (the command line's setup). True when it has."""
        thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout_s)
            return not thread.is_alive()
        return True

    def shutdown(self, timeout_s: float = 5.0) -> None:
        self._stop.set()
        cancel = self._cancel
        if cancel is not None:
            cancel.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=timeout_s)

    def adopt_existing_install(self) -> bool:
        """An install from before first-run setup (its speech models are on disk) counts as
        set up as it is: its Ollama and models stay. True when it was marked so now."""
        settings = self._settings()
        if settings.setup.done:
            return False
        if not all(is_ready(spec, self._paths.models_dir) for spec in self._catalog.speech):
            return False
        log.info("setup_adopted_existing_install")
        return self._change_settings(
            lambda s: s.model_copy(update={"setup": SetupSettings(done=True, profile="")})
        )

    # --- looking at the PC ---------------------------------------------------------------

    def _look(self) -> Check:
        pc = self._probe()
        free = self._free_mb(self._paths.models_dir)
        settings = self._settings()
        found_version, usable, found_models = self._owners_ollama(settings.llm)
        available = pc.arch in ("x64", "")  # Ollama's x64 build; an Arm PC has no GPU path
        if settings.llm.engine == "managed" or not usable:
            kind: Literal["external", "managed"] = "managed"
        else:
            kind = "external"
        speech_missing = sum(
            spec.size_mb
            for spec in self._catalog.speech
            if not is_ready(spec, self._paths.models_dir)
        )
        engine_mb = engine_disk_mb = 0
        models: frozenset[str] = found_models if kind == "external" else frozenset()
        if kind == "managed" and available:
            release = self._catalog.engine.release
            wanted = {"core", *groups_for(pc.best_gpu())}
            missing = wanted - installed_groups(release, self.engine_dir)
            parts = [f for f in release.files if f.group in missing]
            engine_mb = -(-sum(f.packed for f in parts) // MB)
            engine_disk_mb = -(-sum(f.size for f in parts) // MB)
            models = self._managed_models()
        have = Have(speech_missing, engine_mb, engine_disk_mb, models)
        choices = options(self._catalog, pc, have, free)
        if kind == "managed" and not available:  # nothing to run the models on
            choices = [replace(o, runs_on=None) for o in choices]
        return Check(
            hardware=pc,
            free_mb=free,
            engine_kind=kind,
            engine_available=available,
            found_version=found_version,
            found_usable=usable,
            found_installed=_ollama_installed(),
            have=have,
            choices=choices,
            recommended=recommend(choices),
        )

    def _owners_ollama(self, llm: LlmSettings) -> tuple[str, bool, frozenset[str]]:
        """The version of an Ollama answering at the settings' address, whether Evra can use
        it, and the models it has."""
        try:
            admin = self._admin(llm.ollama_url)
            found = admin.version()
        except LlmError:
            return "", False, frozenset()
        if not version_at_least(found, self._catalog.engine.minimum):
            return found, False, frozenset()
        try:
            names = frozenset(m.name for m in admin.installed())
        except LlmError:
            names = frozenset()
        return found, True, names

    def _managed_models(self) -> frozenset[str]:
        """The models in Evra's own copy's folder, read from disk: the check never waits for
        the engine to start."""
        managed = self._engine.managed
        return models_on_disk(managed.models_dir) if managed is not None else frozenset()

    # --- the run -------------------------------------------------------------------------

    def _plan(self, found: Check, profile: Profile | None) -> list[Step]:
        steps: list[Step] = []
        if found.have.speech_missing_mb:
            steps.append(Step("speech", "speech", total=found.have.speech_missing_mb * MB))
        if profile is not None:
            if found.engine_kind == "managed" and found.have.engine_mb:
                steps.append(Step("engine", "engine", total=found.have.engine_mb * MB))
            wanted: tuple[tuple[StepKind, str], ...] = (
                ("note_model", profile.note_model),
                ("embedding_model", profile.embedding_model),
            )
            for kind, model in wanted:
                if model not in found.have.models and all(s.model != model for s in steps):
                    size = self._catalog.size_mb(model) * MB
                    steps.append(Step(f"model:{model}", kind, model=model, total=size))
        steps.append(Step("check", "check"))
        return steps

    def _work(self, found: Check, profile: Profile | None) -> None:
        try:
            for step in list(self._run.steps):
                if self._stop.is_set():
                    raise DownloadStopped("stopped")
                self._step_state(step, "active")
                if step.kind == "speech":
                    self._get_speech(step)
                elif step.kind == "engine":
                    self._get_engine(step, found)
                elif step.kind in ("note_model", "embedding_model"):
                    self._pull(step, found)
                else:
                    self._verify(step, found, profile)
                self._step_state(step, "done")
            if self._stop.is_set():
                raise DownloadStopped("stopped")
            self._apply(found, profile)
            self._end("done")
        except (DownloadStopped, LlmCancelled):
            self._end("stopped")
        except DiskFull:
            self._end("failed", "disk")
        except PullFailed as exc:
            self._end("failed", exc.reason)
        except EngineFailed:
            self._end("failed", "engine")
        except ModelError:  # a file failed its checksum: it was not kept
            self._end("failed", "damaged")
        except _CheckFailed:
            self._end("failed", "check")
        except OSError as exc:
            self._end("failed", "disk" if is_disk_full(exc) else "network")
        except LlmError:
            self._end("failed", "engine")
        except Exception:
            log.exception("setup_failed")
            self._end("failed", "error")

    def _get_speech(self, step: Step) -> None:
        """The speech models, one after another: the step's bytes are theirs together, each
        counted by its real size once its download says it (the catalogue's until then)."""
        missing = [s for s in self._catalog.speech if not is_ready(s, self._paths.models_dir)]
        before = 0
        for index, spec in enumerate(missing):
            later = sum(s.size_mb * MB for s in missing[index + 1 :])

            guess = spec.size_mb * MB

            def progress(
                done: int, total: int, before: int = before, later: int = later, guess: int = guess
            ) -> None:
                self._progress(step, before + done, before + (total or guess) + later)

            def stage(name: str) -> None:
                self._stage(step, "" if name == "downloading" else name)

            self._get_speech_model(
                spec, self._paths.models_dir, progress=progress, stop=self._stop, on_stage=stage
            )
            before = step.total - later if step.total else before + spec.size_mb * MB
            self._stage(step, "")

    def _get_engine(self, step: Step, found: Check) -> None:
        release = self._catalog.engine.release
        groups = groups_for(found.hardware.best_gpu())
        self._install_engine(
            release,
            groups,
            self.engine_dir,
            progress=lambda done, total: self._progress(step, done, total),
            stop=self._stop,
        )
        remove_other_versions(release, self.engine_dir)

    def _pull(self, step: Step, found: Check) -> None:
        cancel = Cancel()
        with self._lock:
            self._cancel = cancel
            if self._stop.is_set():
                cancel.set()
        try:
            url = self._ollama_url(found)
            self._admin(url).pull(
                step.model,
                lambda done, total: self._progress(step, done, total),
                cancel=cancel,
            )
        finally:
            with self._lock:
                self._cancel = None

    def _verify(self, step: Step, found: Check, profile: Profile | None) -> None:
        result: dict[str, Any] = {"speech": self._check_speech(self._paths.models_dir)}
        self._set_result(result)
        if not result["speech"]:
            raise _CheckFailed("speech")
        if profile is None:
            return
        llm = self._llm_for(found, profile)
        provider = self._engine.provider(llm)
        result["search"] = verify.check_embedding(provider, profile.embedding_model)
        self._set_result(result)
        notes = verify.check_notes(provider, profile.note_model, clock=self._clock)
        result["notes"] = notes.to_dict()
        if notes.ok and _expected_place(profile, found) == "gpu" and notes.place != "gpu":
            result["lighter"] = lighter(self._catalog, profile.id, found.hardware)
        self._set_result(result)
        if not (result["search"] and notes.ok):
            raise _CheckFailed("models")

    def _apply(self, found: Check, profile: Profile | None) -> None:
        profile_id = profile.id if profile is not None else TRANSCRIPTS

        def change(s: Settings) -> Settings:
            llm = self._llm_for(found, profile) if profile is not None else s.llm
            if profile is None:  # no AI model: the engine kind still says where to look later
                llm = llm.model_copy(update={"engine": found.engine_kind})
            return s.model_copy(
                update={"llm": llm, "setup": SetupSettings(done=True, profile=profile_id)}
            )

        if not self._change_settings(change):
            raise OSError("settings not saved")

    def _llm_for(self, found: Check, profile: Profile) -> LlmSettings:
        """The profile's settings, with the time a call may take where it runs on this PC."""
        base = self._settings().llm.model_copy(update={"engine": found.engine_kind})
        option = next((o for o in found.choices if o.id == profile.id), None)
        on_cpu = option is not None and option.runs_on == "cpu"
        default = LlmSettings()
        return profile.llm_settings(base).model_copy(
            update={
                "timeout_s": CPU_TIMEOUT_S if on_cpu else default.timeout_s,
                "ask_timeout_s": CPU_ASK_TIMEOUT_S if on_cpu else default.ask_timeout_s,
            }
        )

    def _ollama_url(self, found: Check) -> str:
        if found.engine_kind == "external":
            return self._settings().llm.ollama_url
        managed = self._engine.managed
        if managed is None:
            raise EngineFailed("the AI engine is not installed")
        return managed.ensure_started()

    # --- state and events ----------------------------------------------------------------

    def _step_state(self, step: Step, state: StepState) -> None:
        with self._lock:
            step.state = state
            if state == "done" and step.total:
                step.done = step.total
            payload = self._run.to_dict()
        self._emit("setup.state", payload)

    def _progress(self, step: Step, done: int, total: int | None = None) -> None:
        now = self._clock()
        with self._lock:
            step.done = done
            if total:
                step.total = total
            last = self._last_progress.get(step.id, -1.0)
            if now - last < PROGRESS_EVERY_S and done < step.total:
                return
            self._last_progress[step.id] = now
            payload = {"step": step.id, "done": step.done, "total": step.total}
        self._emit("setup.progress", payload)

    def _stage(self, step: Step, stage: str) -> None:
        with self._lock:
            if step.stage == stage:
                return
            step.stage = stage
            payload = self._run.to_dict()
        self._emit("setup.state", payload)

    def _set_result(self, result: dict[str, Any]) -> None:
        with self._lock:
            self._run.result = dict(result)

    def _end(self, state: RunState, failure: Failure | None = None) -> None:
        with self._lock:
            self._run.state = state
            self._run.failure = failure
            for step in self._run.steps:
                if step.state == "active":
                    step.state = "failed" if state == "failed" else "waiting"
            payload = self._run.to_dict()
        log.info("setup_ended", state=state, failure=failure)
        self._emit("setup.state", payload)


class _CheckFailed(Exception):
    pass


def _expected_place(profile: Profile, found: Check) -> Literal["gpu", "cpu"] | None:
    """Where the check before the downloads said the profile would run."""
    choice = next((o for o in found.choices if o.id == profile.id), None)
    return choice.runs_on if choice is not None else None


def _ollama_installed() -> bool:
    """Ollama's own installer puts it in the user's Programs folder."""
    local = os.environ.get("LOCALAPPDATA", "")
    return bool(local) and (Path(local) / "Programs" / "Ollama" / "ollama.exe").is_file()
