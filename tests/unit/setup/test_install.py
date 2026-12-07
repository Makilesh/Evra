import hashlib
import io
import json
import re
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Any

import pytest

from evra.modelstore import DownloadStopped
from evra.setup.hardware import Gpu
from evra.setup.install import (
    EngineFile,
    EngineInstallError,
    EngineRelease,
    groups_for,
    install,
    installed_groups,
    load_release,
    nvidia_driver_major,
    release_from_zip,
    remove_other_versions,
    runs,
    write_release,
)

URL = "https://example.invalid/ollama-windows-amd64.zip"
FILES = {  # name -> content: the release zip's layout, small
    "lib/ollama/LLAMA_CPP_LICENSE": b"MIT License\n" * 3,
    "lib/ollama/cuda_v12/ggml-cuda.dll": b"v12" * 40_000,
    "lib/ollama/cuda_v13/cublas64_13.dll": bytes(range(256)) * 900,
    "lib/ollama/cuda_v13/ggml-cuda.dll": b"v13" * 50_000,
    "lib/ollama/ggml-base.dll": b"base" * 9_000,
    "lib/ollama/vulkan/ggml-vulkan.dll": b"vk" * 30_000,
    "ollama.exe": b"MZ" + b"server" * 20_000,
}


class Response:
    def __init__(self, status: int, body: bytes, headers: dict[str, str]) -> None:
        self.status = status
        self.headers = headers
        self._body = io.BytesIO(body)

    def read(self, size: int = -1) -> bytes:
        return self._body.read(size)

    def __enter__(self) -> "Response":
        return self

    def __exit__(self, *exc: object) -> None:
        return None


class Server:
    """Serves the zip as GitHub's release storage does: Range requests get 206 and the bytes
    asked for; one that ignores ranges sends the whole file with 200."""

    def __init__(self, blob: bytes, *, ranges: bool = True, corrupt_at: int | None = None) -> None:
        self.blob = bytearray(blob)
        if corrupt_at is not None:
            self.blob[corrupt_at] ^= 0xFF
        self.ranges = ranges
        self.requests: list[str] = []
        self.sent = 0

    def __call__(self, request: urllib.request.Request) -> Response:
        wanted = str(request.get_header("Range") or "")
        self.requests.append(wanted)
        match = re.fullmatch(r"bytes=(\d+)-(\d+)", wanted)
        if self.ranges and match:
            start, end = int(match.group(1)), int(match.group(2))
            body = bytes(self.blob[start : end + 1])
            self.sent += len(body)
            return Response(206, body, {"Content-Range": f"bytes {start}-{end}/{len(self.blob)}"})
        self.sent += len(self.blob)
        return Response(200, bytes(self.blob), {})


def make_zip(path: Path) -> bytes:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("lib/", b"")
        archive.writestr("lib/ollama/", b"")
        for name, content in FILES.items():
            method = zipfile.ZIP_STORED if name.endswith("LICENSE") else zipfile.ZIP_DEFLATED
            archive.writestr(name, content, compress_type=method)
    return path.read_bytes()


def release(tmp_path: Path) -> tuple[EngineRelease, bytes]:
    zip_path = tmp_path / "release.zip"
    blob = make_zip(zip_path)
    sha = hashlib.sha256(blob).hexdigest()
    return release_from_zip(zip_path, version="0.34.4", url=URL, sha256=sha), blob


def installed_files(engine_dir: Path) -> set[str]:
    folder = engine_dir / "ollama-0.34.4"
    return {p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()}


def test_the_manifest_says_where_each_file_sits_in_the_zip(tmp_path: Path) -> None:
    rel, blob = release(tmp_path)
    assert {f.name for f in rel.files} == set(FILES)  # folders left out
    groups = {f.name: f.group for f in rel.files}
    assert groups["ollama.exe"] == "core"
    assert groups["lib/ollama/ggml-base.dll"] == "core"
    assert groups["lib/ollama/vulkan/ggml-vulkan.dll"] == "vulkan"
    assert groups["lib/ollama/cuda_v13/ggml-cuda.dll"] == "cuda_v13"
    for f in rel.files:  # the recorded span holds exactly the file
        packed = blob[f.data : f.data + f.packed]
        data = zlib_inflate(packed) if f.method == zipfile.ZIP_DEFLATED else packed
        assert data == FILES[f.name]
        assert f.sha256 == hashlib.sha256(data).hexdigest()


def zlib_inflate(data: bytes) -> bytes:
    import zlib

    return zlib.decompress(data, -zlib.MAX_WBITS)


def test_the_manifest_round_trips(tmp_path: Path) -> None:
    rel, _ = release(tmp_path)
    path = tmp_path / "ollama-windows-amd64-0.34.4.json"
    write_release(rel, path)
    assert load_release(path) == rel
    assert json.loads(path.read_text(encoding="utf-8"))["version"] == "0.34.4"


def test_only_the_parts_this_pc_uses_are_fetched(tmp_path: Path) -> None:
    rel, blob = release(tmp_path)
    server = Server(blob)
    heard: list[tuple[int, int]] = []
    exe = install(
        rel,
        ["vulkan", "cuda_v13"],
        tmp_path / "engine",
        open_url=server,
        progress=lambda done, total: heard.append((done, total)),
    )
    assert exe == tmp_path / "engine" / "ollama-0.34.4" / "ollama.exe"
    assert installed_files(tmp_path / "engine") == {
        "ollama.exe",
        "lib/ollama/LLAMA_CPP_LICENSE",
        "lib/ollama/ggml-base.dll",
        "lib/ollama/vulkan/ggml-vulkan.dll",
        "lib/ollama/cuda_v13/cublas64_13.dll",
        "lib/ollama/cuda_v13/ggml-cuda.dll",
        ".evra-installed.json",
    }
    for name in ("ollama.exe", "lib/ollama/cuda_v13/ggml-cuda.dll"):
        assert (tmp_path / "engine" / "ollama-0.34.4" / name).read_bytes() == FILES[name]
    assert server.sent < len(blob)  # CUDA 12 never fetched
    total = rel.download_bytes(["vulkan", "cuda_v13"])
    assert heard[0] == (0, total) and heard[-1] == (total, total)
    assert installed_groups(rel, tmp_path / "engine") == {"core", "vulkan", "cuda_v13"}


def test_nearby_files_come_in_one_request(tmp_path: Path) -> None:
    rel, blob = release(tmp_path)
    server = Server(blob)
    install(rel, ["vulkan", "cuda_v13", "cuda_v12"], tmp_path / "engine", open_url=server)
    assert len(server.requests) == 1  # everything within a megabyte of the next


def test_runs_split_where_the_gap_is_large() -> None:
    def at(data: int, packed: int = 10) -> EngineFile:
        return EngineFile(f"f{data}", "core", data, packed, packed, 0, "0" * 64)

    assert [[f.data for f in r] for r in runs([at(100), at(0), at(5000)], gap=1000)] == [
        [0, 100],
        [5000],
    ]


def test_a_second_install_fetches_only_what_is_missing(tmp_path: Path) -> None:
    rel, blob = release(tmp_path)
    install(rel, ["vulkan"], tmp_path / "engine", open_url=Server(blob))
    server = Server(blob)
    install(rel, ["vulkan", "cuda_v13"], tmp_path / "engine", open_url=server)
    assert server.sent < rel.download_bytes(["cuda_v13"]) + 4096  # the CUDA 13 files, no more
    assert installed_groups(rel, tmp_path / "engine") == {"core", "vulkan", "cuda_v13"}
    again = Server(blob)
    install(rel, ["vulkan", "cuda_v13"], tmp_path / "engine", open_url=again)
    assert again.requests == []


def test_a_server_that_ignores_ranges_still_works(tmp_path: Path) -> None:
    rel, blob = release(tmp_path)
    server = Server(blob, ranges=False)
    install(rel, ["vulkan", "cuda_v13"], tmp_path / "engine", open_url=server)
    assert len(server.requests) == 1  # the whole zip read through once
    assert (tmp_path / "engine" / "ollama-0.34.4" / "ollama.exe").read_bytes() == FILES[
        "ollama.exe"
    ]


def test_a_damaged_download_is_refused(tmp_path: Path) -> None:
    rel, blob = release(tmp_path)
    exe = next(f for f in rel.files if f.name == "ollama.exe")
    with pytest.raises(EngineInstallError):
        install(rel, [], tmp_path / "engine", open_url=Server(blob, corrupt_at=exe.data + 50))
    folder = tmp_path / "engine" / "ollama-0.34.4"
    assert not (folder / "ollama.exe").exists()
    assert not list(folder.rglob("*.part"))
    assert installed_groups(rel, tmp_path / "engine") == set()


def test_another_part_of_the_file_is_refused(tmp_path: Path) -> None:
    rel, blob = release(tmp_path)

    def wrong_part(request: urllib.request.Request) -> Response:
        return Response(206, blob[:100], {"Content-Range": f"bytes 0-99/{len(blob)}"})

    with pytest.raises(EngineInstallError):
        install(rel, [], tmp_path / "engine", open_url=wrong_part)


def test_stopping_keeps_the_files_already_checked(tmp_path: Path) -> None:
    rel, blob = release(tmp_path)
    stop = threading.Event()
    seen: list[int] = []

    def progress(done: int, total: int) -> None:
        seen.append(done)
        first = rel.files[0]
        if done >= first.packed + rel.files[1].packed:  # two files in: ask it to stop
            stop.set()

    with pytest.raises(DownloadStopped):
        install(rel, ["vulkan", "cuda_v13"], tmp_path / "engine", open_url=Server(blob),
                progress=progress, stop=stop)  # fmt: skip
    kept = installed_files(tmp_path / "engine")
    assert kept and ".evra-installed.json" not in kept
    assert not any(name.endswith(".part") for name in kept)
    server = Server(blob)
    install(rel, ["vulkan", "cuda_v13"], tmp_path / "engine", open_url=server)
    assert server.sent < rel.download_bytes(["vulkan", "cuda_v13"])


@pytest.mark.parametrize(
    "name",
    ["../evil.dll", "/abs.dll", "C:/x.dll", "lib\\ollama\\x.dll", "lib//x.dll", "lib/./x", ""],
)
def test_a_manifest_with_a_bad_path_is_refused(tmp_path: Path, name: str) -> None:
    rel, _ = release(tmp_path)
    path = tmp_path / "bad.json"
    write_release(rel, path)
    raw: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    raw["files"][0]["name"] = name
    path.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(EngineInstallError):
        load_release(path)


def nvidia(driver: str, compute: str) -> Gpu:
    return Gpu("NVIDIA GeForce", "nvidia", 12_000, False, driver, compute)


@pytest.mark.parametrize(
    ("gpu", "expected"),
    [
        (None, ("vulkan",)),
        (nvidia("591.44", "12.0"), ("vulkan", "cuda_v13")),  # this PC: RTX 5070 Ti Laptop
        (nvidia("575.10", "8.6"), ("vulkan", "cuda_v12")),  # a driver before CUDA 13
        (nvidia("591.44", "7.0"), ("vulkan", "cuda_v12")),  # Volta: not built for CUDA 13
        (nvidia("560.94", "6.1"), ("vulkan",)),  # Pascal on CUDA 12 needs driver 570
        (nvidia("572.16", "6.1"), ("vulkan", "cuda_v12")),
        (nvidia("546.33", "8.9"), ("vulkan",)),  # older than CUDA 12's floor
        (nvidia("591.44", ""), ("vulkan", "cuda_v12")),  # card unknown: the broader build
        (nvidia("32.0.15.9144", "12.0"), ("vulkan", "cuda_v13")),  # Windows' driver number
        (Gpu("AMD Radeon RX 7800 XT", "amd", 16_000, False), ("vulkan",)),
        (Gpu("NVIDIA laptop iGPU", "nvidia", 512, True, "591.44", "8.7"), ("vulkan",)),
    ],
)
def test_libraries_follow_the_graphics_card(gpu: Gpu | None, expected: tuple[str, ...]) -> None:
    assert groups_for(gpu) == expected


def test_nvidia_driver_numbers() -> None:
    assert nvidia_driver_major("591.44") == 591
    assert nvidia_driver_major("31.0.15.5222") == 552  # Windows' form of 552.22
    assert nvidia_driver_major("32.0.101.6881") is not None
    assert nvidia_driver_major("") is None


def test_other_versions_are_removed(tmp_path: Path) -> None:
    rel, blob = release(tmp_path)
    engine_dir = tmp_path / "engine"
    (engine_dir / "ollama-0.30.0" / "lib").mkdir(parents=True)
    (engine_dir / "home").mkdir()
    install(rel, [], engine_dir, open_url=Server(blob))
    remove_other_versions(rel, engine_dir)
    assert sorted(p.name for p in engine_dir.iterdir()) == ["home", "ollama-0.34.4"]


def test_installed_groups_needs_this_versions_marker_and_server(tmp_path: Path) -> None:
    rel, blob = release(tmp_path)
    engine_dir = tmp_path / "engine"
    assert installed_groups(rel, engine_dir) == set()
    install(rel, ["vulkan"], engine_dir, open_url=Server(blob))
    assert installed_groups(rel, engine_dir) == {"core", "vulkan"}
    (engine_dir / "ollama-0.34.4" / "ollama.exe").unlink()
    assert installed_groups(rel, engine_dir) == set()
