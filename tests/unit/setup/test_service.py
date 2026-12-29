import json
import threading
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from evra.config import NO_MODEL_SETUPS, LlmSettings, Settings, SetupSettings
from evra.llm.admin import InstalledModel, PullFailed
from evra.llm.cancel import Cancel
from evra.llm.provider import ChatMessage, ChatResult, LlmCancelled, LlmUnavailable
from evra.modelstore import MARKER, DiskFull, ModelError, ModelSpec
from evra.paths import AppPaths
from evra.setup.catalog import Catalog, LlmModel, Profile, load
from evra.setup.hardware import Gpu, Hardware
from evra.setup.recommend import TRANSCRIPTS
from evra.setup.service import LATER, SetupService

SHIPPED = load()
SPEECH = ModelSpec("speech-1", "https://example.invalid/s.onnx", None, "MIT", (), 10, "")


def catalogue() -> Catalog:
    return Catalog(
        speech=(SPEECH,),
        engine=SHIPPED.engine,
        llm_models={
            "big:1": LlmModel("big:1", 8_000, "Apache-2.0", ""),
            "small:1": LlmModel("small:1", 3_000, "Apache-2.0", ""),
            "embed:1": LlmModel("embed:1", 600, "Apache-2.0", ""),
        },
        profiles=(
            Profile("big", "big:1", "embed:1", 32768, 28400, gpu_mb=10_000, ram_mb=0),
            Profile("small", "small:1", "embed:1", 32768, 28400, gpu_mb=5_000, ram_mb=14_000),
        ),
    )


def pc(vram: int = 12_227) -> Hardware:
    gpus = (Gpu("RTX", "nvidia", vram, False, "591.44", "12.0"),) if vram else ()
    return Hardware("x64", 26100, "CPU", 8, 16, True, 32_000, gpus)


class FakeProvider:
    def __init__(self, share: float = 1.0) -> None:
        self.share = share

    def load(self, model: str) -> None: ...

    def gpu_share(self, model: str) -> float | None:
        return self.share

    def chat_json(
        self, model: str, messages: Sequence[ChatMessage], schema: Any, **_: Any
    ) -> ChatResult:
        return ChatResult(json.dumps({"ready": True}), 20, 6, 0.2, False)

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0, 0.0] for _ in texts]


class FakeManaged:
    def __init__(self, models_dir: Path) -> None:
        self.models_dir = models_dir
        self.installed = False
        self.started = 0

    def ensure_started(self, *, ready_timeout_s: float = 0.0) -> str:
        self.started += 1
        return "http://127.0.0.1:50001"


class FakeEngine:
    def __init__(self, models_dir: Path, share: float = 1.0) -> None:
        self.managed = FakeManaged(models_dir)
        self.provider_settings: list[LlmSettings] = []
        self.share = share

    def provider(self, settings: LlmSettings) -> FakeProvider:
        self.provider_settings.append(settings)
        return FakeProvider(self.share)


class FakeAdmin:
    """The owner's Ollama at 11434 (`owner_version`, "" when none answers) and Evra's own copy."""

    def __init__(self, world: "World", url: str) -> None:
        self.world = world
        self.url = url

    def version(self) -> str:
        if not self.world.owner_version:
            raise LlmUnavailable("nothing answers")
        return self.world.owner_version

    def installed(self) -> list[InstalledModel]:
        return [InstalledModel(name, 1) for name in sorted(self.world.owner_models)]

    def pull(
        self,
        model: str,
        on_progress: Callable[[int, int], None] | None = None,
        *,
        cancel: Cancel | None = None,
    ) -> None:
        self.world.pulls.append((self.url, model))
        if self.world.pull_failure:
            raise PullFailed(model, self.world.pull_failure)  # type: ignore[arg-type]
        if self.world.pull_blocks:
            self.world.pull_started.set()
            assert cancel is not None
            while not cancel.is_set():
                threading.Event().wait(0.01)
            raise LlmCancelled()
        if on_progress:
            for done in (0, 500, 1000):
                on_progress(done, 1000)


class World:
    def __init__(self, tmp_path: Path) -> None:
        self.paths = AppPaths(tmp_path / "data", tmp_path / "config", tmp_path / "logs")
        self.settings = Settings()
        self.saved: list[Settings] = []
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.owner_version = ""
        self.owner_models: set[str] = set()
        self.pulls: list[tuple[str, str]] = []
        self.pull_failure = ""
        self.pull_blocks = False
        self.pull_started = threading.Event()
        self.speech_ok = True
        self.speech_fetches: list[str] = []
        self.installs: list[tuple[str, ...]] = []
        self.install_error: Exception | None = None
        self.free_mb = 500_000
        self.busy = False
        self.hardware = pc()
        self.engine = FakeEngine(self.paths.models_dir / "llm")
        self.now = 0.0

    def change(self, change: Callable[[Settings], Settings]) -> bool:
        self.settings = change(self.settings)
        self.saved.append(self.settings)
        return True

    def emit(self, name: str, payload: Mapping[str, Any]) -> None:
        self.events.append((name, dict(payload)))

    def get_speech(self, spec: ModelSpec, models_dir: Path, **kwargs: Any) -> Path:
        self.speech_fetches.append(spec.id)
        kwargs["progress"](spec.size_mb * 1_000_000, spec.size_mb * 1_000_000)
        have_speech(models_dir)
        return models_dir / spec.id

    def install(self, release: Any, groups: Sequence[str], engine_dir: Path, **kwargs: Any) -> Path:
        if self.install_error:
            raise self.install_error
        self.installs.append(tuple(groups))
        kwargs["progress"](10, 10)
        return engine_dir

    def clock(self) -> float:
        self.now += 1.0
        return self.now

    def service(self) -> SetupService:
        return SetupService(
            paths=self.paths,
            catalog=catalogue(),
            engine=self.engine,  # type: ignore[arg-type]
            settings=lambda: self.settings,
            change_settings=self.change,
            emit=self.emit,
            busy=lambda: self.busy,
            probe=lambda: self.hardware,
            free_mb=lambda _: self.free_mb,
            admin=lambda url: FakeAdmin(self, url),  # type: ignore[arg-type,return-value]
            check_speech=lambda _: self.speech_ok,
            get_speech=self.get_speech,
            install_engine=self.install,
            clock=self.clock,
        )

    def states(self) -> list[str]:
        return [p["state"] for name, p in self.events if name == "setup.state"]


def have_speech(models_dir: Path) -> None:
    (models_dir / SPEECH.id).mkdir(parents=True, exist_ok=True)
    (models_dir / SPEECH.id / MARKER).write_text("{}", encoding="utf-8")


@pytest.fixture
def world(tmp_path: Path) -> World:
    return World(tmp_path)


def run(world: World, profile: str) -> SetupService:
    service = world.service()
    assert service.start(profile) == {"ok": True}
    assert service.wait(10)
    return service


def test_the_check_suggests_a_setup_and_downloads_nothing(world: World) -> None:
    found = world.service().check()
    assert found["recommended"] == "big"
    engine = found["engine"]
    assert (engine["kind"], engine["available"], engine["found"], engine["usable"]) == (
        "managed",
        True,
        "",
        False,
    )
    parts = [f for f in SHIPPED.engine.release.files if f.group in ("core", "vulkan", "cuda_v13")]
    engine_mb = -(-sum(f.packed for f in parts) // 1_000_000)
    assert 500 < engine_mb < 600  # an RTX 50 card: CUDA 13 only, not the whole 1.46 GB zip
    assert engine["download_mb"] == engine_mb  # the page names the engine's own download
    big = found["options"][0]
    assert big["download_mb"] == 10 + engine_mb + 8_000 + 600  # speech, engine, both models
    assert found["pc"]["gpu"] == "RTX" and found["speech_mb"] == 10
    assert not world.pulls and not world.installs and not world.speech_fetches
    assert world.engine.managed.started == 0  # the engine is not started to look


def test_a_full_run_downloads_checks_and_saves_the_setup(world: World) -> None:
    run(world, "big")
    assert world.speech_fetches == ["speech-1"]
    assert world.installs == [("vulkan", "cuda_v13")]
    assert world.pulls == [
        ("http://127.0.0.1:50001", "big:1"),
        ("http://127.0.0.1:50001", "embed:1"),
    ]
    assert world.states()[0] == "running" and world.states()[-1] == "done"
    final = world.events[-1][1]
    assert [s["state"] for s in final["steps"]] == ["done"] * 5
    assert final["result"]["notes"]["place"] == "gpu" and final["result"]["search"]
    llm = world.settings.llm
    assert (llm.engine, llm.model, llm.embedding_model) == ("managed", "big:1", "embed:1")
    assert world.settings.setup.done and world.settings.setup.profile == "big"
    assert world.engine.provider_settings[-1].model == "big:1"


def test_a_setup_on_the_processor_gives_each_call_longer(world: World) -> None:
    world.hardware = pc(vram=0)  # no graphics card: small runs on the processor
    found = world.service().check()
    assert found["options"][1]["runs_on"] == "cpu"
    run(world, "small")
    llm = world.settings.llm
    assert (llm.timeout_s, llm.ask_timeout_s) == (1800.0, 900.0)


def test_a_setup_on_the_graphics_card_keeps_the_usual_time(world: World) -> None:
    world.settings = world.settings.model_copy(
        update={"llm": LlmSettings(timeout_s=1800.0, ask_timeout_s=900.0)}  # a processor setup
    )
    run(world, "big")
    llm = world.settings.llm
    assert (llm.timeout_s, llm.ask_timeout_s) == (
        LlmSettings().timeout_s,
        LlmSettings().ask_timeout_s,
    )


def test_progress_events_carry_the_bytes(world: World) -> None:
    run(world, "big")
    progress = [p for name, p in world.events if name == "setup.progress"]
    assert {"step": "model:big:1", "done": 1000, "total": 1000} in progress
    assert all(p["done"] <= p["total"] for p in progress)


def test_the_owners_ollama_is_used_when_it_is_new_enough(world: World) -> None:
    world.owner_version = "0.40.21"
    world.owner_models = {"embed:1"}
    found = world.service().check()
    assert found["engine"]["kind"] == "external" and found["engine"]["usable"]
    assert found["engine"]["download_mb"] == 0
    run(world, "big")
    assert world.installs == []  # no engine of Evra's own
    assert world.pulls == [(LlmSettings().ollama_url, "big:1")]  # embed:1 is there already
    assert world.settings.llm.engine == "external"


def test_an_older_ollama_of_the_owners_is_left_alone(world: World) -> None:
    world.owner_version = "0.20.0"
    found = world.service().check()
    assert found["engine"]["kind"] == "managed" and found["engine"]["found"] == "0.20.0"
    assert not found["engine"]["usable"]


def test_models_already_in_evras_own_copy_are_not_pulled_again(world: World) -> None:
    manifests = world.paths.models_dir / "llm" / "manifests" / "registry.ollama.ai" / "library"
    (manifests / "big").mkdir(parents=True)
    (manifests / "big" / "1").write_text("{}", encoding="utf-8")
    run(world, "big")
    assert [model for _, model in world.pulls] == ["embed:1"]


def test_transcripts_only_downloads_only_the_speech_models(world: World) -> None:
    run(world, "transcripts")
    assert world.speech_fetches == ["speech-1"] and not world.pulls and not world.installs
    assert world.settings.setup.profile == "transcripts" and world.settings.setup.done


def test_stopping_ends_the_run_and_keeps_the_setup_unfinished(world: World) -> None:
    world.pull_blocks = True
    service = world.service()
    assert service.start("big")["ok"]
    assert world.pull_started.wait(5)
    assert service.stop() == {"ok": True}
    assert service.wait(5)
    assert world.states()[-1] == "stopped"
    assert not world.settings.setup.done
    steps = world.events[-1][1]["steps"]
    assert [s["state"] for s in steps][:3] == ["done", "done", "waiting"]  # the pull may resume


@pytest.mark.parametrize(
    ("make", "failure"),
    [
        (lambda w: setattr(w, "pull_failure", "network"), "network"),
        (lambda w: setattr(w, "pull_failure", "not_found"), "not_found"),
        (lambda w: setattr(w, "install_error", DiskFull("full")), "disk"),
        (lambda w: setattr(w, "install_error", ModelError("failed its checksum")), "damaged"),
        (lambda w: setattr(w, "speech_ok", False), "check"),
    ],
)
def test_a_failed_run_says_why_and_saves_nothing(
    world: World, make: Callable[[World], None], failure: str
) -> None:
    make(world)
    run(world, "big")
    final = world.events[-1][1]
    assert (final["state"], final["failure"]) == ("failed", failure)
    assert "failed" in [s["state"] for s in final["steps"]]
    assert not world.settings.setup.done


def test_a_note_model_not_fully_on_the_gpu_suggests_a_lighter_setup(world: World) -> None:
    world.engine.share = 0.6
    run(world, "big")
    final = world.events[-1][1]
    assert final["state"] == "done"  # it works, only slower
    assert final["result"]["notes"]["place"] == "partial"
    assert final["result"]["lighter"] == "small"


@pytest.mark.parametrize(
    ("setup", "reason"),
    [
        (lambda w: setattr(w, "busy", True), "busy"),
        (lambda w: setattr(w, "free_mb", 100), "disk"),
        (lambda w: None, "unknown"),
    ],
)
def test_start_refuses(world: World, setup: Callable[[World], None], reason: str) -> None:
    setup(world)
    profile = "nope" if reason == "unknown" else "big"
    assert world.service().start(profile) == {"ok": False, "reason": reason}
    assert not world.pulls


def test_a_second_start_while_running_is_refused(world: World) -> None:
    world.pull_blocks = True
    service = world.service()
    assert service.start("big")["ok"]
    assert world.pull_started.wait(5)
    assert service.start("small") == {"ok": False, "reason": "running"}
    service.stop()
    assert service.wait(5)


def test_setting_up_later(world: World) -> None:
    assert world.service().skip() == {"ok": True}
    assert world.settings.setup.done and world.settings.setup.profile == "later"
    assert world.settings.llm.engine == "managed"


def test_an_install_from_before_setup_counts_as_set_up(world: World) -> None:
    service = world.service()
    assert not service.adopt_existing_install()  # no speech models: a new install
    have_speech(world.paths.models_dir)
    assert service.adopt_existing_install()
    assert world.settings.setup.done and world.settings.setup.profile == ""
    assert world.settings.llm.engine == "external"  # its own Ollama stays
    assert not service.adopt_existing_install()  # once


def test_state_reports_the_run_and_the_check(world: World) -> None:
    service = world.service()
    assert service.state()["run"]["state"] == "idle" and service.state()["check"] is None
    service.check()
    state = service.state()
    assert not state["done"] and state["check"]["recommended"] == "big"


def test_set_up_later_and_transcripts_only_are_the_setups_that_turn_notes_off() -> None:
    assert {LATER, TRANSCRIPTS} == NO_MODEL_SETUPS  # config.py repeats the two names
    assert SetupSettings(profile=LATER).notes_off and SetupSettings(profile=TRANSCRIPTS).notes_off
    assert not SetupSettings(profile="best").notes_off
    assert not SetupSettings().notes_off  # an install from before first-run setup keeps notes
