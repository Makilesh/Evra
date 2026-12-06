"""Which setup suits this PC: the first profile (the largest model first) that runs well on it.

A profile runs on the GPU when the graphics card has the memory the profile lists (the note
model fully in graphics memory: an hour-long call's note in about a minute), on the processor
when the PC has the memory listed for that (an hour-long call's note in about 17 minutes), or
not at all. The suggestion is
the first profile that runs on the GPU, else the first that runs on the processor, else
transcripts only; one that does not fit on the disk is never suggested. The check after the
downloads measures how the note model really runs, and suggests a lighter profile if it is slow.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from evra.setup.catalog import Catalog, Profile
from evra.setup.hardware import Hardware

RunsOn = Literal["gpu", "cpu"]
TRANSCRIPTS = "transcripts"  # the setup without an AI model: recordings and transcripts only
# Downloads and disk space are in decimal megabytes (10^6 bytes, as model sizes are published);
# graphics and PC memory in MiB, as Windows reports them (hardware.py).
DISK_SPARE_MB = 2000  # room to leave after the downloads, for recordings and Windows
MB = 1_000_000


@dataclass(frozen=True)
class Have:
    """What the PC already has: speech models, engine parts, and models in its Ollama."""

    speech_missing_mb: int  # speech models still to download (they are needed by every setup)
    engine_mb: int  # the engine's parts still to download; 0 with the owner's own Ollama
    engine_disk_mb: int  # what those parts take unpacked
    models: frozenset[str]  # models the Ollama Evra will use already has


@dataclass(frozen=True)
class Option:
    id: str  # a profile's id, or TRANSCRIPTS
    runs_on: RunsOn | None  # None: this PC cannot run it well
    download_mb: int  # what setting it up still downloads
    disk_mb: int  # the disk it still needs (unpacked, with room to spare)
    fits_disk: bool
    note_model: str = ""
    embedding_model: str = ""
    note_mb: int = 0  # the note model's download, 0 when it is already there
    # what it needs to run (its profile's), so the window can show the fit: graphics memory to
    # run on the card, PC memory to run on the processor (0: never offered there)
    need_gpu_mb: int = 0
    need_ram_mb: int = 0


def runs_on(profile: Profile, hardware: Hardware) -> RunsOn | None:
    gpu = hardware.best_gpu()
    if gpu is not None and gpu.vram_mb >= profile.gpu_mb:
        return "gpu"
    if profile.ram_mb and hardware.ram_mb >= profile.ram_mb and hardware.avx2:
        return "cpu"
    return None


def options(catalog: Catalog, hardware: Hardware, have: Have, free_mb: int) -> list[Option]:
    """Every profile, then transcripts only, with what each would download and need."""
    result: list[Option] = []
    for profile in catalog.profiles:
        missing = [m for m in dict.fromkeys(profile.models) if m not in have.models]
        models_mb = sum(catalog.size_mb(m) for m in missing)
        download = have.speech_missing_mb + have.engine_mb + models_mb
        disk = have.speech_missing_mb * 2 + have.engine_disk_mb + models_mb + DISK_SPARE_MB
        result.append(
            Option(
                id=profile.id,
                runs_on=runs_on(profile, hardware),
                download_mb=download,
                disk_mb=disk,
                fits_disk=free_mb >= disk,
                note_model=profile.note_model,
                embedding_model=profile.embedding_model,
                note_mb=catalog.size_mb(profile.note_model) if profile.note_model in missing else 0,
                need_gpu_mb=profile.gpu_mb,
                need_ram_mb=profile.ram_mb,
            )
        )
    speech_disk = have.speech_missing_mb * 2 + DISK_SPARE_MB  # the archive, then its contents
    result.append(
        Option(
            id=TRANSCRIPTS,
            runs_on=None,
            download_mb=have.speech_missing_mb,
            disk_mb=speech_disk,
            fits_disk=free_mb >= speech_disk,
        )
    )
    return result


def recommend(choices: Sequence[Option]) -> str:
    """The first profile that runs on the GPU, else on the processor, that fits on the disk."""
    usable = [o for o in choices if o.id != TRANSCRIPTS and o.fits_disk]
    for place in ("gpu", "cpu"):
        for option in usable:
            if option.runs_on == place:
                return option.id
    return TRANSCRIPTS


def lighter(catalog: Catalog, profile_id: str, hardware: Hardware) -> str | None:
    """The next profile after `profile_id` that this PC runs, if any: offered when the check
    finds the note model slower than the profile expects."""
    ids = [p.id for p in catalog.profiles]
    if profile_id not in ids:
        return None
    for profile in catalog.profiles[ids.index(profile_id) + 1 :]:
        if runs_on(profile, hardware) is not None:
            return profile.id
    return None


def mb(values: Iterable[int]) -> int:
    """Bytes to whole decimal megabytes, rounded up."""
    return -(-sum(values) // MB)
