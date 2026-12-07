"""The AI engine the notes, questions and the Assistant run on: Ollama (BUILD.md D4).

Either the owner's own Ollama ("external": a server already answering at `llm.ollama_url`, as
before), or a copy Evra runs itself ("managed"): Ollama's official Windows build in Evra's data
folder, its models in Evra's models folder. The managed copy is `ollama serve` as a child
process, started when first needed (or at start-up, in the background), with the owner's
OLLAMA_* settings left out (so nothing, not even a debug setting, makes it log a prompt) and
Ollama's cloud models off. It is put in a Windows job object that closes with Evra, so it never
outlives Evra, even after a crash.

It listens on 127.0.0.1 only, on a port Windows picks as it binds (OLLAMA_HOST=127.0.0.1:0), so
no other program can take the port between a check and the start. Evra reads the port from the
server's log and, before sending it anything, checks with Windows that the process listening
there is the one it started (DECISIONS, "First-run setup").

Measured with Ollama 0.34.4 (`spikes/ollama_managed.py`, `spikes/ollama_port_zero.py`): the
server logs its port and answers /api/version within a second of the start; finding the GPUs
then takes about 17 s, which the first model load waits for.
"""

from __future__ import annotations

import os
import re
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Literal, Protocol

import structlog

from evra.config import LlmSettings
from evra.llm.admin import OllamaAdmin
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import EngineFailed, LlmError
from evra.paths import AppPaths
from evra.setup.install import EngineRelease

log = structlog.get_logger(__name__)

LOOPBACK = "127.0.0.1"
READY_TIMEOUT_S = (
    30.0  # it answers within a second (spike); a virus scan of a first start is slower
)
POLL_S = 0.1
STARTS_PER_TRY = 2  # a second start, in case the first met a passing problem
LOG_HEAD = 64 * 1024  # Ollama names its port in the first few lines of its log
# routes.go: slog.Info(fmt.Sprintf("Listening on %s (version %s)", ln.Addr(), version.Version))
LISTENING = re.compile(rb"Listening on 127\.0\.0\.1:(\d{1,5}) ")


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


def managed_env(base: Mapping[str, str], *, models_dir: Path, home: Path) -> dict[str, str]:
    """The child's environment: this process's, minus every OLLAMA_* setting the owner may
    have made for their own Ollama (its host, origins, model folder, debug logging...), plus
    Evra's: loopback on a port Windows picks, Evra's model folder, no cloud (no calls to
    ollama.com but model downloads), downloads kept across restarts (Ollama otherwise deletes
    a part over an hour old when it starts), and a home folder of its own, so the key pair
    Ollama writes on its first start stays in Evra's data folder."""
    env = {key: value for key, value in base.items() if not key.upper().startswith("OLLAMA_")}
    env["OLLAMA_HOST"] = f"{LOOPBACK}:0"
    env["OLLAMA_MODELS"] = str(models_dir)
    env["OLLAMA_NO_CLOUD"] = "1"
    env["OLLAMA_NOPRUNE"] = "1"
    env["USERPROFILE"] = str(home)  # Go's os.UserHomeDir on Windows; Windows' own APIs ignore it
    return env


def listening_port(log_file: Path) -> int | None:
    """The port the server says it listens on, from the start of its log; None until it says."""
    try:
        with log_file.open("rb") as f:
            head = f.read(LOG_HEAD)
    except OSError:
        return None
    match = LISTENING.search(head)
    return int(match.group(1)) if match else None


def models_on_disk(models_dir: Path) -> frozenset[str]:
    """The models in an Ollama models folder, read from their manifests (what Ollama itself
    lists at /api/tags), without starting it. A pull writes the manifest last, so a model whose
    download did not finish is not listed. Names as Ollama gives them: "gemma4:12b", or
    "owner/model:tag" outside the library."""
    root = models_dir / "manifests" / "registry.ollama.ai"
    if not root.is_dir():
        return frozenset()
    names: set[str] = set()
    for manifest in root.glob("*/*/*"):
        if manifest.is_file():
            namespace, model, tag = manifest.parts[-3:]
            names.add(f"{model}:{tag}" if namespace == "library" else f"{namespace}/{model}:{tag}")
    return frozenset(names)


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
        home: Path | None = None,
        launcher: Launcher = launch,
        admin: Callable[[str], Any] = OllamaAdmin,
        owner: Callable[[int], int | None] = lambda port: listener_pid(port),
        job: Callable[[Any], Job | None] = kill_on_exit,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._exe = exe
        self._models_dir = models_dir
        self._log_file = log_file
        self._home = home or exe.parent.parent / "home"  # engine/home, beside the versions
        self._launch = launcher
        self._admin = admin
        self._owner = owner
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
    def models_dir(self) -> Path:
        return self._models_dir

    @property
    def url(self) -> str:
        """The running server's address; "" when it is not running."""
        return self._url if self._process is not None and self._process.poll() is None else ""

    def ensure_started(self, *, ready_timeout_s: float = READY_TIMEOUT_S) -> str:
        """The running server's address, after starting it if it is not running (again, if it
        stopped). EngineFailed when it is not installed or does not answer."""
        with self._lock:
            if self._process is not None and self._process.poll() is None and self._url:
                return self._url
            if not self.installed:
                raise EngineFailed("the AI engine is not installed")
            self._end()  # a server that stopped: let go of it
            for _ in range(STARTS_PER_TRY):
                if self._start(ready_timeout_s):
                    return self._url
            raise EngineFailed("the AI engine did not start")

    def _start(self, ready_timeout_s: float) -> bool:
        self._models_dir.mkdir(parents=True, exist_ok=True)
        self._home.mkdir(parents=True, exist_ok=True)
        env = managed_env(os.environ, models_dir=self._models_dir, home=self._home)
        process = self._launch([str(self._exe), "serve"], env, self._log_file)
        self._process = process
        try:
            self._job = self._job_for(process)
        except OSError as exc:  # the server still runs; it may outlive a crash of Evra
            log.warning("engine_job_failed", error=type(exc).__name__)
        url = self._wait_until_ready(process, self._clock() + ready_timeout_s)
        if url:
            self._url = url
            return True
        self._end()
        return False

    def _wait_until_ready(self, process: Process, deadline: float) -> str:
        """The server's address once it listens on a port of its own and answers; "" when it
        exits, does not answer by `deadline`, or the port turns out to be another program's."""
        port: int | None = None
        admin: Any = None
        while process.poll() is None:
            if port is None and (port := listening_port(self._log_file)) is not None:
                if not self._listens_on(port, process):
                    return ""
                admin = self._admin(f"http://{LOOPBACK}:{port}")
            if admin is not None:
                try:
                    version = admin.version()
                except LlmError:
                    pass
                else:
                    log.info("engine_started", port=port, version=version)
                    return f"http://{LOOPBACK}:{port}"
            if self._clock() >= deadline:
                log.warning("engine_silent", port=port)
                return ""
            self._sleep(POLL_S)
        log.warning("engine_exited", code=process.poll())
        return ""

    def _listens_on(self, port: int, process: Process) -> bool:
        """Whether `process` is the program listening on 127.0.0.1:`port`: Evra sends meeting
        text to this address, so it must be the server it started and no other."""
        try:
            owner = self._owner(port)
        except OSError as exc:
            log.warning("engine_port_unchecked", port=port, error=type(exc).__name__)
            return False
        if owner != process.pid:
            log.warning("engine_port_not_its_own", port=port, owner=owner, pid=process.pid)
            return False
        return True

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


ENGINE_LOG = "ollama.log"


OWNER_READY_S = (
    45.0  # the owner's tray app answered 16.9 s after its start (spikes/ollama_app_start.py)
)
OwnerStart = Literal["running", "started", "not_installed", "no_answer", "failed", "not_theirs"]


def owner_ollama_app(env: Mapping[str, str] = os.environ) -> Path | None:
    """The owner's own Ollama tray app, where Ollama's installer puts it; None when it isn't
    there."""
    local = env.get("LOCALAPPDATA", "")
    app = Path(local) / "Programs" / "Ollama" / "ollama app.exe"
    return app if local and app.is_file() else None


def launch_detached(app: Path) -> None:
    """Start the owner's tray app on its own: it is theirs, so it stays out of Evra's job object,
    keeps the owner's own environment and outlives Evra."""
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    subprocess.Popen(
        [str(app)],
        cwd=app.parent,
        creationflags=flags,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


class OwnerOllama:
    """The Ollama the owner installed: started by its own tray app when it isn't answering, as
    the owner would from the Start menu. Evra never stops it."""

    def __init__(
        self,
        *,
        find: Callable[[], Path | None] = owner_ollama_app,
        launch: Callable[[Path], None] = launch_detached,
        admin: Callable[[str], Any] = OllamaAdmin,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._find = find
        self._launch = launch
        self._admin = admin
        self._clock = clock
        self._sleep = sleep
        self._lock = threading.Lock()  # one start at a time; a second caller waits for it

    def can_start(self) -> bool:
        return self._find() is not None

    def ensure_answering(self, url: str, *, timeout_s: float = OWNER_READY_S) -> OwnerStart:
        """ "running" when it answers already, "started" once it answers after its app started;
        else why not."""
        with self._lock:
            if self._answers(url):
                return "running"
            app = self._find()
            if app is None:
                return "not_installed"
            try:
                self._launch(app)
            except OSError as exc:
                log.warning("owner_ollama_not_launched", error=type(exc).__name__)
                return "failed"
            log.info("owner_ollama_launched")
            deadline = self._clock() + timeout_s
            while self._clock() < deadline:
                if self._answers(url):
                    log.info("owner_ollama_answering")
                    return "started"
                self._sleep(0.5)
            log.warning("owner_ollama_no_answer", waited_s=timeout_s)
            return "no_answer"

    def _answers(self, url: str) -> bool:
        try:
            self._admin(url).version()
        except LlmError:
            return False
        return True


class Engine:
    """What the services use to reach Ollama: the owner's, or Evra's own copy."""

    def __init__(self, managed: ManagedOllama | None, *, owner: OwnerOllama | None = None) -> None:
        self._managed = managed
        self._owner = owner or OwnerOllama()

    def can_start_owner(self, settings: LlmSettings) -> bool:
        """The settings use the owner's Ollama, and its app is on this PC to start it."""
        return settings.engine == "external" and self._owner.can_start()

    def start_owner(self, settings: LlmSettings) -> OwnerStart:
        """Start the owner's Ollama if it isn't answering, and wait for it ("not_theirs" when the
        settings use Evra's own copy, which starts itself)."""
        if settings.engine != "external":
            return "not_theirs"
        return self._owner.ensure_answering(settings.ollama_url)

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


def app_engine(paths: AppPaths) -> Engine:
    """The Engine of the shipped catalogue's release: for the commands that run without the
    window. Evra's own copy, when the settings use it, starts for the command and ends with it
    (the job object)."""
    from evra.setup.catalog import load  # the catalogue reads the engine's manifest

    return engine_for(paths, load().engine.release)


def engine_for(paths: AppPaths, release: EngineRelease) -> Engine:
    """The app's Engine: the owner's Ollama, or Evra's copy of `release` in the data folder
    (once first-run setup has installed it), with its models and its log in Evra's folders."""
    managed = ManagedOllama(
        release.exe(paths.engine_dir), paths.llm_models_dir, paths.log_dir / ENGINE_LOG
    )
    return Engine(managed)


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


def listener_pid(port: int) -> int | None:
    """The process a connection to 127.0.0.1:`port` reaches, by Windows' table of listening
    TCP sockets (GetExtendedTcpTable, TCP_TABLE_OWNER_PID_LISTENER): the socket bound to
    127.0.0.1 itself if there is one (Windows prefers it), else one bound to every address.
    None when nobody listens there, or off Windows. OSError when the table cannot be read."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes

    class Row(ctypes.Structure):  # MIB_TCPROW_OWNER_PID
        _fields_ = [
            ("dwState", wintypes.DWORD),
            ("dwLocalAddr", wintypes.DWORD),
            ("dwLocalPort", wintypes.DWORD),
            ("dwRemoteAddr", wintypes.DWORD),
            ("dwRemotePort", wintypes.DWORD),
            ("dwOwningPid", wintypes.DWORD),
        ]

    af_inet, tcp_table_owner_pid_listener, no_error, insufficient_buffer = 2, 3, 0, 122
    get_table = ctypes.WinDLL("iphlpapi").GetExtendedTcpTable
    get_table.argtypes = [
        wintypes.LPVOID,
        ctypes.POINTER(wintypes.DWORD),
        wintypes.BOOL,
        wintypes.ULONG,
        ctypes.c_int,
        wintypes.ULONG,
    ]
    get_table.restype = wintypes.DWORD
    size = wintypes.DWORD(0)
    result = insufficient_buffer
    buffer = ctypes.create_string_buffer(0)
    for _ in range(4):  # the table can grow between the size call and the read
        buffer = ctypes.create_string_buffer(max(size.value, 4))
        result = get_table(
            buffer, ctypes.byref(size), False, af_inet, tcp_table_owner_pid_listener, 0
        )
        if result != insufficient_buffer:
            break
    if result != no_error:
        raise OSError(f"GetExtendedTcpTable failed: {result}")
    count = wintypes.DWORD.from_buffer(buffer).value
    rows = (Row * count).from_buffer(buffer, ctypes.sizeof(wintypes.DWORD))
    loopback = int.from_bytes(socket.inet_aton(LOOPBACK), "little")
    owners = {
        row.dwLocalAddr: int(row.dwOwningPid)
        for row in rows
        if socket.ntohs(row.dwLocalPort & 0xFFFF) == port and row.dwLocalAddr in (loopback, 0)
    }
    return owners.get(loopback, owners.get(0))
