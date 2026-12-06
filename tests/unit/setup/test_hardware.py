import sys
from collections.abc import Sequence
from pathlib import Path

import pytest

from evra.setup.hardware import (
    DxgiAdapter,
    Gpu,
    Hardware,
    Readers,
    RegistryAdapter,
    SmiGpu,
    free_mb,
    merge_gpus,
    probe,
)

RTX = "NVIDIA GeForce RTX 5070 Ti Laptop GPU"
IGPU = "Intel(R) Graphics"

# What the dev PC reported (spike, 2026-12-05).
DXGI = [
    DxgiAdapter(IGPU, 0x8086, 128, software=False),
    DxgiAdapter(RTX, 0x10DE, 11944, software=False),
    DxgiAdapter("Microsoft Basic Render Driver", 0x1414, 0, software=True),
]
REGISTRY = [
    RegistryAdapter(IGPU, 0x8086, 0, "32.0.101.8860"),
    RegistryAdapter(RTX, 0x10DE, 12227, "32.0.16.1656"),
]
SMI = [SmiGpu(RTX, 12227, "616.56", "12.0")]


def readers(
    *,
    dxgi: Sequence[DxgiAdapter] = DXGI,
    registry: Sequence[RegistryAdapter] = REGISTRY,
    smi: Sequence[SmiGpu] = SMI,
) -> Readers:
    return Readers(
        arch=lambda: "x64",
        windows_build=lambda: 26300,
        cpu=lambda: "Intel(R) Core(TM) Ultra 9 275HX",
        cores=lambda: 24,
        threads=lambda: 24,
        avx2=lambda: True,
        ram_mb=lambda: 32189,
        dxgi=lambda: dxgi,
        registry=lambda: registry,
        nvidia=lambda: smi,
    )


def test_the_dev_pc_reads_as_one_discrete_nvidia_gpu_and_an_integrated_one() -> None:
    hw = probe(readers())
    assert hw == Hardware(
        arch="x64",
        windows_build=26300,
        cpu="Intel(R) Core(TM) Ultra 9 275HX",
        cores=24,
        threads=24,
        avx2=True,
        ram_mb=32189,
        gpus=(
            Gpu(IGPU, "intel", 128, integrated=True, driver="32.0.101.8860"),
            Gpu(RTX, "nvidia", 12227, integrated=False, driver="616.56", compute="12.0"),
        ),
    )
    assert hw.best_gpu() == hw.gpus[1]


def test_the_registry_memory_wins_over_dxgi_when_there_is_no_nvidia_smi() -> None:
    gpus = merge_gpus(DXGI, REGISTRY, [])
    assert gpus[1].vram_mb == 12227  # DXGI said 11,944: it leaves out what the driver keeps
    assert gpus[1].driver == "32.0.16.1656"
    assert gpus[1].compute == ""


def test_an_amd_card_takes_its_memory_from_the_registry() -> None:
    name = "AMD Radeon RX 7800 XT"
    gpus = merge_gpus(
        [DxgiAdapter(name, 0x1002, 16368, software=False)],
        [RegistryAdapter(name, 0x1002, 16384, "32.0.12011.1036")],
        [],
    )
    assert gpus == (Gpu(name, "amd", 16384, integrated=False, driver="32.0.12011.1036"),)


def test_an_apu_with_a_small_carve_out_is_integrated() -> None:
    gpus = merge_gpus([DxgiAdapter("AMD Radeon(TM) Graphics", 0x1002, 512, software=False)], [], [])
    assert gpus[0].integrated
    assert Hardware("x64", 0, "", 8, 16, True, 16000, gpus).best_gpu() is None


def test_software_and_microsoft_adapters_are_left_out() -> None:
    gpus = merge_gpus(
        [
            DxgiAdapter("Microsoft Basic Render Driver", 0x1414, 0, software=True),
            DxgiAdapter("Microsoft Remote Display Adapter", 0x1414, 0, software=False),
        ],
        [],
        [],
    )
    assert gpus == ()


def test_two_identical_cards_stay_two() -> None:
    name = "NVIDIA GeForce RTX 3090"
    gpus = merge_gpus(
        [DxgiAdapter(name, 0x10DE, 24000, False), DxgiAdapter(name, 0x10DE, 24000, False)],
        [],
        [SmiGpu(name, 24576, "566.03", "8.6"), SmiGpu(name, 24576, "566.03", "8.6")],
    )
    assert [g.vram_mb for g in gpus] == [24576, 24576]


def test_without_dxgi_the_registry_lists_the_cards() -> None:
    gpus = merge_gpus([], REGISTRY, [])
    assert [(g.vendor, g.vram_mb, g.integrated) for g in gpus] == [
        ("intel", 0, True),
        ("nvidia", 12227, False),
    ]


def test_an_unknown_vendor_is_other_and_never_the_best_gpu() -> None:
    gpus = merge_gpus(
        [DxgiAdapter("Qualcomm(R) Adreno(TM) X1-85 GPU", 0x4D4F4351, 4096, False)], [], []
    )
    assert gpus[0].vendor == "other"
    assert Hardware("arm64", 0, "", 12, 12, False, 32000, gpus).best_gpu() is None


def test_a_reading_that_fails_leaves_its_value_unknown() -> None:
    def broken() -> int:
        raise OSError("no such call")

    def broken_list() -> list[DxgiAdapter]:
        raise OSError("no DXGI")

    base = readers()
    hw = probe(
        Readers(
            arch=base.arch,
            windows_build=base.windows_build,
            cpu=base.cpu,
            cores=broken,
            threads=base.threads,
            avx2=base.avx2,
            ram_mb=broken,
            dxgi=broken_list,
            registry=base.registry,
            nvidia=base.nvidia,
        )
    )
    assert hw.cores == 0
    assert hw.ram_mb == 0
    assert [g.vendor for g in hw.gpus] == ["intel", "nvidia"]  # from the registry


def test_free_mb_reads_the_drive_of_a_folder_not_made_yet(tmp_path: Path) -> None:
    assert free_mb(tmp_path / "not" / "made" / "yet") == free_mb(tmp_path) > 0


def test_to_dict_is_plain_data() -> None:
    data = probe(readers()).to_dict()
    assert data["ram_mb"] == 32189
    assert data["gpus"][1] == {
        "name": RTX,
        "vendor": "nvidia",
        "vram_mb": 12227,
        "integrated": False,
        "driver": "616.56",
        "compute": "12.0",
    }


@pytest.mark.skipif(sys.platform != "win32", reason="reads Windows")
def test_this_pc_is_read_without_error() -> None:
    hw = probe()
    assert hw.arch in {"x64", "arm64", "x86"}
    assert hw.windows_build > 0
    assert hw.threads >= 1
    assert hw.cores >= 1
    assert hw.ram_mb > 1024
