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
    free_port,
    kill_on_exit,
    managed_env,
)


class FakeProcess:
    def __init__(self) -> None:
        self.pid = 4242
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
    """Records each start: the command, its environment and its log file."""

    def __init__(self, die_at_once: bool = False) -> None:
        self.calls: list[tuple[list[str], dict[str, str], Path]] = []
        self.processes: list[FakeProcess] = []
        self.die_at_once = die_at_once

    def __call__(self, args: list[str], env: dict[str, str], log_file: Path) -> FakeProcess:
        self.calls.append((args, env, log_file))
        process = FakeProcess()
        if self.die_at_once:
            process.exit_code = 1
        self.processes.append(process)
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
    ports: list[int] | None = None,
) -> ManagedOllama:
    exe = tmp_path / "engine" / "ollama-0.34.4" / "ollama.exe"
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"MZ")
    left = list(ports or [52001, 52002, 52003, 52004])
    return ManagedOllama(
        exe,
        tmp_path / "models" / "llm",
        tmp_path / "logs" / "ollama.log",
        launcher=launches,
        admin=admin,
        port=lambda: left.pop(0),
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
    assert env["OLLAMA_HOST"] == "127.0.0.1:52001"
    assert env["OLLAMA_MODELS"] == str(tmp_path / "models" / "llm")
    assert env["OLLAMA_NO_CLOUD"] == "1"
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
    assert len(launches.calls) == 2  # once more on another port (the port may have been taken)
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


def test_the_owners_ollama_settings_never_reach_evras_copy() -> None:
    env = managed_env(
        {
            "PATH": "C:\\Windows",
            "OLLAMA_HOST": "0.0.0.0",
            "OLLAMA_ORIGINS": "*",
            "ollama_debug": "1",
        },
        port=52001,
        models_dir=Path("D:/m"),
    )
    assert env == {
        "PATH": "C:\\Windows",
        "OLLAMA_HOST": "127.0.0.1:52001",
        "OLLAMA_MODELS": str(Path("D:/m")),
        "OLLAMA_NO_CLOUD": "1",
    }


def test_free_port_is_a_port() -> None:
    assert 1024 <= free_port() <= 65535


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
