"""Reading text out of PDF, Word, PowerPoint, Markdown and text files (made-up files)."""

from __future__ import annotations

from pathlib import Path

import pypdf
import pytest

from evra.documents import extract as ex
from evra.documents.errors import DocumentError
from tools.document_files import make_docx, make_locked_pdf, make_pdf, make_pptx

NOTICE = "Notice period is 30 days for either party."


def test_pdf_reads_each_page_with_its_number(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "a.pdf", [NOTICE, "Payment is due within 45 days of invoice."])
    got = ex.extract(path, "pdf")
    assert [s.page for s in got.sections] == [1, 2]
    assert NOTICE in got.sections[0].text
    assert got.sections[0].heading == ""
    assert got.pages == 2
    assert got.skipped_pages == 0


def test_pdf_page_without_text_is_skipped(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "a.pdf", [NOTICE, None, "x"])
    got = ex.extract(path, "pdf")
    assert len(got.sections) == 1
    assert got.sections[0].page == 1
    assert got.skipped_pages == 2
    assert got.pages == 3


def test_pdf_page_whose_extract_raises_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_pdf(tmp_path / "a.pdf", [NOTICE, "Second page has plenty of words here.", NOTICE])
    real = pypdf.PageObject.extract_text
    seen = {"n": 0}

    def flaky(self: pypdf.PageObject, *args: object, **kwargs: object) -> str:
        seen["n"] += 1
        if seen["n"] == 2:
            raise ValueError("odd encoding")
        return real(self, *args, **kwargs)  # type: ignore[no-any-return]

    monkeypatch.setattr(pypdf.PageObject, "extract_text", flaky)
    got = ex.extract(path, "pdf")
    assert [s.page for s in got.sections] == [1, 3]
    assert got.skipped_pages == 1


def test_pdf_page_whose_extract_returns_none_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_pdf(tmp_path / "a.pdf", [NOTICE])
    monkeypatch.setattr(pypdf.PageObject, "extract_text", lambda self, *a, **k: None)
    got = ex.extract(path, "pdf")
    assert got.sections == []
    assert got.skipped_pages == 1


def test_locked_pdf_is_refused(tmp_path: Path) -> None:
    path = make_locked_pdf(tmp_path / "locked.pdf", "secret")
    with pytest.raises(DocumentError) as probed:
        ex.probe(path, "pdf")
    assert probed.value.code == "locked"
    with pytest.raises(DocumentError) as read:
        ex.extract(path, "pdf")
    assert read.value.code == "locked"


def test_damaged_pdf_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "bad.pdf"
    path.write_bytes(b"%PDF-1.7 garbage")
    for call in (ex.probe, ex.extract):
        with pytest.raises(DocumentError) as err:
            call(path, "pdf")
        assert err.value.code == "damaged"


def test_probe_counts_pages_and_refuses_over_max(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_pdf(tmp_path / "a.pdf", [NOTICE, NOTICE, NOTICE])
    assert ex.probe(path, "pdf") == 3
    monkeypatch.setattr(ex, "MAX_PAGES", 2)
    with pytest.raises(DocumentError) as err:
        ex.probe(path, "pdf")
    assert err.value.code == "too_many_pages"


def test_pptx_slides_in_order_with_title_and_notes(tmp_path: Path) -> None:
    path = make_pptx(
        tmp_path / "a.pptx",
        [
            ("Pricing", "Seats cost 12 pounds a month.", "Mention the annual discount."),
            ("", "", ""),
            ("Roadmap", "Search ships in March.", ""),
        ],
    )
    assert ex.probe(path, "pptx") == 3
    got = ex.extract(path, "pptx")
    assert got.pages == 3
    assert [s.page for s in got.sections] == [1, 3]
    assert got.sections[0].heading == "Pricing"
    assert "Seats cost 12 pounds a month." in got.sections[0].text
    assert got.sections[0].text.endswith("Mention the annual discount.")
    assert got.sections[1].heading == "Roadmap"


def test_docx_sections_follow_headings(tmp_path: Path) -> None:
    path = make_docx(
        tmp_path / "a.docx",
        [
            ("Normal", "Preamble text."),
            ("Heading 1", "Scope"),
            ("Normal", "What the work covers."),
            ("Heading 2", "Data"),
            ("Normal", "Data stays in the UK."),
            ("Heading 1", "Fees"),
            ("Normal", "Fees are fixed."),
        ],
    )
    got = ex.extract(path, "docx")
    assert [s.heading for s in got.sections] == ["", "Scope", "Scope › Data", "Fees"]  # noqa: RUF001
    assert all(s.page is None for s in got.sections)
    assert "Data stays in the UK." in got.sections[2].text
    assert "Fees are fixed." in got.sections[3].text


def test_docx_reads_tables(tmp_path: Path) -> None:
    path = make_docx(
        tmp_path / "a.docx",
        [
            ("Heading 1", "Rates"),
            ("Normal", "Before the table."),
            ("TABLE", "Role|Rate\nDesigner|90"),
            ("Normal", "After the table."),
        ],
    )
    text = ex.extract(path, "docx").sections[0].text
    assert text.index("Before the table.") < text.index("Designer") < text.index("After the table.")
    assert "Designer" in text and "90" in text


def test_markdown_sections_follow_headings(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_text(
        "Intro line.\n\n# Plan\nFirst.\n## Risks\nSecond.\n# Budget\nThird.\n",
        encoding="utf-8",
        newline="",
    )
    got = ex.extract(path, "md")
    assert [s.heading for s in got.sections] == ["", "Plan", "Plan › Risks", "Budget"]  # noqa: RUF001
    assert got.sections[2].text.strip() == "Second."
    assert all(s.page is None for s in got.sections)


def test_txt_in_cp1252_is_read(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_bytes("Café meeting – agreed".encode("cp1252"))  # noqa: RUF001
    got = ex.extract(path, "txt")
    assert len(got.sections) == 1
    assert got.sections[0].text == "Café meeting – agreed"  # noqa: RUF001
    assert got.sections[0].heading == ""
    assert got.sections[0].page is None


def test_pptx_that_is_not_a_zip_is_damaged(tmp_path: Path) -> None:
    path = tmp_path / "bad.pptx"
    path.write_bytes(b"not a zip")
    with pytest.raises(DocumentError) as err:
        ex.extract(path, "pptx")
    assert err.value.code == "damaged"


def test_extract_stops_when_asked(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "a.pdf", [NOTICE, NOTICE, NOTICE])
    calls = {"n": 0}

    def stop() -> bool:
        calls["n"] += 1
        return calls["n"] > 1

    got = ex.extract(path, "pdf", stop=stop)
    assert len(got.sections) == 1


def test_on_page_reports_progress(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "a.pdf", [NOTICE, NOTICE, NOTICE])
    seen: list[tuple[int, int]] = []
    ex.extract(path, "pdf", on_page=lambda done, total: seen.append((done, total)))
    assert seen == [(1, 3), (2, 3), (3, 3)]
