"""Installing Evra's copy of Ollama from Ollama's official Windows release.

The release zip holds the server and the CPU libraries every PC needs, plus libraries for each
kind of graphics card: CUDA 12 and CUDA 13 for NVIDIA (1.4 GB of the zip's 1.46 GB, Ollama
0.34.4) and Vulkan for AMD, Intel and the rest (13 MB). Evra fetches only the files this PC
uses, with HTTP Range requests for the bytes they take in the zip: about 36 MB for a PC without
an NVIDIA card, about 550 MB with one.

A manifest (`manifests/`, made by `tools/pin_engine.py` from a zip that matched the digest
GitHub publishes for it) gives each file's place in the zip and its SHA-256; every file is
checked against it before it is used. The zip itself is never trusted for names or paths: they
come from the manifest. A stopped or failed install keeps the files it finished and checked, so
the next try fetches only the rest.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import struct
import threading
import urllib.request
import zipfile
import zlib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import IO, Any, Literal

import structlog

from evra.modelstore import CHUNK, DiskFull, DownloadStopped, ModelError, is_disk_full, sha256_of
from evra.setup.hardware import Gpu

log = structlog.get_logger(__name__)

MANIFESTS = Path(__file__).with_name("manifests")
INSTALLED = ".evra-installed.json"
Group = Literal["core", "vulkan", "cuda_v12", "cuda_v13"]
GROUPS: tuple[Group, ...] = ("core", "vulkan", "cuda_v12", "cuda_v13")
RUN_GAP = 1 << 20  # fetch up to 1 MiB of unwanted bytes rather than start another request
OpenUrl = Callable[[urllib.request.Request], Any]
_LOCAL_HEADER = struct.Struct("<IHHHHHIIIHH")  # PK\3\4 ... name length, extra length
_LOCAL_MAGIC = 0x04034B50
_CONTENT_RANGE = re.compile(r"bytes (\d+)-(\d+)/(\d+|\*)")
# NVIDIA's floors (Ollama's build presets and GPU docs): CUDA 13 is built for compute capability
# 7.5 and up and needs the 580 drivers; CUDA 12 runs 5.0 and up from driver 551, but cards older
# than 7.0 (Maxwell, Pascal) need 570. Anything older uses Vulkan.
CUDA13_DRIVER, CUDA13_COMPUTE = 580, (7, 5)
CUDA12_DRIVER, CUDA12_COMPUTE, CUDA12_OLD_CARD, CUDA12_OLD_CARD_DRIVER = 551, (5, 0), (7, 0), 570


class EngineInstallError(ModelError):
    pass


@dataclass(frozen=True)
class EngineFile:
    name: str  # its path in the zip, which is also its path under the install folder
    group: Group
    data: int  # where its compressed bytes start in the zip
    packed: int  # compressed size
    size: int  # unpacked size
    method: int  # 0 stored, 8 deflated
    sha256: str


@dataclass(frozen=True)
class EngineRelease:
    version: str
    url: str
    sha256: str  # the whole zip's, as GitHub publishes it
    size: int
    files: tuple[EngineFile, ...]

    def wanted(self, groups: Iterable[str]) -> list[EngineFile]:
        chosen = {"core", *groups}
        return [f for f in self.files if f.group in chosen]

    def download_bytes(self, groups: Iterable[str]) -> int:
        return sum(f.packed for f in self.wanted(groups))

    def unpacked_bytes(self, groups: Iterable[str]) -> int:
        return sum(f.size for f in self.wanted(groups))

    def folder(self, engine_dir: Path) -> Path:
        return engine_dir / f"ollama-{self.version}"

    def exe(self, engine_dir: Path) -> Path:
        return self.folder(engine_dir) / "ollama.exe"


def group_of(name: str) -> Group:
    """The libraries a file of the zip belongs to, by its folder: lib/ollama/<group>/..."""
    parts = name.split("/")
    for group in GROUPS:
        if len(parts) > 3 and parts[:3] == ["lib", "ollama", group]:
            return group
    return "core"


def groups_for(gpu: Gpu | None) -> tuple[Group, ...]:
    """The libraries for this PC's graphics card, besides the core: Vulkan always (AMD,
    Intel, and the fallback for any card), CUDA for an NVIDIA card whose driver supports it."""
    groups: list[Group] = ["vulkan"]
    if gpu is not None and gpu.vendor == "nvidia" and not gpu.integrated:
        cuda = _cuda_for(nvidia_driver_major(gpu.driver), _compute(gpu.compute))
        if cuda is not None:
            groups.append(cuda)
    return tuple(groups)


def _cuda_for(driver: int | None, compute: tuple[int, int] | None) -> Group | None:
    """The CUDA libraries Ollama would pick with both installed: CUDA 13 when the card and
    driver support it, else CUDA 12. An unknown card gets CUDA 12, which runs on more cards."""
    if driver is None:
        return None
    if compute is not None and compute >= CUDA13_COMPUTE and driver >= CUDA13_DRIVER:
        return "cuda_v13"
    if compute is None:
        return "cuda_v12" if driver >= CUDA12_DRIVER else None
    floor = CUDA12_OLD_CARD_DRIVER if compute < CUDA12_OLD_CARD else CUDA12_DRIVER
    return "cuda_v12" if compute >= CUDA12_COMPUTE and driver >= floor else None


def nvidia_driver_major(driver: str) -> int | None:
    """NVIDIA's driver number from nvidia-smi ("591.44") or from Windows ("32.0.15.9144",
    whose last five digits are NVIDIA's 591.44)."""
    if re.fullmatch(r"\d{3}\.\d{1,2}", driver):
        return int(driver.split(".")[0])
    match = re.fullmatch(r"\d+\.\d+\.(\d+)\.(\d+)", driver)
    if match:
        digits = (match.group(1) + match.group(2).rjust(4, "0"))[-5:]
        return int(digits[:3])
    return None


def _compute(text: str) -> tuple[int, int] | None:
    match = re.fullmatch(r"(\d+)\.(\d+)", text)
    return (int(match.group(1)), int(match.group(2))) if match else None


def load_release(path: Path) -> EngineRelease:
    raw = json.loads(path.read_text(encoding="utf-8"))
    files = tuple(EngineFile(**f) for f in raw["files"])
    for f in files:
        _check_name(f.name)
        if f.group not in GROUPS or f.method not in (0, 8):
            raise EngineInstallError(f"manifest: unexpected entry {f.name}")
    return EngineRelease(raw["version"], raw["url"], raw["sha256"], int(raw["size"]), files)


def write_release(release: EngineRelease, path: Path) -> None:
    """The manifest as JSON, one file a line, so a version bump reads as a diff."""
    head = {k: v for k, v in asdict(release).items() if k != "files"}
    lines = [json.dumps(asdict(f), sort_keys=True) for f in release.files]
    body = ",\n    ".join(lines)
    text = json.dumps(head, indent=2, sort_keys=True)[:-2]
    path.write_text(f'{text},\n  "files": [\n    {body}\n  ]\n}}\n', encoding="utf-8")


def release_from_zip(zip_path: Path, *, version: str, url: str, sha256: str) -> EngineRelease:
    """The manifest for a release zip: each file's group, where its bytes sit, its SHA-256."""
    files: list[EngineFile] = []
    with zipfile.ZipFile(zip_path) as archive, zip_path.open("rb") as raw:
        for info in archive.infolist():
            if info.is_dir():
                continue
            if info.flag_bits & 0x1:
                raise EngineInstallError(f"{info.filename}: encrypted")
            if info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise EngineInstallError(f"{info.filename}: compression {info.compress_type}")
            _check_name(info.filename)
            raw.seek(info.header_offset)
            header = _LOCAL_HEADER.unpack(raw.read(_LOCAL_HEADER.size))
            if header[0] != _LOCAL_MAGIC:
                raise EngineInstallError(f"{info.filename}: no local header")
            data = info.header_offset + _LOCAL_HEADER.size + header[9] + header[10]
            digest = hashlib.sha256()
            with archive.open(info) as member:
                for block in iter(lambda: member.read(CHUNK), b""):
                    digest.update(block)
            files.append(
                EngineFile(
                    name=info.filename,
                    group=group_of(info.filename),
                    data=data,
                    packed=info.compress_size,
                    size=info.file_size,
                    method=info.compress_type,
                    sha256=digest.hexdigest(),
                )
            )
    files.sort(key=lambda f: f.data)
    return EngineRelease(version, url, sha256, zip_path.stat().st_size, tuple(files))


def installed_groups(release: EngineRelease, engine_dir: Path) -> set[str]:
    """The groups of this release a finished install put in place (the marker's word, without
    hashing anything again)."""
    folder = release.folder(engine_dir)
    try:
        marker = json.loads((folder / INSTALLED).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    if marker.get("version") != release.version or not release.exe(engine_dir).is_file():
        return set()
    return {g for g in marker.get("groups", []) if g in GROUPS}


def install(
    release: EngineRelease,
    groups: Iterable[str],
    engine_dir: Path,
    *,
    progress: Callable[[int, int], None] | None = None,
    stop: threading.Event | None = None,
    open_url: OpenUrl | None = None,
) -> Path:
    """Put the release's core and `groups` under `engine_dir`, fetching only files not already
    there and whole; returns ollama.exe. `progress` hears bytes fetched and bytes to fetch.
    DownloadStopped when `stop` is set, DiskFull, EngineInstallError on a bad download; the
    files already checked stay."""
    folder = release.folder(engine_dir)
    chosen = {"core", *groups}
    missing = [f for f in release.wanted(chosen) if not _is_whole(folder, f)]
    total = sum(f.packed for f in missing)
    done = 0

    def fetched(count: int) -> None:
        nonlocal done
        done += count
        if progress is not None:
            progress(done, total)

    if progress is not None:
        progress(0, total)
    try:
        _fetch(release, missing, folder, open_url or _open, fetched, stop)
    except OSError as exc:
        if is_disk_full(exc):
            raise DiskFull("the disk is full") from None
        raise
    keep = installed_groups(release, engine_dir) | chosen
    marker = {"version": release.version, "groups": sorted(keep)}
    (folder / INSTALLED).write_text(json.dumps(marker) + "\n", encoding="utf-8")
    log.info("engine_installed", version=release.version, groups=sorted(keep), fetched=done)
    return release.exe(engine_dir)


def remove_other_versions(release: EngineRelease, engine_dir: Path) -> None:
    """Delete engine folders of other versions, once this one is installed."""
    if not engine_dir.is_dir():
        return
    for entry in engine_dir.iterdir():
        if (
            entry.is_dir()
            and entry.name.startswith("ollama-")
            and entry != release.folder(engine_dir)
        ):
            shutil.rmtree(entry, ignore_errors=True)


def runs(files: Sequence[EngineFile], gap: int = RUN_GAP) -> list[list[EngineFile]]:
    """`files` in zip order, in runs close enough together to fetch with one request."""
    result: list[list[EngineFile]] = []
    for f in sorted(files, key=lambda f: f.data):
        if result and f.data - (result[-1][-1].data + result[-1][-1].packed) <= gap:
            result[-1].append(f)
        else:
            result.append([f])
    return result


def _open(request: urllib.request.Request) -> Any:
    return urllib.request.urlopen(request, timeout=60)


def _fetch(
    release: EngineRelease,
    files: Sequence[EngineFile],
    folder: Path,
    open_url: OpenUrl,
    fetched: Callable[[int], None],
    stop: threading.Event | None,
) -> None:
    pending = runs(files)
    while pending:
        run = pending.pop(0)
        start, end = run[0].data, run[-1].data + run[-1].packed - 1
        request = urllib.request.Request(release.url, headers={"Range": f"bytes={start}-{end}"})
        with open_url(request) as response:
            if response.status == 206:
                _check_range(response, start, release.size)
                position, batch = start, run
            elif response.status == 200:  # a server that ignores ranges: read the zip through
                position, batch = 0, [f for r in [run, *pending] for f in r]
                pending = []
            else:
                raise EngineInstallError(f"HTTP {response.status}")
            for f in batch:
                _skip(response, f.data - position)
                _write(response, f, folder, fetched, stop)
                position = f.data + f.packed


def _check_range(response: Any, start: int, size: int) -> None:
    match = _CONTENT_RANGE.fullmatch(str(response.headers.get("Content-Range") or ""))
    if match is None or int(match.group(1)) != start:
        raise EngineInstallError("the server sent another part of the file")
    if match.group(3) != "*" and int(match.group(3)) != size:
        raise EngineInstallError("the file on the server is not the one pinned")


def _skip(stream: IO[bytes], count: int) -> None:
    if count < 0:
        raise EngineInstallError("manifest: files overlap")
    while count:
        block = stream.read(min(CHUNK, count))
        if not block:
            raise EngineInstallError("the download ended early")
        count -= len(block)


def _write(
    stream: IO[bytes],
    f: EngineFile,
    folder: Path,
    fetched: Callable[[int], None],
    stop: threading.Event | None,
) -> None:
    dest = folder / _check_name(f.name)
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    inflater = zlib.decompressobj(-zlib.MAX_WBITS) if f.method == zipfile.ZIP_DEFLATED else None
    digest = hashlib.sha256()
    written, left = 0, f.packed
    try:
        with part.open("wb") as out:
            while left:
                if stop is not None and stop.is_set():
                    raise DownloadStopped("stopped")
                block = stream.read(min(CHUNK, left))
                if not block:
                    raise EngineInstallError("the download ended early")
                left -= len(block)
                fetched(len(block))
                data = inflater.decompress(block) if inflater is not None else block
                digest.update(data)
                out.write(data)
                written += len(data)
            if inflater is not None:
                tail = inflater.flush()
                digest.update(tail)
                out.write(tail)
                written += len(tail)
        if written != f.size or digest.hexdigest() != f.sha256:
            raise EngineInstallError(f"{f.name} failed its checksum")
        part.replace(dest)
    except zlib.error:
        raise EngineInstallError(f"{f.name} did not unpack") from None
    finally:
        part.unlink(missing_ok=True)


def _is_whole(folder: Path, f: EngineFile) -> bool:
    path = folder / _check_name(f.name)
    return path.is_file() and path.stat().st_size == f.size and sha256_of(path) == f.sha256


def _check_name(name: str) -> str:
    """A plain relative path inside the install folder, exactly as written (no empty, "." or
    ".." parts, no drive, no backslash), or EngineInstallError."""
    if (
        not name
        or "\\" in name
        or ":" in name
        or any(part in ("", ".", "..") for part in name.split("/"))
    ):
        raise EngineInstallError(f"manifest: bad path {name!r}")
    return name
