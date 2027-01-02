import dataclasses
import errno
import hashlib
import io
import random
import re
import tarfile
import threading
import urllib.error
from pathlib import Path

import pytest

from evra import modelstore
from evra.modelstore import (
    CATALOG,
    POCKET_ID,
    DiskFull,
    DownloadStopped,
    ModelError,
    ModelFile,
    ModelSpec,
    ensure_model,
    http_fetch,
    is_ready,
    load_catalog,
    load_voices,
    missing_mb,
)
from evra.setup import catalog as setup_catalog


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _archive(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:bz2") as tar:
        for name, data in {**files, "model-dir/test_wavs/x.wav": b"skip me"}.items():
            info = tarfile.TarInfo(name if "/" in name else f"model-dir/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _spec(files: dict[str, bytes], archive: str | None) -> ModelSpec:
    return ModelSpec(
        id="m",
        url="https://example/m",
        archive=archive,
        licence="MIT",
        files=tuple(ModelFile(n, _sha(d)) for n, d in files.items()),
        size_mb=1,
        attribution="",
    )


def test_real_catalogue_parses() -> None:
    catalogue = load_catalog(CATALOG)
    assert {"silero-vad", "parakeet-tdt-0.6b-v3-int8"} <= catalogue.keys()
    parakeet = catalogue["parakeet-tdt-0.6b-v3-int8"]
    assert parakeet.archive is None
    # a commit, which no later upload can change, and not a branch
    assert re.fullmatch(r"https://huggingface\.co/[^/]+/[^/]+/resolve/[0-9a-f]{40}/", parakeet.url)


def test_archive_is_downloaded_extracted_verified_and_marked(tmp_path: Path) -> None:
    files = {"a.onnx": b"AAA", "tokens.txt": b"t"}
    calls: list[str] = []

    def fetch(url: str, dest: Path) -> None:
        calls.append(url)
        dest.write_bytes(_archive(files))

    spec = _spec(files, "tar.bz2")
    target = ensure_model(spec, tmp_path, fetch)
    assert (target / "a.onnx").read_bytes() == b"AAA"
    assert not (target / "x.wav").exists()  # only listed files are extracted
    assert is_ready(spec, tmp_path)
    assert not list(tmp_path.glob("*.download"))
    ensure_model(spec, tmp_path, fetch)
    assert len(calls) == 1  # second call: nothing to do


def test_an_archive_damaged_in_the_middle_is_a_model_error(tmp_path: Path) -> None:
    """bz2 says only OSError("Invalid data stream"), with no errno."""
    files = {"a.onnx": random.Random(0).randbytes(2_000_000)}  # several bz2 blocks
    archive = bytearray(_archive(files))
    middle = len(archive) // 2
    archive[middle : middle + 64] = bytes(64)
    spec = _spec(files, "tar.bz2")
    with pytest.raises(ModelError, match="checksum"):
        ensure_model(spec, tmp_path, lambda url, dest: dest.write_bytes(archive))
    assert not is_ready(spec, tmp_path)
    assert not list(tmp_path.glob("*.download"))  # so the next try fetches it afresh


@pytest.mark.parametrize("code", [errno.ENOSPC, errno.EACCES])
def test_an_error_with_a_number_while_unpacking_is_left_as_it_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, code: int
) -> None:
    def fail(source: object, out: object, length: int) -> None:
        raise OSError(code, "no")

    files = {"a.onnx": b"AAA"}
    monkeypatch.setattr(modelstore.shutil, "copyfileobj", fail)
    with pytest.raises(OSError) as err:
        ensure_model(
            _spec(files, "tar.bz2"), tmp_path, lambda url, dest: dest.write_bytes(_archive(files))
        )
    assert err.value.errno == code


def test_single_file_model(tmp_path: Path) -> None:
    spec = _spec({"vad.onnx": b"VAD"}, None)
    target = ensure_model(spec, tmp_path, lambda url, dest: dest.write_bytes(b"VAD"))
    assert (target / "vad.onnx").read_bytes() == b"VAD"


def _folder_spec(files: dict[str, bytes]) -> ModelSpec:
    return dataclasses.replace(_spec(files, None), url="https://example/m/")


def test_a_folder_gives_each_of_its_files_and_only_the_missing_ones(tmp_path: Path) -> None:
    files = {"tokens.txt": b"t", "encoder.onnx": b"EEE", "decoder.onnx": b"D"}
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "tokens.txt").write_bytes(b"t")
    (tmp_path / "m" / "decoder.onnx").write_bytes(b"an older one")
    asked: list[str] = []

    def fetch(url: str, dest: Path) -> None:
        asked.append(url)
        dest.write_bytes(files[url.rsplit("/", 1)[1]])

    spec = _folder_spec(files)
    target = ensure_model(spec, tmp_path, fetch)
    assert asked == ["https://example/m/encoder.onnx", "https://example/m/decoder.onnx"]
    assert {name: (target / name).read_bytes() for name in files} == files
    assert is_ready(spec, tmp_path)


def test_a_folder_with_a_wrong_file_is_refused_and_keeps_the_right_ones(tmp_path: Path) -> None:
    spec = _folder_spec({"tokens.txt": b"t", "encoder.onnx": b"EEE"})
    with pytest.raises(ModelError, match=r"encoder\.onnx failed its checksum"):
        ensure_model(
            spec, tmp_path, lambda url, dest: dest.write_bytes(b"t" if "tokens" in url else b"EVIL")
        )
    assert [path.name for path in (tmp_path / "m").iterdir()] == ["tokens.txt"]
    assert not is_ready(spec, tmp_path)


def test_existing_correct_files_are_adopted_without_download(tmp_path: Path) -> None:
    spec = _spec({"vad.onnx": b"VAD"}, None)
    (tmp_path / "m").mkdir()
    (tmp_path / "m" / "vad.onnx").write_bytes(b"VAD")

    def no_fetch(url: str, dest: Path) -> None:
        raise AssertionError("should not download")

    ensure_model(spec, tmp_path, no_fetch)
    assert is_ready(spec, tmp_path)


def test_checksum_mismatch_is_fatal_and_removes_the_file(tmp_path: Path) -> None:
    spec = _spec({"vad.onnx": b"VAD"}, None)
    with pytest.raises(ModelError, match="checksum"):
        ensure_model(spec, tmp_path, lambda url, dest: dest.write_bytes(b"EVIL"))
    assert not (tmp_path / "m" / "vad.onnx").exists()
    assert not is_ready(spec, tmp_path)


def test_http_fetch_resumes_a_partial_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    dest = tmp_path / "file.bin"
    (tmp_path / "file.bin.part").write_bytes(b"hello ")
    seen: dict[str, str] = {}

    class FakeResponse(io.BytesIO):
        status = 206
        headers: dict[str, str] = {}  # noqa: RUF012

        def __enter__(self) -> "FakeResponse":
            return self

        def __exit__(self, *args: object) -> None: ...

    def fake_urlopen(request: object, timeout: float) -> FakeResponse:
        seen["range"] = request.get_header("Range")  # type: ignore[attr-defined]
        return FakeResponse(b"world")

    monkeypatch.setattr(modelstore.urllib.request, "urlopen", fake_urlopen)
    http_fetch("https://example/file", dest)
    assert seen["range"] == "bytes=6-"
    assert dest.read_bytes() == b"hello world"


class _Response(io.BytesIO):
    """A urlopen reply: `status`, a Content-Length header, and its body."""

    def __init__(self, body: bytes, status: int = 200) -> None:
        super().__init__(body)
        self.status = status
        self.headers = {"Content-Length": str(len(body))}

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *args: object) -> None: ...


def test_http_fetch_reports_progress_from_what_was_there(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "f.bin.part").write_bytes(b"x" * 10)
    body = b"y" * (3 * modelstore.CHUNK + 5)
    monkeypatch.setattr(
        modelstore.urllib.request, "urlopen", lambda request, timeout: _Response(body, 206)
    )
    seen: list[tuple[int, int]] = []
    http_fetch("https://example/f", tmp_path / "f.bin", progress=lambda d, t: seen.append((d, t)))
    total = 10 + len(body)
    assert seen[0] == (10, total)
    assert seen[-1] == (total, total)
    assert (tmp_path / "f.bin").stat().st_size == total


def test_http_fetch_stops_when_asked_and_keeps_what_it_has(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = b"z" * (4 * modelstore.CHUNK)
    monkeypatch.setattr(
        modelstore.urllib.request, "urlopen", lambda request, timeout: _Response(body)
    )
    stop = threading.Event()

    def progress(done: int, total: int) -> None:
        if done >= modelstore.CHUNK:
            stop.set()

    with pytest.raises(DownloadStopped):
        http_fetch("https://example/f", tmp_path / "f.bin", progress=progress, stop=stop)
    assert not (tmp_path / "f.bin").exists()
    assert 0 < (tmp_path / "f.bin.part").stat().st_size < len(body)


def test_http_fetch_takes_a_whole_part_file_the_server_has_nothing_more_for(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "f.bin.part").write_bytes(b"all of it")

    def range_not_satisfiable(request: object, timeout: float) -> _Response:
        raise urllib.error.HTTPError("https://example/f", 416, "x", {}, io.BytesIO())  # type: ignore[arg-type]

    monkeypatch.setattr(modelstore.urllib.request, "urlopen", range_not_satisfiable)
    http_fetch("https://example/f", tmp_path / "f.bin")
    assert (tmp_path / "f.bin").read_bytes() == b"all of it"


def test_http_fetch_says_when_the_disk_is_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        modelstore.urllib.request, "urlopen", lambda request, timeout: _Response(b"data")
    )

    def full(*args: object) -> None:
        raise OSError(errno.ENOSPC, "There is not enough space on the disk")

    monkeypatch.setattr(modelstore.shutil, "copyfileobj", full)
    monkeypatch.setattr(modelstore, "_copy", full)
    with pytest.raises(DiskFull):
        http_fetch("https://example/f", tmp_path / "f.bin")


def test_ensure_model_passes_progress_and_says_its_stages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {"a.onnx": b"AAA", "tokens.txt": b"t"}
    archive = _archive(files)
    monkeypatch.setattr(
        modelstore.urllib.request, "urlopen", lambda request, timeout: _Response(archive)
    )
    stages: list[str] = []
    seen: list[tuple[int, int]] = []
    ensure_model(
        _spec(files, "tar.bz2"),
        tmp_path,
        progress=lambda d, t: seen.append((d, t)),
        on_stage=stages.append,
    )
    assert stages == ["downloading", "unpacking", "checking"]
    assert seen[-1] == (len(archive), len(archive))


def test_a_model_already_there_needs_no_download(tmp_path: Path) -> None:
    spec = _spec({"vad.onnx": b"VAD"}, None)
    ensure_model(spec, tmp_path, lambda url, dest: dest.write_bytes(b"VAD"))
    assert missing_mb([spec], tmp_path) == 0
    other = _spec({"other.onnx": b"O"}, None)
    other = ModelSpec(**{**other.__dict__, "id": "o", "size_mb": 7})
    assert missing_mb([spec, other], tmp_path) == 7


def test_the_voices_are_the_engine_and_four_clips_in_order() -> None:
    catalogue = load_voices()
    assert catalogue.engine.id == POCKET_ID
    assert catalogue.engine.archive == "tar.bz2"
    assert len(catalogue.engine.files) == 7
    assert [(v.id, v.name, v.gain_db) for v in catalogue.voices] == [
        ("voice-1", "Voice 1", 0.0),
        ("voice-2", "Voice 2", 4.0),
        ("voice-3", "Voice 3", 3.8),
        ("voice-4", "Voice 4", 7.7),
    ]
    for voice in catalogue.voices:
        assert voice.clip.id == voice.id
        assert voice.clip.archive is None
        assert len(voice.clip.files) == 1
        assert voice.clip.url.endswith("/voice-zero/" + voice.clip.files[0].name)
    assert [s.id for s in catalogue.specs] == [POCKET_ID, *(v.id for v in catalogue.voices)]


def test_an_unknown_voice_is_the_first_one() -> None:
    catalogue = load_voices()
    assert catalogue.voice("voice-3").id == "voice-3"
    assert catalogue.voice("gone").id == "voice-1"


def test_voices_are_no_part_of_the_models_or_of_first_run_setup() -> None:
    speech = {"silero-vad", "parakeet-tdt-0.6b-v3-int8"}
    assert load_catalog().keys() == speech
    assert {s.id for s in setup_catalog.load().speech} == speech


def test_the_voice_engine_unpacks_to_its_listed_files_only(tmp_path: Path) -> None:
    files = {"encoder.onnx": b"E", "vocab.json": b"{}"}
    spec = _spec(files, "tar.bz2")
    archive = _archive({**files, "model-dir/test_wavs/a.wav": b"sample"})
    target = ensure_model(spec, tmp_path, lambda url, dest: dest.write_bytes(archive))
    assert sorted(p.name for p in target.iterdir()) == [".verified", "encoder.onnx", "vocab.json"]
