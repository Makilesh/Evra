from pathlib import Path

import pytest

from evra.config import LlmSettings
from evra.setup import catalog as catalog_module
from evra.setup.catalog import Catalog, CatalogError, LlmModel, Profile, load
from evra.setup.hardware import Gpu, Hardware
from evra.setup.recommend import (
    DISK_SPARE_MB,
    TRANSCRIPTS,
    Have,
    lighter,
    options,
    recommend,
    runs_on,
)

SHIPPED = load()


def pc(
    *, vram: int = 0, ram: int = 32_000, avx2: bool = True, integrated: bool = False
) -> Hardware:
    gpus = (Gpu("Card", "nvidia", vram, integrated, "591.44", "8.9"),) if vram else ()
    return Hardware("x64", 26100, "CPU", 8, 16, avx2, ram, gpus)


NOTHING_YET = Have(speech_missing_mb=671, engine_mb=600, engine_disk_mb=800, models=frozenset())
PLENTY = 500_000


def suggested(hardware: Hardware, free_mb: int = PLENTY, have: Have = NOTHING_YET) -> str:
    return recommend(options(SHIPPED, hardware, have, free_mb))


# --- the shipped catalogue ---------------------------------------------------------------


def test_the_shipped_catalogue_lists_every_model_its_profiles_use() -> None:
    assert [p.id for p in SHIPPED.profiles] == ["best", "light"]
    for profile in SHIPPED.profiles:
        for model in profile.models:
            assert SHIPPED.llm_models[model].licence in ("Apache-2.0", "MIT")
            assert SHIPPED.size_mb(model) > 0
    assert SHIPPED.engine.version == SHIPPED.engine.release.version == "0.34.4"


def test_profiles_ask_for_less_memory_as_they_go() -> None:
    needs = [p.gpu_mb for p in SHIPPED.profiles]
    assert needs == sorted(needs, reverse=True)


@pytest.mark.parametrize(
    ("hardware", "expected"),
    [
        (pc(vram=12_227), "best"),  # a 12 GB card: the default model, fully on the GPU
        (pc(vram=16_376), "best"),
        (pc(vram=10_240), "light"),  # 10 GB: gemma4:12b used 9,215 MiB of a 12 GB card
        (pc(vram=8_188), "light"),  # the common 8 GB card
        (pc(vram=6_144), "light"),  # a 6 GB laptop card
        (pc(vram=4_096, ram=16_000), "light"),  # too small a card: the processor
        (pc(ram=16_000), "light"),  # no graphics card, 16 GB of memory
        (pc(ram=8_000), TRANSCRIPTS),  # too little memory for any model
        (pc(ram=32_000, avx2=False), TRANSCRIPTS),  # a processor without AVX2
        (pc(vram=2_048, integrated=True, ram=16_000), "light"),  # integrated: the processor
    ],
)
def test_the_best_setup_this_pc_runs_well(hardware: Hardware, expected: str) -> None:
    assert suggested(hardware) == expected


def test_where_each_profile_runs() -> None:
    light = SHIPPED.profile("light")
    assert light is not None
    assert runs_on(light, pc(vram=8_188)) == "gpu"
    assert runs_on(light, pc(ram=16_000)) == "cpu"
    assert runs_on(light, pc(ram=8_000)) is None
    best = SHIPPED.profile("best")
    assert best is not None and runs_on(best, pc(ram=64_000)) is None  # never on the processor


def test_a_lighter_profile_after_a_slow_check() -> None:
    assert lighter(SHIPPED, "best", pc(vram=12_227)) == "light"
    assert lighter(SHIPPED, "light", pc(vram=8_188)) is None
    assert lighter(SHIPPED, "best", pc(ram=8_000)) is None  # nothing lighter runs here
    assert lighter(SHIPPED, "nope", pc(vram=12_227)) is None


# --- downloads and disk ----------------------------------------------------------------


def small_catalogue() -> Catalog:
    return Catalog(
        speech=SHIPPED.speech,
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


def test_each_option_counts_only_what_is_missing() -> None:
    have = Have(speech_missing_mb=0, engine_mb=0, engine_disk_mb=0, models=frozenset({"embed:1"}))
    big, small, transcripts = options(small_catalogue(), pc(vram=12_000), have, PLENTY)
    assert (big.id, big.download_mb, big.note_mb) == ("big", 8_000, 8_000)
    assert big.disk_mb == 8_000 + DISK_SPARE_MB
    assert small.download_mb == 3_000
    assert (transcripts.id, transcripts.download_mb) == (TRANSCRIPTS, 0)


def test_each_option_says_what_it_needs_so_the_window_can_show_the_fit() -> None:
    big, small, transcripts = options(small_catalogue(), pc(vram=12_000), NOTHING_YET, PLENTY)
    assert (big.need_gpu_mb, big.need_ram_mb) == (10_000, 0)
    assert (small.need_gpu_mb, small.need_ram_mb) == (5_000, 14_000)
    assert (transcripts.need_gpu_mb, transcripts.need_ram_mb) == (0, 0)  # no AI model


def test_speech_and_engine_are_part_of_every_ai_option() -> None:
    have = Have(speech_missing_mb=670, engine_mb=550, engine_disk_mb=740, models=frozenset())
    big, _, transcripts = options(small_catalogue(), pc(vram=12_000), have, PLENTY)
    assert big.download_mb == 670 + 550 + 8_000 + 600
    assert big.disk_mb == 670 * 2 + 740 + 8_600 + DISK_SPARE_MB  # an archive, then its contents
    assert transcripts.download_mb == 670  # no engine, no models


def test_a_setup_that_does_not_fit_on_the_disk_is_never_suggested() -> None:
    have = Have(speech_missing_mb=0, engine_mb=0, engine_disk_mb=0, models=frozenset())
    catalogue = small_catalogue()
    free = 3_600 + DISK_SPARE_MB  # room for small + embed, not for big
    choices = options(catalogue, pc(vram=12_000), have, free)
    assert [o.fits_disk for o in choices] == [False, True, True]
    assert recommend(choices) == "small"
    assert recommend(options(catalogue, pc(vram=12_000), have, 100)) == TRANSCRIPTS


def test_a_model_the_pc_has_already_costs_nothing() -> None:
    have = Have(0, 0, 0, models=frozenset({"big:1", "embed:1"}))
    big = options(small_catalogue(), pc(vram=12_000), have, PLENTY)[0]
    assert (big.download_mb, big.note_mb, big.disk_mb) == (0, 0, DISK_SPARE_MB)


# --- the catalogue file ----------------------------------------------------------------


def test_profile_settings_change_only_the_models_and_context() -> None:
    light = SHIPPED.profile("light")
    assert light is not None
    base = LlmSettings(engine="managed", keep_alive="1m")
    llm = light.llm_settings(base)
    assert (llm.model, llm.embedding_model, llm.num_ctx) == (
        "qwen3.5:4b",
        "qwen3-embedding:0.6b",
        32768,
    )
    assert (llm.engine, llm.keep_alive) == ("managed", "1m")


def write_catalogue(tmp_path: Path, extra: str) -> Path:
    shipped = catalog_module.CATALOG.read_text(encoding="utf-8")
    head = shipped.split("\nengine:")[0]  # the speech models only
    path = tmp_path / "models.yaml"
    path.write_text(head + extra, encoding="utf-8")
    return path


ENGINE = """
engine:
  id: ollama
  version: "0.34.4"
  minimum: "0.34.4"
  manifest: ollama-windows-amd64-0.34.4.json
  licence: MIT
"""


def test_a_profile_with_an_unlisted_model_is_refused(tmp_path: Path) -> None:
    path = write_catalogue(
        tmp_path,
        ENGINE
        + """
llm_models:
  - {id: "a:1", licence: Apache-2.0, size_mb: 1}
profiles:
  - {id: p, note_model: "a:1", embedding_model: "missing:1", num_ctx: 8192,
     context_budget: 4000, gpu_mb: 1}
""",
    )
    with pytest.raises(CatalogError, match="missing:1"):
        load(path)


def test_an_engine_version_its_manifest_does_not_match_is_refused(tmp_path: Path) -> None:
    path = write_catalogue(tmp_path, ENGINE.replace('version: "0.34.4"', 'version: "0.35.0"'))
    with pytest.raises(CatalogError, match="manifest"):
        load(path)


def test_a_catalogue_without_an_engine_is_refused(tmp_path: Path) -> None:
    with pytest.raises(CatalogError):
        load(write_catalogue(tmp_path, ""))
