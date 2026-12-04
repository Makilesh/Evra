"""The AI engine the notes, questions and the Assistant run on: Ollama (BUILD.md D4).

Either the owner's own Ollama ("external": a server already answering at `llm.ollama_url`, as
before), or a copy Evra runs itself ("managed"): Ollama's official Windows build in Evra's data
folder, its models in Evra's models folder. The managed copy is `ollama serve` as a child
process, started when first needed (or at start-up, in the background), on a port of its own on
127.0.0.1, with the owner's OLLAMA_* settings left out and Ollama's cloud models off. It is put
in a Windows job object that closes with Evra, so it never outlives Evra, even after a crash.
The listener is Ollama's, bound to the loopback address only (DECISIONS, "First-run setup").

Measured with Ollama 0.34.4 (`spikes/ollama_managed.py`): /api/version answers as soon as the
server starts; finding the GPUs then takes about 17 s, which the first model load waits for.
"""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

import structlog

from evra.config import LlmSettings
from evra.llm.admin import OllamaAdmin
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import LlmError, LlmUnavailable

log = structlog.get_logger(__name__)

LOOPBACK = "127.0.0.1"
READY_TIMEOUT_S = 30.0  # /api/version answers within a second of the start (spike)
POLL_S = 0.25
STARTS_PER_TRY = 2  # a second start on a new port, in case another program took the first


class EngineFailed(LlmUnavailable):
    """Evra's copy of Ollama is not installed, or did not start. Seen by the notes and the
    Assistant as any Ollama that is not running."""


class Process(Protocol):
    pid: int

    def poll(self) -> int | None: ...

    def wait(self, timeout: float | None = None) -> int: ...

    def kill(self) -> None: ...


Launcher = Callable[[list[str], dict[str, str], Path], Process]


def launch(args: list[str], env: dict[str, str], log_file: Path) -> Process:
    """Start the server with no window; its output goes to `log_file` (counts and timings at
    Ollama's default level, never a prompt or a reply), replaced at each start."""
    log_file.parent.mkdir(parents=True, exist_ok=True)
    with log_file.open("wb") as out:
        return subprocess.Popen(
            args,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=out,
            stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )


def free_port() -> int:
    """A port no program is listening on now, on the loopback address."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((LOOPBACK, 0))
        port: int = probe.getsockname()[1]
        return port


def managed_env(base: Mapping[str, str], *, port: int, models_dir: Path) -> dict[str, str]:
    """The child's environment: this process's, minus every OLLAMA_* setting the owner may
    have made for their own Ollama (its host, origins, model folder...), plus Evra's."""
    env = {key: value for key, value in base.items() if not key.upper().startswith("OLLAMA_")}
    env["OLLAMA_HOST"] = f"{LOOPBACK}:{port}"
    env["OLLAMA_MODELS"] = str(models_dir)
    env["OLLAMA_NO_CLOUD"] = "1"
    return env


class Job(Protocol):
    def close(self) -> None: ...


def kill_on_exit(process: Any) -> Job | None:
    """Put `process` in a job object that kills it, and everything it starts, when the job's
    last handle closes: when Evra exits, however it exits. None off Windows."""
    if sys.platform != "win32":
        return None
    return _WindowsJob(int(process.pid))


class ManagedOllama:
    """Evra's own copy of Ollama: one `ollama serve`, started on demand and kept running."""

    def __init__(
        self,
        exe: Path,
        models_dir: Path,
        log_file: Path,
        *,
        launcher: Launcher = launch,
        admin: Callable[[str], Any] = OllamaAdmin,
        port: Callable[[], int] = free_port,
        job: Callable[[Any], Job | None] = kill_on_exit,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._exe = exe
        self._models_dir = models_dir
        self._log_file = log_file
        self._launch = launcher
        self._admin = admin
        self._port = port
        self._job_for = job
        self._sleep = sleep
        self._clock = clock
        self._lock = threading.Lock()
        self._process: Process | None = None
        self._job: Job | None = None
        self._url = ""

    @property
    def installed(self) -> bool:
        return self._exe.is_file()

    @property
    def url(self) -> str:
        """The running server's address; "" when it is not running."""
        return self._url if self._process is not None and self._process.poll() is None else ""

    def ensure_started(self, *, ready_timeout_s: float = READY_TIMEOUT_S) -> str:
        """The running server's address, after starting it if it is not running (again, if it
        stopped). EngineFailed when it is not installed or does not answer."""
        with self._lock:
            if self._process is not None and self._process.poll() is None:
                return self._url
            if not self.installed:
                raise EngineFailed("the AI engine is not installed")
            self._end()  # a server that stopped: let go of it
            for _ in range(STARTS_PER_TRY):
                if self._start(ready_timeout_s):
                    return self._url
            raise EngineFailed("the AI engine did not start")

    def _start(self, ready_timeout_s: float) -> bool:
        port = self._port()
        self._models_dir.mkdir(parents=True, exist_ok=True)
        env = managed_env(os.environ, port=port, models_dir=self._models_dir)
        process = self._launch([str(self._exe), "serve"], env, self._log_file)
        self._process, self._url = process, f"http://{LOOPBACK}:{port}"
        try:
            self._job = self._job_for(process)
        except OSError as exc:  # the server still runs; it may outlive a crash of Evra
            log.warning("engine_job_failed", error=type(exc).__name__)
        admin = self._admin(self._url)
        deadline = self._clock() + ready_timeout_s
        while True:
            if process.poll() is not None:
                log.warning("engine_exited", code=process.poll(), port=port)
                break
            try:
                version = admin.version()
            except LlmError:
                if self._clock() >= deadline:
                    log.warning("engine_silent", port=port)
                    break
                self._sleep(POLL_S)
                continue
            log.info("engine_started", port=port, version=version)
            return True
        self._end()
        return False

    def stop(self) -> None:
        with self._lock:
            self._end()

    def _end(self) -> None:
        process, self._process, self._url = self._process, None, ""
        job, self._job = self._job, None
        if process is not None and process.poll() is None:
            process.kill()  # Ollama keeps nothing in memory that a kill would lose
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                log.warning("engine_still_running", pid=process.pid)
        if job is not None:
            job.close()  # ends the model runners Ollama started too


class Engine:
    """What the services use to reach Ollama: the owner's, or Evra's own copy."""

    def __init__(self, managed: ManagedOllama | None) -> None:
        self._managed = managed

    @property
    def managed(self) -> ManagedOllama | None:
        return self._managed

    def url(self, settings: LlmSettings) -> str:
        """Where Ollama answers for these settings, starting Evra's copy if it uses that."""
        if settings.engine == "external":
            return settings.ollama_url
        if self._managed is None:
            raise EngineFailed("the AI engine is not installed")
        return self._managed.ensure_started()

    def provider(self, settings: LlmSettings) -> OllamaProvider:
        """The services' provider factory: the settings' Ollama, or Evra's copy."""
        if settings.engine == "managed":
            settings = settings.model_copy(update={"ollama_url": self.url(settings)})
        return OllamaProvider(settings)

    def admin(self, settings: LlmSettings) -> OllamaAdmin:
        return OllamaAdmin(self.url(settings))

    def start_in_background(self, settings: LlmSettings) -> None:
        """Start Evra's copy now, so the first note does not wait for it. Nothing to do for the
        owner's Ollama, or when the copy is not installed yet (first-run setup installs it)."""
        managed = self._managed
        if settings.engine != "managed" or managed is None or not managed.installed:
            return

        def start() -> None:
            try:
                managed.ensure_started()
            except EngineFailed:
                log.warning("engine_not_started")

        threading.Thread(target=start, name="engine-start", daemon=True).start()

    def stop(self) -> None:
        if self._managed is not None:
            self._managed.stop()


class _WindowsJob:
    """A job object with JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE holding one process (and the
    processes it starts, which join the job). Evra holds the only handle, so Windows ends them
    when Evra exits; `close()` ends them now."""

    def __init__(self, pid: int) -> None:
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.CreateJobObjectW.restype = wintypes.HANDLE
        kernel32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
        kernel32.SetInformationJobObject.argtypes = [
            wintypes.HANDLE,
            ctypes.c_int,
            wintypes.LPVOID,
            wintypes.DWORD,
        ]
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

        class BasicLimits(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class IoCounters(ctypes.Structure):
            _fields_ = [
                (name, ctypes.c_uint64)
                for name in ("Read", "Write", "Other", "ReadBytes", "WriteBytes", "OtherBytes")
            ]

        class ExtendedLimits(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", BasicLimits),
                ("IoInfo", IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        kill_on_job_close = 0x2000
        extended_limit_information = 9
        process_set_quota, process_terminate = 0x0100, 0x0001
        self._kernel32 = kernel32
        self._handle = kernel32.CreateJobObjectW(None, None)
        if not self._handle:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            limits = ExtendedLimits()
            limits.BasicLimitInformation.LimitFlags = kill_on_job_close
            if not kernel32.SetInformationJobObject(
                self._handle,
                extended_limit_information,
                ctypes.byref(limits),
                ctypes.sizeof(limits),
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            process = kernel32.OpenProcess(process_set_quota | process_terminate, False, pid)
            if not process:
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                if not kernel32.AssignProcessToJobObject(self._handle, process):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:
                kernel32.CloseHandle(process)
        except OSError:
            self.close()
            raise

    def close(self) -> None:
        handle, self._handle = self._handle, None
        if handle:
            self._kernel32.CloseHandle(handle)
