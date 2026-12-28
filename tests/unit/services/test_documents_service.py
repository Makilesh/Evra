"""Adding, listing, opening and removing documents (made-up files, no reader)."""

from __future__ import annotations

import os
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from evra.config import LlmSettings
from evra.paths import AppPaths
from evra.services import documents as docs
from evra.services.documents import DocumentService
from evra.store.db import connect
from evra.store.documents import DocumentStore
from evra.store.migrate import migrate
from tools.document_files import make_pdf, make_pptx

TEXT = "Notice period is 30 days for either party."


class Harness:
    def __init__(self, root: Path) -> None:
        self.paths = AppPaths.under(root / "app")
        self.paths.ensure()
        with closing(connect(self.paths.db_path)) as conn:
            migrate(conn)
        self.src = root / "src"
        self.src.mkdir()
        self.events: list[tuple[str, dict[str, Any]]] = []
        self.svc = DocumentService(
            paths=self.paths,
            emit=lambda name, payload: self.events.append((name, dict(payload))),
            llm=LlmSettings,
            recording_busy=lambda: False,
            note_busy=lambda: False,
            provider_factory=lambda _s: None,  # type: ignore[arg-type,return-value]
            start_reader=False,
        )

    def pdf(self, name: str, text: str = TEXT) -> str:
        return str(make_pdf(self.src / name, [text]))

    def rows(self) -> int:
        conn = connect(self.paths.db_path)
        try:
            return DocumentStore(conn).count()
        finally:
            conn.close()


@pytest.fixture
def h(tmp_path: Path) -> Harness:
    return Harness(tmp_path)


def test_add_copies_the_file_and_lists_it_waiting(h: Harness) -> None:
    got = h.svc.add([h.pdf("Contract.pdf")])
    assert got["refused"] == []
    (doc_id,) = got["added"]
    assert (h.paths.documents_dir / f"{doc_id}.pdf").is_file()
    (row,) = h.svc.list()
    assert row["id"] == doc_id
    assert row["name"] == "Contract.pdf"
    assert row["ext"] == "pdf"
    assert row["pages"] == 1
    assert row["state"] == "waiting"
    assert row["words_only"] is False
    assert row["updating"] is False


def test_add_refuses_an_unknown_type(h: Harness) -> None:
    f = h.src / "a.exe"
    f.write_bytes(b"x")
    got = h.svc.add([str(f)])
    assert got == {"added": [], "refused": [{"name": "a.exe", "reason": "wrong_type"}]}


def test_add_refuses_a_file_over_the_limit(h: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(docs, "MAX_BYTES", 10)
    got = h.svc.add([h.pdf("big.pdf")])
    assert got["refused"][0]["reason"] == "too_big"
    assert h.rows() == 0


def test_add_refuses_when_full(h: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(docs, "MAX_DOCUMENTS", 1)
    assert len(h.svc.add([h.pdf("a.pdf", "one")])["added"]) == 1
    got = h.svc.add([h.pdf("b.pdf", "two")])
    assert got["refused"][0]["reason"] == "full"


def test_add_refuses_a_duplicate_by_content(h: Harness) -> None:
    h.svc.add([h.pdf("a.pdf")])
    got = h.svc.add([h.pdf("b.pdf")])
    assert got["added"] == []
    assert got["refused"] == [{"name": "b.pdf", "reason": "duplicate"}]


def test_same_name_other_content_is_a_new_document(h: Harness) -> None:
    first = h.svc.add([h.pdf("a.pdf", "one")])["added"]
    second = h.svc.add([h.pdf("a.pdf", "two")])["added"]
    assert len(first) == len(second) == 1
    assert first != second
    assert [d["name"] for d in h.svc.list()] == ["a.pdf", "a.pdf"]


def test_non_ascii_and_long_names_are_kept_as_shown(h: Harness) -> None:
    name = ("é日本" * 70)[:206] + ".pdf"
    assert len(name) == 210
    # The extended-length prefix lets Windows open a path longer than 260 characters.
    prefix = chr(92) * 2 + "?" + chr(92)
    long_path = make_pdf(Path(prefix + str(h.src / name)), [TEXT])
    got = h.svc.add([str(long_path)])
    (doc_id,) = got["added"]
    assert (h.paths.documents_dir / f"{doc_id}.pdf").is_file()
    assert h.svc.list()[0]["name"] == name


def test_a_refused_file_leaves_nothing(h: Harness) -> None:
    bad = h.src / "bad.pdf"
    bad.write_bytes(b"not a pdf at all")
    got = h.svc.add([str(bad), str(h.src / "missing.pdf")])
    assert [r["reason"] for r in got["refused"]] == ["damaged", "damaged"]
    assert h.rows() == 0
    assert list(h.paths.documents_dir.iterdir()) == []


def test_add_with_wrong_argument_types_is_refused(h: Harness) -> None:
    empty: dict[str, list[Any]] = {"added": [], "refused": []}
    assert h.svc.add("x.pdf") == empty  # type: ignore[arg-type]
    assert h.svc.add(None) == empty  # type: ignore[arg-type]
    assert h.svc.add([5, None])["added"] == []  # type: ignore[list-item]
    assert h.rows() == 0


def test_remove_deletes_rows_and_copy(h: Harness) -> None:
    (doc_id,) = h.svc.add([h.pdf("a.pdf")])["added"]
    assert h.svc.remove(doc_id) == {"ok": True}
    assert h.rows() == 0
    assert not (h.paths.documents_dir / f"{doc_id}.pdf").exists()
    assert h.svc.list() == []


def test_remove_unknown_id(h: Harness) -> None:
    assert h.svc.remove("nope") == {"ok": False}
    assert h.svc.remove(5) == {"ok": False}


def test_open_uses_the_copy(h: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    opened: list[str] = []
    monkeypatch.setattr(os, "startfile", lambda p: opened.append(str(p)), raising=False)
    (doc_id,) = h.svc.add([h.pdf("a.pdf")])["added"]
    assert h.svc.open(doc_id) == {"ok": True}
    assert opened == [str(h.paths.documents_dir / f"{doc_id}.pdf")]
    assert h.svc.open("nope") == {"ok": False}
    (h.paths.documents_dir / f"{doc_id}.pdf").unlink()
    assert h.svc.open(doc_id) == {"ok": False}


def test_logs_never_carry_the_name(h: Harness) -> None:
    secret = "Zebra-Merger-Plan"
    bad = h.src / f"{secret}.pdf"
    bad.write_bytes(b"junk")
    with capture_logs() as logs:
        h.svc.add([h.pdf(f"{secret}-ok.pdf"), str(bad), str(h.src / f"{secret}.zip")])
    assert {e["event"] for e in logs} == {"document_added", "document_refused"}
    assert secret not in repr(logs)
    assert all(e["log_level"] == "info" for e in logs)


def test_every_change_emits_documents_updated(h: Harness) -> None:
    (doc_id,) = h.svc.add([h.pdf("a.pdf")])["added"]
    h.svc.remove(doc_id)
    assert [e[0] for e in h.events] == ["documents.updated", "documents.updated"]
    assert len(h.events[0][1]["documents"]) == 1
    assert h.events[1][1]["documents"] == []


def test_remove_with_the_copy_locked_still_removes_the_row(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    (doc_id,) = h.svc.add([h.pdf("a.pdf")])["added"]
    h.events.clear()

    def locked(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(Path, "unlink", locked)
    with capture_logs() as logs:
        assert h.svc.remove(doc_id) == {"ok": True}
    assert h.rows() == 0
    assert [e[0] for e in h.events] == ["documents.updated"]
    assert [e["event"] for e in logs] == ["document_copy_kept"]
    assert logs[0]["id"] == doc_id


def test_remove_with_the_copy_missing(h: Harness) -> None:
    (doc_id,) = h.svc.add([h.pdf("a.pdf")])["added"]
    (h.paths.documents_dir / f"{doc_id}.pdf").unlink()
    assert h.svc.remove(doc_id) == {"ok": True}
    assert h.rows() == 0


def test_refused_log_never_carries_an_odd_suffix(h: Harness) -> None:
    odd = h.src / "Zebra.Merger-Plan"
    odd.write_bytes(b"x")
    with capture_logs() as logs:
        got = h.svc.add([str(odd)])
    assert got["refused"][0]["reason"] == "wrong_type"
    assert logs[0]["ext"] == "other"
    assert "Merger" not in repr(logs)


def test_a_database_error_refuses_that_file_and_keeps_the_rest(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    real = DocumentStore.add
    calls: list[int] = []

    def flaky(self: DocumentStore, **kw: Any) -> Any:
        calls.append(1)
        if len(calls) == 2:
            raise sqlite3.OperationalError("database is locked")
        return real(self, **kw)

    monkeypatch.setattr(DocumentStore, "add", flaky)
    got = h.svc.add([h.pdf("a.pdf", "one"), h.pdf("b.pdf", "two")])
    assert len(got["added"]) == 1
    assert got["refused"] == [{"name": "b.pdf", "reason": "damaged"}]
    assert h.rows() == 1
    assert [e[0] for e in h.events] == ["documents.updated"]
    assert list(h.paths.documents_dir.glob("*.part")) == []
    assert len(list(h.paths.documents_dir.iterdir())) == 1


def test_a_failed_rename_leaves_no_row_and_no_file(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(self: Path, target: Any) -> Any:
        raise OSError("rename failed")

    monkeypatch.setattr(Path, "replace", broken)
    got = h.svc.add([h.pdf("a.pdf")])
    assert got["refused"] == [{"name": "a.pdf", "reason": "damaged"}]
    assert h.rows() == 0
    assert list(h.paths.documents_dir.iterdir()) == []


_MARK = b"[ZoneTransfer]\r\nZoneId=3\r\n"
_FALLBACK = b"[ZoneTransfer]\r\nZoneId=3\r\n"
_windows = pytest.mark.skipif(sys.platform != "win32", reason="NTFS streams")


def _stream(path: Path) -> str:
    return docs._long(path) + ":Zone.Identifier"


def _write_mark(path: Path, data: bytes) -> None:
    try:
        with open(_stream(path), "wb") as f:
            f.write(data)
    except OSError:
        pytest.skip("no NTFS streams here")


def _read_mark(path: Path) -> bytes | None:
    try:
        with open(_stream(path), "rb") as f:
            return f.read()
    except OSError:
        return None


def _stored(h: Harness, doc_id: str) -> Path:
    return h.paths.documents_dir / f"{doc_id}.pdf"


@_windows
def test_marked_source_gives_marked_copy(h: Harness) -> None:
    src = Path(h.pdf("a.pdf"))
    _write_mark(src, _MARK)
    (doc_id,) = h.svc.add([str(src)])["added"]
    assert _read_mark(_stored(h, doc_id)) == _MARK


@_windows
def test_unmarked_source_gives_unmarked_copy(h: Harness) -> None:
    src = Path(h.pdf("a.pdf"))
    probe = h.src / "probe.txt"
    probe.write_bytes(b"x")
    _write_mark(probe, _MARK)
    (doc_id,) = h.svc.add([str(src)])["added"]
    assert _read_mark(_stored(h, doc_id)) is None


@_windows
def test_mark_falls_back_when_it_cannot_be_copied(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = Path(h.pdf("a.pdf"))
    _write_mark(src, b"[ZoneTransfer]\r\nZoneId=3\r\nReferrerUrl=x\r\n")
    real_open = open
    state = {"failed": False}

    def flaky(file: Any, mode: str = "r", *a: Any, **k: Any) -> Any:
        if "w" in mode and str(file).endswith(":Zone.Identifier") and not state["failed"]:
            state["failed"] = True
            raise OSError("no")
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(docs, "open", flaky, raising=False)
    (doc_id,) = h.svc.add([str(src)])["added"]
    assert state["failed"]
    assert _read_mark(_stored(h, doc_id)) == _FALLBACK


@_windows
def test_mark_survives_a_path_near_the_length_limit(h: Harness) -> None:
    deep = h.src
    while len(str(deep)) < 200:
        deep = deep / ("d" * 40)
    try:
        deep.mkdir(parents=True)
        src = deep / ("a" * (248 - len(str(deep)) - 5) + ".pdf")
        make_pdf(src, [TEXT])
    except OSError:
        pytest.skip("filesystem refuses long paths")
    assert len(str(src)) + len(":Zone.Identifier") > 259
    _write_mark(src, _MARK)
    (doc_id,) = h.svc.add([str(src)])["added"]
    assert _read_mark(_stored(h, doc_id)) == _MARK


@_windows
def test_mark_unreadable_for_another_reason_still_marks_the_copy(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = Path(h.pdf("a.pdf"))
    real_open = open

    def denied(file: Any, mode: str = "r", *a: Any, **k: Any) -> Any:
        if "r" in mode and str(file).endswith(":Zone.Identifier"):
            raise PermissionError("no")
        return real_open(file, mode, *a, **k)

    monkeypatch.setattr(docs, "open", denied, raising=False)
    (doc_id,) = h.svc.add([str(src)])["added"]
    assert _read_mark(_stored(h, doc_id)) == _FALLBACK


def test_a_bad_powerpoint_does_not_stop_the_rest_of_the_batch(h: Harness) -> None:
    bad = make_pptx(h.src / "bad.pptx", [("One", "First slide body.", "")])
    raw = bytearray(bad.read_bytes())
    entry = raw.rindex(b"PK\x01\x02")
    raw[entry + 9] |= 0x08  # the name is flagged UTF-8
    raw[entry + 46] = 0xFF  # and is not
    bad.write_bytes(bytes(raw))
    good = h.src / "good.txt"
    good.write_text(TEXT, encoding="utf-8")
    got = h.svc.add([str(bad), str(good)])
    assert got["refused"] == [{"name": "bad.pptx", "reason": "damaged"}]
    assert len(got["added"]) == 1
