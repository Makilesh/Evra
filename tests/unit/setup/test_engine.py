import os
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from evra.config import LlmSettings
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import LlmUnavailable
from evra.setup.engine import (
    Engine,
    EngineFailed,
    ManagedOllama,
    OwnerOllama,
    kill_on_exit,
    listener_pid,
    listening_port,
    managed_env,
    owner_ollama_app,
)


class FakeProcess:
    def __init__(self, pid: int) -> None:
        self.pid = pid
        self.exit_code: int | None = None
        self.killed = False

    def poll(self) -> int | None:
        return self.exit_code

    def wait(self, timeout: float | None = None) -> int:
        return self.exit_code if self.exit_code is not None else 0

    def kill(self) -> None:
        self.killed = True
        self.exit_code = 1


class Launches:
    """Records each start (the command, its environment, its log file) and, as Ollama does,
    writes the port Windows gave it into the log: the next of `ports`."""

    def __init__(self, die_at_once: bool = False, ports: list[int] | None = None) -> None:
        self.calls: list[tuple[list[str], dict[str, str], Path]] = []
        self.processes: list[FakeProcess] = []
        self.die_at_once = die_at_once
        self.ports = list(ports or [52001, 52002, 52003, 52004])
        self.owners: dict[int, int] = {}  # port -> pid

    def __call__(self, args: list[str], env: dict[str, str], log_file: Path) -> FakeProcess:
        self.calls.append((args, env, log_file))
        process = FakeProcess(pid=4242 + len(self.processes))
        self.processes.append(process)
        log_file.parent.mkdir(parents=True, exist_ok=True)
        if self.die_at_once:
            process.exit_code = 1
            log_file.write_text("Error: something went wrong\n", encoding="utf-8")
            return process
        port = self.ports.pop(0)
        self.owners[port] = process.pid
        log_file.write_text(
            'time=2026-12-05T01:37:53.046+05:30 level=INFO source=routes.go:2007 msg="Ollama'
            ' cloud disabled: true"\n'
            "time=2026-12-05T01:37:53.047+05:30 level=INFO source=routes.go:2061"
            f' msg="Listening on 127.0.0.1:{port} (version 0.34.4)"\n',
            encoding="utf-8",
        )
        return process


class FakeAdmin:
    """Answers /api/version after `wakes_after` tries, as a server that is starting up."""

    tries: dict[str, int] = {}  # noqa: RUF012

    def __init__(self, url: str, wakes_after: int = 2) -> None:
        self.url = url
        self.wakes_after = wakes_after

    def version(self) -> str:
        FakeAdmin.tries[self.url] = FakeAdmin.tries.get(self.url, 0) + 1
        if FakeAdmin.tries[self.url] <= self.wakes_after:
            raise LlmUnavailable("starting")
        return "0.34.4"


def managed(
    tmp_path: Path,
    launches: Launches,
    *,
    admin: Callable[[str], Any] = FakeAdmin,
    owner: Callable[[int], int | None] | None = None,
) -> ManagedOllama:
    exe = tmp_path / "engine" / "ollama-0.34.4" / "ollama.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    return ManagedOllama(
        exe,
        tmp_path / "models" / "llm",
        tmp_path / "logs" / "ollama.log",
        launcher=launches,
        admin=admin,
        owner=owner or launches.owners.get,
        job=lambda process: None,
        sleep=lambda seconds: None,
    )


def test_starts_serve_on_a_port_of_its_own_with_its_own_store(tmp_path: Path) -> None:
    FakeAdmin.tries = {}
    launches = Launches()
    url = managed(tmp_path, launches).ensure_started()
    assert url == "http://127.0.0.1:52001"
    args, env, log_file = launches.calls[0]
    assert args == [str(tmp_path / "engine" / "ollama-0.34.4" / "ollama.exe"), "serve"]
    assert env["OLLAMA_HOST"] == "127.0.0.1:0"  # Windows picks the port as Ollama binds it
    assert env["OLLAMA_MODELS"] == str(tmp_path / "models" / "llm")
    assert env["OLLAMA_NO_CLOUD"] == "1"
    assert env["USERPROFILE"] == str(tmp_path / "engine" / "home")  # its key pair stays in Evra's
    assert (tmp_path / "engine" / "home").is_dir()
    assert log_file == tmp_path / "logs" / "ollama.log"
    assert (tmp_path / "models" / "llm").is_dir()


def test_a_running_server_is_used_again(tmp_path: Path) -> None:
    FakeAdmin.tries = {}
    launches = Launches()
    engine = managed(tmp_path, launches)
    assert engine.ensure_started() == engine.ensure_started()
    assert len(launches.calls) == 1


def test_a_server_that_died_is_started_again_on_a_new_port(tmp_path: Path) -> None:
    FakeAdmin.tries = {}
    launches = Launches()
    engine = managed(tmp_path, launches)
    engine.ensure_started()
    launches.processes[0].exit_code = 3  # crashed
    assert engine.ensure_started() == "http://127.0.0.1:52002"
    assert len(launches.calls) == 2


def test_a_server_that_exits_at_once_is_tried_again_then_given_up(tmp_path: Path) -> None:
    FakeAdmin.tries = {}
    launches = Launches(die_at_once=True)
    engine = managed(tmp_path, launches)
    with pytest.raises(EngineFailed):
        engine.ensure_started()
    assert len(launches.calls) == 2  # once more, in case the first met a passing problem
    assert isinstance(EngineFailed("x"), LlmUnavailable)  # the notes' "not running" path


def test_a_server_that_never_answers_is_killed(tmp_path: Path) -> None:
    class Silent:
        def __init__(self, url: str) -> None: ...

        def version(self) -> str:
            raise LlmUnavailable("silent")

    launches = Launches()
    engine = managed(tmp_path, launches, admin=Silent)
    with pytest.raises(EngineFailed):
        engine.ensure_started(ready_timeout_s=0.0)
    assert all(p.killed for p in launches.processes)


def test_not_installed(tmp_path: Path) -> None:
    engine = ManagedOllama(tmp_path / "missing.exe", tmp_path / "m", tmp_path / "l.log")
    assert not engine.installed
    with pytest.raises(EngineFailed):
        engine.ensure_started()


def test_stop_kills_it(tmp_path: Path) -> None:
    FakeAdmin.tries = {}
    launches = Launches()
    engine = managed(tmp_path, launches)
    engine.ensure_started()
    engine.stop()
    assert launches.processes[0].killed
    assert engine.url == ""


def test_a_port_another_program_listens_on_is_never_used(tmp_path: Path) -> None:
    FakeAdmin.tries = {}
    launches = Launches()
    engine = managed(tmp_path, launches, owner=lambda port: 999)  # not the server Evra started
    with pytest.raises(EngineFailed):
        engine.ensure_started()
    assert FakeAdmin.tries == {}  # nothing was sent to it
    assert all(p.killed for p in launches.processes)


def test_a_port_that_cannot_be_checked_is_not_used(tmp_path: Path) -> None:
    def unreadable(port: int) -> int | None:
        raise OSError("GetExtendedTcpTable failed: 87")

    FakeAdmin.tries = {}
    launches = Launches()
    with pytest.raises(EngineFailed):
        managed(tmp_path, launches, owner=unreadable).ensure_started()
    assert FakeAdmin.tries == {}


def test_the_port_comes_from_the_servers_log(tmp_path: Path) -> None:
    log_file = tmp_path / "ollama.log"
    assert listening_port(log_file) is None  # not started yet
    log_file.write_text('level=INFO msg="total blobs: 0"\n', encoding="utf-8")
    assert listening_port(log_file) is None  # not listening yet
    log_file.write_text('msg="Listening on 127.0.0.1:5331', encoding="utf-8")
    assert listening_port(log_file) is None  # a line still being written
    log_file.write_text('msg="Listening on 127.0.0.1:53311 (version 0.34.4)"\n', encoding="utf-8")
    assert listening_port(log_file) == 53311
    log_file.write_text('msg="Listening on 0.0.0.0:53311 (version 0.34.4)"\n', encoding="utf-8")
    assert listening_port(log_file) is None  # only ever the loopback address


def test_the_owners_ollama_settings_never_reach_evras_copy() -> None:
    env = managed_env(
        {
            "PATH": "C:/Windows",
            "OLLAMA_HOST": "0.0.0.0",
            "OLLAMA_ORIGINS": "*",
            "ollama_debug": "1",
        },
        models_dir=Path("D:/m"),
        home=Path("D:/e/home"),
    )
    assert env == {
        "PATH": "C:/Windows",
        "OLLAMA_HOST": "127.0.0.1:0",
        "OLLAMA_MODELS": str(Path("D:/m")),
        "OLLAMA_NO_CLOUD": "1",
        "OLLAMA_NOPRUNE": "1",
        "USERPROFILE": str(Path("D:/e/home")),
    }


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' TCP table")
def test_listener_pid_finds_this_process_listening() -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        assert listener_pid(port) == os.getpid()
    assert listener_pid(port) is None


def test_external_engine_uses_the_settings_address(tmp_path: Path) -> None:
    engine = Engine(None)
    provider = engine.provider(LlmSettings())
    assert isinstance(provider, OllamaProvider)
    assert engine.url(LlmSettings(ollama_url="http://127.0.0.1:11434")) == "http://127.0.0.1:11434"


def test_managed_engine_points_the_provider_at_its_copy(tmp_path: Path) -> None:
    FakeAdmin.tries = {}
    launches = Launches()
    engine = Engine(managed(tmp_path, launches))
    settings = LlmSettings(engine="managed")
    assert engine.url(settings) == "http://127.0.0.1:52001"
    provider = engine.provider(settings)
    assert isinstance(provider, OllamaProvider)
    assert len(launches.calls) == 1


def test_managed_engine_without_its_copy_is_not_running() -> None:
    with pytest.raises(EngineFailed):
        Engine(None).url(LlmSettings(engine="managed"))


@pytest.mark.skipif(sys.platform != "win32", reason="Windows job objects")
def test_a_child_in_the_job_dies_when_the_job_closes() -> None:
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    try:
        job = kill_on_exit(child)
        assert job is not None
        job.close()  # what Windows does when Evra exits, crash or not
        deadline = time.monotonic() + 10
        while child.poll() is None and time.monotonic() < deadline:
            threading.Event().wait(0.05)
        assert child.poll() is not None
    finally:
        if child.poll() is None:
            child.kill()


class OwnerServer:
    """The owner's Ollama at its address: down until `up` is set, then answering."""

    def __init__(self, up: bool = False, wakes_after: int | None = None) -> None:
        self.up = up
        self.wakes_after = wakes_after  # tries after a start before it answers
        self.tries = 0
        self.urls: list[str] = []

    def __call__(self, url: str) -> "OwnerServer":
        self.urls.append(url)
        return self

    def version(self) -> str:
        if not self.up and self.wakes_after is not None:
            self.tries += 1
            self.up = self.tries > self.wakes_after
        if not self.up:
            raise LlmUnavailable("down")
        return "0.34.4"


def owner_ollama(
    server: OwnerServer, app: Path | None, launched: list[Path], *, wake_on_launch: bool = True
) -> OwnerOllama:
    def launch(path: Path) -> None:
        launched.append(path)
        if wake_on_launch:
            server.wakes_after = 2

    clock = iter(range(10_000))
    return OwnerOllama(
        find=lambda: app,
        launch=launch,
        admin=server,
        clock=lambda: float(next(clock)),
        sleep=lambda seconds: None,
    )


URL = "http://127.0.0.1:11434"


def test_the_owners_ollama_already_answering_is_left_alone(tmp_path: Path) -> None:
    launched: list[Path] = []
    owner = owner_ollama(OwnerServer(up=True), tmp_path / "ollama app.exe", launched)
    assert owner.ensure_answering(URL) == "running"
    assert launched == []


def test_the_owners_ollama_is_started_by_its_own_app_and_waited_for(tmp_path: Path) -> None:
    launched: list[Path] = []
    server = OwnerServer()
    app = tmp_path / "ollama app.exe"
    owner = owner_ollama(server, app, launched)
    assert owner.can_start()
    assert owner.ensure_answering(URL, timeout_s=45) == "started"
    assert launched == [app]
    assert set(server.urls) == {URL}


def test_with_no_ollama_app_there_is_nothing_to_start() -> None:
    launched: list[Path] = []
    owner = owner_ollama(OwnerServer(), None, launched)
    assert not owner.can_start()
    assert owner.ensure_answering(URL) == "not_installed"
    assert launched == []


def test_an_owners_ollama_that_never_answers_says_so(tmp_path: Path) -> None:
    launched: list[Path] = []
    owner = owner_ollama(OwnerServer(), tmp_path / "ollama app.exe", launched, wake_on_launch=False)
    assert owner.ensure_answering(URL, timeout_s=5) == "no_answer"
    assert len(launched) == 1


def test_an_app_that_cannot_be_launched_says_so(tmp_path: Path) -> None:
    def refuse(path: Path) -> None:
        raise OSError("blocked")

    owner = OwnerOllama(
        find=lambda: tmp_path / "ollama app.exe",
        launch=refuse,
        admin=OwnerServer(),
        clock=lambda: 0.0,
        sleep=lambda seconds: None,
    )
    assert owner.ensure_answering(URL) == "failed"


def test_the_owners_app_is_found_where_ollamas_installer_puts_it(tmp_path: Path) -> None:
    assert owner_ollama_app({"LOCALAPPDATA": str(tmp_path)}) is None
    app = tmp_path / "Programs" / "Ollama" / "ollama app.exe"
    app.parent.mkdir(parents=True)
    app.write_bytes(b"MZ")
    assert owner_ollama_app({"LOCALAPPDATA": str(tmp_path)}) == app
    assert owner_ollama_app({}) is None


def test_the_engine_starts_the_owners_ollama_only_when_it_uses_theirs(tmp_path: Path) -> None:
    launched: list[Path] = []
    server = OwnerServer()
    engine = Engine(None, owner=owner_ollama(server, tmp_path / "ollama app.exe", launched))
    assert engine.can_start_owner(LlmSettings(engine="external"))
    assert engine.start_owner(LlmSettings(engine="external", ollama_url=URL)) == "started"
    assert not engine.can_start_owner(LlmSettings(engine="managed"))
    assert engine.start_owner(LlmSettings(engine="managed")) == "not_theirs"
    assert len(launched) == 1
