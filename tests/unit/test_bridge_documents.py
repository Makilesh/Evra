"""The Documents bridge: the window's list, add (through the file dialog), remove and open."""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from tests.unit.test_bridge import _api


class FakeDocuments:
    def __init__(self) -> None:
        self.added: list[list[str]] = []
        self.removed: list[object] = []
        self.opened: list[object] = []

    def list(self) -> list[dict[str, Any]]:
        return [{"id": "d1", "name": "plan.pdf", "state": "ready"}]

    def add(self, paths: Sequence[str]) -> dict[str, Any]:
        self.added.append(list(paths))
        return {"added": [{"id": "d2"}], "refused": []}

    def remove(self, document_id: object) -> dict[str, bool]:
        self.removed.append(document_id)
        return {"ok": True}

    def open(self, document_id: object) -> dict[str, bool]:
        self.opened.append(document_id)
        return {"ok": True}


def test_list_documents_passes_through(tmp_path: Path) -> None:
    api, _ = _api(tmp_path, documents=FakeDocuments(), pick_files=lambda: None)
    assert api.list_documents() == [{"id": "d1", "name": "plan.pdf", "state": "ready"}]


def test_add_documents_uses_the_dialog(tmp_path: Path) -> None:
    docs = FakeDocuments()
    api, _ = _api(tmp_path, documents=docs, pick_files=lambda: ["C:/a/plan.pdf", "C:/a/n.txt"])
    assert api.add_documents() == {"added": [{"id": "d2"}], "refused": []}
    assert docs.added == [["C:/a/plan.pdf", "C:/a/n.txt"]]


def test_add_documents_cancelled(tmp_path: Path) -> None:
    docs = FakeDocuments()
    api, _ = _api(tmp_path, documents=docs, pick_files=lambda: None)
    assert api.add_documents() == {"added": [], "refused": []}
    assert docs.added == []


def test_remove_and_open_refuse_non_strings(tmp_path: Path) -> None:
    docs = FakeDocuments()
    api, _ = _api(tmp_path, documents=docs, pick_files=lambda: None)
    for bad in (None, 5, ["d1"], {"id": "d1"}):
        assert api.remove_document(bad) == {"ok": False}  # type: ignore[arg-type]
        assert api.open_document(bad) == {"ok": False}  # type: ignore[arg-type]
    assert docs.removed == [] and docs.opened == []
    assert api.remove_document("d1") == {"ok": True}
    assert api.open_document("d1") == {"ok": True}
    assert docs.removed == ["d1"] and docs.opened == ["d1"]


def test_without_documents_the_methods_are_harmless(tmp_path: Path) -> None:
    api, _ = _api(tmp_path)
    assert api.list_documents() == []
    assert api.add_documents() == {"added": [], "refused": []}
    assert api.remove_document("d1") == {"ok": False}
    assert api.open_document("d1") == {"ok": False}
