"""Model catalogue (models.yaml) and the downloads of the files Evra fetches itself (BUILD.md
§4.5): the speech models, Evra's voices, and the AI engine's files for first-run setup
(`evra.setup`).

Downloads resume, every file is checked against its SHA-256, and only the listed files are
taken out of an archive. A `.verified` marker records a model that passed its checks. A download
reports its bytes, stops when asked (what it fetched stays for next time), and says so when the
disk is full.
"""

from __future__ import annotations

import errno
import functools
import hashlib
import shutil
import tarfile
import threading
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

import yaml

# Inside the package, so an installed or frozen Evra finds it as a source checkout does.
CATALOG = Path(__file__).with_name("models.yaml")
POCKET_ID = "pocket-tts-int8"  # the speech engine all of Evra's voices share
MARKER = ".verified"
CHUNK = 1 << 20
Fetcher = Callable[[str, Path], None]
Progress = Callable[[int, int], None]  # bytes so far, bytes in all (0 when the server won't say)
# Windows' "disk full" codes (ERROR_HANDLE_DISK_FULL, ERROR_DISK_FULL), besides errno ENOSPC.
_DISK_FULL_WINERRORS = (39, 112)


class ModelError(RuntimeError):
    pass


class DownloadStopped(ModelError):
    """Stopped on request. The part fetched so far is kept, so the next try carries on."""


class DiskFull(ModelError):
    """The disk filled up while saving. The part fetched so far is kept."""


@dataclass(frozen=True)
class ModelFile:
    name: str
    sha256: str


@dataclass(frozen=True)
class ModelSpec:
    id: str
    url: str  # of an archive, of the one file, or ending in "/", of the folder the files are in
    archive: str | None
    licence: str
    files: tuple[ModelFile, ...]
    size_mb: int
    attribution: str

    def directory(self, models_dir: Path) -> Path:
        return models_dir / self.id


@dataclass(frozen=True)
class Voice:
    id: str
    name: str
    clip: ModelSpec  # the reading the engine copies the voice from
    gain_db: float  # brings a quieter clip's speech up to the level of the others


@dataclass(frozen=True)
class VoiceCatalog:
    engine: ModelSpec
    voices: tuple[Voice, ...]

    @property
    def specs(self) -> tuple[ModelSpec, ...]:
        return (self.engine, *(v.clip for v in self.voices))

    def voice(self, voice_id: str) -> Voice:
        """The voice with this id; the first one for an id the catalogue no longer has."""
        return next((v for v in self.voices if v.id == voice_id), self.voices[0])


def _read(path: Path) -> dict[str, Any]:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def _model_spec(entry: Mapping[str, Any]) -> ModelSpec:
    source = entry["source"]
    return ModelSpec(
        id=entry["id"],
        url=source["url"],
        archive=source.get("archive"),
        licence=entry["licence"],
        files=tuple(ModelFile(f["name"], f["sha256"]) for f in entry["files"]),
        size_mb=int(entry.get("size_mb", 0)),
        attribution=entry.get("attribution", ""),
    )


def load_catalog(path: Path = CATALOG) -> dict[str, ModelSpec]:
    """The speech recognition models; the voices are apart (`load_voices`)."""
    return {m["id"]: _model_spec(m) for m in _read(path).get("models") or []}


def load_voices(path: Path = CATALOG) -> VoiceCatalog:
    """Evra's speaking voices, downloaded only when asked for, never by first-run setup."""
    raw = _read(path)["speech_output"]
    return VoiceCatalog(
        engine=_model_spec(raw["engine"]),
        voices=tuple(
            Voice(v["id"], v["name"], _model_spec(v), float(v["gain_db"])) for v in raw["voices"]
        ),
    )


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def is_ready(spec: ModelSpec, models_dir: Path) -> bool:
    target = spec.directory(models_dir)
    return (target / MARKER).is_file() and all((target / f.name).is_file() for f in spec.files)


def missing_mb(specs: Iterable[ModelSpec], models_dir: Path) -> int:
    """What the models not on disk yet would download, by the catalogue's sizes."""
    return sum(spec.size_mb for spec in specs if not is_ready(spec, models_dir))


def is_disk_full(exc: OSError) -> bool:
    return exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) in _DISK_FULL_WINERRORS


def _copy(
    source: IO[bytes],
    out: IO[bytes],
    done: int,
    total: int,
    progress: Progress | None,
    stop: threading.Event | None,
) -> None:
    if progress is not None:
        progress(done, total)
    while block := source.read(CHUNK):
        if stop is not None and stop.is_set():
            raise DownloadStopped("stopped")
        out.write(block)
        done += len(block)
        if progress is not None:
            progress(done, total)


def http_fetch(
    url: str,
    dest: Path,
    *,
    progress: Progress | None = None,
    stop: threading.Event | None = None,
) -> None:
    """Download `url` to `dest`, continuing a partial `.part` file with an HTTP Range request.
    `progress` hears the bytes on disk and the whole size; a set `stop` ends it with
    DownloadStopped. A server with nothing past the part (416) means the part is whole: its
    checksum, checked by the caller, says whether it is right."""
    part = dest.with_name(dest.name + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {"Range": f"bytes={have}-"} if have else {}
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            resumed = bool(have) and response.status == 206
            length = int(response.headers.get("Content-Length") or 0)
            done = have if resumed else 0
            total = done + length if length else 0
            with part.open("ab" if resumed else "wb") as out:
                _copy(response, out, done, total, progress, stop)
    except urllib.error.HTTPError as exc:
        exc.close()
        if not (exc.code == 416 and have):
            raise
        if progress is not None:
            progress(have, have)
    except OSError as exc:
        if is_disk_full(exc):
            raise DiskFull("the disk is full") from None
        raise
    part.replace(dest)


def _is_right(f: ModelFile, target: Path) -> bool:
    return (target / f.name).is_file() and sha256_of(target / f.name) == f.sha256


def _verify(spec: ModelSpec, target: Path) -> bool:
    return all(_is_right(f, target) for f in spec.files)


def _extract(archive: Path, spec: ModelSpec, target: Path) -> None:
    wanted = {f.name for f in spec.files}
    with tarfile.open(archive, mode="r:bz2") as tar:
        for member in tar.getmembers():
            name = Path(member.name).name
            if member.isfile() and name in wanted:
                source = tar.extractfile(member)
                if source is None:
                    continue
                with source, (target / name).open("wb") as out:
                    shutil.copyfileobj(source, out, CHUNK)


def ensure_model(
    spec: ModelSpec,
    models_dir: Path,
    fetch: Fetcher | None = None,
    *,
    progress: Progress | None = None,
    stop: threading.Event | None = None,
    on_stage: Callable[[str], None] | None = None,
) -> Path:
    """Make sure the model is on disk and verified; download it if needed. `fetch` defaults to
    `http_fetch` with `progress` and `stop`; `on_stage` hears "downloading", "unpacking" (an
    archive) and "checking"."""
    target = spec.directory(models_dir)
    if is_ready(spec, models_dir):
        return target
    fetch = fetch or functools.partial(http_fetch, progress=progress, stop=stop)
    stage = on_stage or (lambda name: None)
    target.mkdir(parents=True, exist_ok=True)
    if not _verify(spec, target):
        if spec.archive == "tar.bz2":
            archive = models_dir / f"{spec.id}.download"
            stage("downloading")
            fetch(spec.url, archive)
            stage("unpacking")
            try:
                _extract(archive, spec, target)
            except OSError as exc:
                if exc.errno is not None:
                    raise
                # bz2 found the damage: its own error has no errno
                raise ModelError(f"{spec.id}: the archive failed its checksum") from exc
            finally:
                archive.unlink(missing_ok=True)
        elif spec.archive is None:
            stage("downloading")
            for f in spec.files:
                if not _is_right(f, target):
                    fetch(
                        spec.url + f.name if spec.url.endswith("/") else spec.url, target / f.name
                    )
        else:
            raise ModelError(f"{spec.id}: unsupported archive type {spec.archive!r}")
        stage("checking")
        for f in spec.files:
            if not _is_right(f, target):
                (target / f.name).unlink(missing_ok=True)
                raise ModelError(f"{spec.id}: {f.name} failed its checksum")
    (target / MARKER).write_text("ok\n", encoding="utf-8")
    return target
