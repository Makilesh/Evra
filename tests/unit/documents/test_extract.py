"""Reading text out of PDF, Word, PowerPoint, Markdown and text files (made-up files)."""

from __future__ import annotations

import zipfile
from pathlib import Path
from typing import Any

import pypdf
import pytest

from evra.documents import extract as ex
from evra.documents.errors import DocumentError
from tools.document_files import (
    make_docx,
    make_locked_pdf,
    make_owner_locked_pdf,
    make_pdf,
    make_pptx,
)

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


@pytest.mark.parametrize("algorithm", ["AES-256", "AES-128"])
def test_aes_pdf_with_only_an_owner_password_is_read(tmp_path: Path, algorithm: str) -> None:
    path = make_owner_locked_pdf(tmp_path / "owner.pdf", "secret", algorithm)
    assert pypdf.PdfReader(str(path)).is_encrypted
    assert ex.probe(path, "pdf") == 1
    got = ex.extract(path, "pdf")
    assert [s.text for s in got.sections] == ["The notice period is thirty days for either party."]


def test_pdf_reading_uses_only_public_pypdf_names() -> None:
    """A pypdf upgrade that moves a private module would break every PDF."""
    source = Path(ex.__file__).read_text(encoding="utf-8")
    assert "pypdf._" not in source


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


def test_pptx_reads_tables_one_row_a_line(tmp_path: Path) -> None:
    """Text in a slide's table (a graphic frame, not a shape) is read, one row a line with cells
    joined as a Word table's are; empty cells (as merged ones are) are left out."""
    path = make_pptx(
        tmp_path / "a.pptx",
        [("Pricing", "Plans for next year.", ""), ("Roadmap", "Search ships in March.", "")],
        tables=["Plan|Seats|Price\nTeam|10|£120\nScale||£900"],
    )
    got = ex.extract(path, "pptx")
    assert got.sections[0].text == (
        "Pricing\nPlans for next year.\nPlan | Seats | Price\nTeam | 10 | £120\nScale | £900"
    )
    assert got.sections[1].text == "Roadmap\nSearch ships in March."


def test_pptx_reads_a_slide_that_holds_only_a_table(tmp_path: Path) -> None:
    path = make_pptx(tmp_path / "a.pptx", [("", "", "")], tables=["Region|Revenue\nNorth|4,200"])
    got = ex.extract(path, "pptx")
    assert [(s.page, s.heading, s.text) for s in got.sections] == [
        (1, "", "Region | Revenue\nNorth | 4,200")
    ]


def test_pptx_reads_shapes_inside_a_group(tmp_path: Path) -> None:
    path = make_pptx(tmp_path / "a.pptx", [("Pricing", "Seats cost 12 pounds.", "")], grouped=True)
    got = ex.extract(path, "pptx")
    assert got.sections[0].text == "Pricing\nSeats cost 12 pounds."


def _sp(text: str, inner: str = "") -> str:
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="9" name="s"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
        f"<p:txBody><a:bodyPr/><a:p><a:r><a:t>{text}</a:t></a:r></a:p></p:txBody>{inner}</p:sp>"
    )


def _frame(cell: str, inner: str = "") -> str:
    return (
        "<p:graphicFrame><a:graphic><a:graphicData><a:tbl><a:tr><a:tc><a:txBody><a:bodyPr/>"
        f"<a:p><a:r><a:t>{cell}</a:t></a:r></a:p></a:txBody>{inner}</a:tc></a:tr></a:tbl>"
        "</a:graphicData></a:graphic></p:graphicFrame>"
    )


def test_pptx_nested_shapes_and_tables_are_read_once(tmp_path: Path) -> None:
    """A crafted slide nests a shape in a shape and a table in a table's cell: each piece of
    text is read once, not again at each level. Group shapes are still walked."""
    crafted = (
        "<p:grpSp><p:nvGrpSpPr/><p:grpSpPr/>"
        + _sp("Grouped words")
        + "</p:grpSp>"
        + _sp("Outer words", inner=_sp("Inner words"))
        + _frame("Outer cell", inner=_frame("Nested cell"))
    )
    path = make_pptx(tmp_path / "a.pptx", [("Pricing", "", "")], extra=[crafted])
    (section,) = ex.extract(path, "pptx").sections
    for piece in ("Pricing", "Grouped words", "Outer words", "Inner words", "Outer cell"):
        assert section.text.count(piece) == 1, piece
    assert section.text.count("Nested cell") == 1


@pytest.mark.parametrize("ext", ["txt", "md", "pptx", "pdf", "docx"])
def test_a_document_with_too_much_text_is_damaged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ext: str
) -> None:
    assert ex.MAX_TEXT_CHARS == 50_000_000
    monkeypatch.setattr(ex, "MAX_TEXT_CHARS", 40)
    text = "The notice period is thirty days for either party, and more."
    path = tmp_path / f"a.{ext}"
    if ext == "pptx":
        make_pptx(path, [("Terms", text, "")])
    elif ext == "pdf":
        make_pdf(path, [text])
    elif ext == "docx":
        make_docx(path, [("Normal", text)])
    else:
        path.write_text(text, encoding="utf-8")
    with pytest.raises(DocumentError) as err:
        ex.extract(path, ext)
    assert err.value.code == "damaged"
    monkeypatch.setattr(ex, "MAX_TEXT_CHARS", 1000)
    assert ex.extract(path, ext).sections  # under the cap it reads


def test_pptx_nested_paragraphs_count_each_word_once(tmp_path: Path) -> None:
    crafted = (
        '<p:sp><p:nvSpPr><p:cNvPr id="9" name="s"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr/>'
        "<p:txBody><a:bodyPr/><a:p><a:r><a:t>Outer words</a:t></a:r>"
        "<a:p><a:r><a:t>Inner words</a:t></a:r></a:p></a:p></p:txBody></p:sp>"
    )
    path = make_pptx(tmp_path / "a.pptx", [("", "", "")], extra=[crafted])
    (section,) = ex.extract(path, "pptx").sections
    assert section.text.count("Outer words") == 1
    assert section.text.count("Inner words") == 1


def test_the_text_cap_stops_a_pdf_read_early(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The cap is checked as each section is kept, so a long document stops at the page that
    passes it instead of being read whole first."""
    monkeypatch.setattr(ex, "MAX_TEXT_CHARS", 150)
    path = make_pdf(tmp_path / "a.pdf", [NOTICE] * 10)
    seen: list[int] = []
    with pytest.raises(DocumentError) as err:
        ex.extract(path, "pdf", on_page=lambda done, total: seen.append(done))
    assert err.value.code == "damaged"
    assert len(seen) < 10


def test_the_text_cap_stops_word_and_markdown_lines_early(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ex, "MAX_TEXT_CHARS", 100)
    builder = ex._Builder()
    builder.line("x" * 60)
    with pytest.raises(DocumentError) as err:
        builder.line("y" * 60)  # before the section is kept, not at done()
    assert err.value.code == "damaged"


def test_a_heading_is_cut_to_500_characters(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_text("# " + "H" * 2000 + "\nNotice is thirty days.", encoding="utf-8")
    (section,) = ex.extract(path, "md").sections
    assert section.heading == "H" * 500


def test_pptx_notes_linked_three_times_are_read_once(tmp_path: Path) -> None:
    path = make_pptx(
        tmp_path / "a.pptx",
        [("Pricing", "Seats cost 12 pounds.", "Mention the discount.")],
        notes_links=3,
    )
    (section,) = ex.extract(path, "pptx").sections
    assert section.text.count("Mention the discount.") == 1


def test_word_heading_levels_are_kept_to_nine() -> None:
    assert ex._heading_level("Heading 50000") == 9
    assert ex._heading_level("Heading 0") == 1
    builder = ex._Builder()
    for level in range(1, 40):
        builder.heading(ex._heading_level(f"Heading {level * 1000}") or 1, f"H{level}")
        builder.heading(level, f"L{level}")
    builder.line("Notice is thirty days.")
    (section,) = builder.done()
    assert len(section.heading.split(ex._PATH_JOIN)) <= 9


def test_headings_with_no_body_count_toward_the_text_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(ex, "MAX_TEXT_CHARS", 100)
    builder = ex._Builder()
    builder.heading(1, "A" * 60)
    with pytest.raises(DocumentError) as err:
        builder.heading(1, "B" * 60)
    assert err.value.code == "damaged"


def _rewrite(path: Path, parts: dict[str, str]) -> None:
    """Swap these parts of a made-up PowerPoint file for crafted ones."""
    with zipfile.ZipFile(path) as z:
        members = {n: z.read(n) for n in z.namelist()}
    members.update({n: t.encode("utf-8") for n, t in parts.items()})
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in members.items():
            z.writestr(name, data)


_PML = (
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
)
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
_SLIDE_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/slide"


def test_pptx_listing_too_many_slides_is_refused_while_counting(tmp_path: Path) -> None:
    path = make_pptx(tmp_path / "a.pptx", [("Pricing", "Seats cost 12 pounds.", "")])
    ids = "".join(f'<p:sldId id="{256 + n}" r:id="rId{n}"/>' for n in range(1, 3001))
    rels = "".join(
        f'<Relationship Id="rId{n}" Type="{_SLIDE_REL}" Target="slides/slide{n}.xml"/>'
        for n in range(1, 3001)
    )
    _rewrite(
        path,
        {
            "ppt/presentation.xml": f"<p:presentation {_PML}><p:sldIdLst>{ids}</p:sldIdLst>"
            "</p:presentation>",
            "ppt/_rels/presentation.xml.rels": f'<Relationships xmlns="{_PKG}">{rels}'
            "</Relationships>",
        },
    )
    for call in (ex.probe, ex.extract):
        with pytest.raises(DocumentError) as err:
            call(path, "pptx")
        assert err.value.code == "too_many_pages"
    with zipfile.ZipFile(path) as z, pytest.raises(DocumentError) as listed:
        ex._slide_paths(z)  # raises while listing, once the count passes the cap
    assert listed.value.code == "too_many_pages"


def test_pptx_notes_part_shared_by_two_slides_is_parsed_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_pptx(
        tmp_path / "a.pptx",
        [("One", "First slide.", "Shared notes."), ("Two", "Second slide.", "")],
    )
    rel = (
        f'<Relationships xmlns="{_PKG}"><Relationship Id="rId1" Type="http://schemas.'
        'openxmlformats.org/officeDocument/2006/relationships/notesSlide" '
        'Target="../notesSlides/notesSlide1.xml"/></Relationships>'
    )
    _rewrite(path, {"ppt/slides/_rels/slide2.xml.rels": rel})
    parsed: list[str] = []
    real = ex._xml

    def counting(z: zipfile.ZipFile, name: str) -> Any:
        parsed.append(name)
        return real(z, name)

    monkeypatch.setattr(ex, "_xml", counting)
    got = ex.extract(path, "pptx")
    assert parsed.count("ppt/notesSlides/notesSlide1.xml") == 1
    assert sum(s.text.count("Shared notes.") for s in got.sections) == 1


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


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be"])
def test_utf16_text_with_a_byte_order_mark_is_read(tmp_path: Path, encoding: str) -> None:
    """Notepad's "Unicode" (UTF-16 with a byte order mark), little or big endian."""
    text = "Café notice period – thirty days.\n日本 office"  # noqa: RUF001
    bom = {"utf-16": b"", "utf-16-le": b"\xff\xfe", "utf-16-be": b"\xfe\xff"}[encoding]
    for ext in ("txt", "md"):
        path = tmp_path / f"a.{ext}"
        path.write_bytes(bom + text.encode(encoding))
        got = ex.extract(path, ext)
        assert got.sections[0].text == text, ext


def test_utf8_with_a_byte_order_mark_is_read(tmp_path: Path) -> None:
    path = tmp_path / "a.md"
    path.write_bytes(b"\xef\xbb\xbf" + "# Café\nNotice is thirty days.".encode())
    got = ex.extract(path, "md")
    assert [(s.heading, s.text) for s in got.sections] == [("Café", "Notice is thirty days.")]


def test_text_full_of_nul_bytes_has_no_text(tmp_path: Path) -> None:
    """UTF-16 with no byte order mark, or a binary file named .txt: not shown Ready with junk."""
    path = tmp_path / "a.txt"
    path.write_bytes("The notice period is thirty days.".encode("utf-16-le"))
    assert ex.extract(path, "txt").sections == []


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


def _patch_page_texts(monkeypatch: pytest.MonkeyPatch, texts: list[str]) -> None:
    pages = iter(texts)
    monkeypatch.setattr(pypdf.PageObject, "extract_text", lambda self, *a, **k: next(pages))


def test_pdf_ligatures_fold_to_letters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Helvetica in the test PDF cannot carry these code points, so the page text is patched in.
    path = make_pdf(tmp_path / "a.pdf", [NOTICE])
    _patch_page_texts(monkeypatch, ["\ufb01nal \ufb02ow of the o\ufb03ce staff list"])
    got = ex.extract(path, "pdf")
    assert got.sections[0].text == "final flow of the office staff list"


def test_clean_pdf_text_keeps_meaningful_characters() -> None:
    kept = "m\u00b2 \u00bd \u2122 \u2026 \u2103 \u0645\u200d\u06cc"
    assert ex._clean_pdf_text(kept) == kept
    assert ex._clean_pdf_text("a\x00b\x07c\n\td") == "abc\n\td"


def test_pdf_page_of_cid_junk_is_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = make_pdf(tmp_path / "a.pdf", [NOTICE, NOTICE, NOTICE])
    _patch_page_texts(monkeypatch, ["(cid:3)(cid:17)(cid:42)" * 10, "\ufffd" * 40, NOTICE])
    got = ex.extract(path, "pdf")
    assert [s.page for s in got.sections] == [3]
    assert got.skipped_pages == 2


_SLIDES = [
    ("One", "First slide body.", ""),
    ("Two", "Second slide body.", ""),
    ("Three", "Third.", ""),
]


def test_pptx_stops_when_asked(tmp_path: Path) -> None:
    path = make_pptx(tmp_path / "a.pptx", _SLIDES)
    calls = {"n": 0}

    def stop() -> bool:
        calls["n"] += 1
        return calls["n"] > 1

    got = ex.extract(path, "pptx", stop=stop)
    assert [s.heading for s in got.sections] == ["One"]


def test_pptx_on_page_reports_progress(tmp_path: Path) -> None:
    path = make_pptx(tmp_path / "a.pptx", _SLIDES)
    seen: list[tuple[int, int]] = []
    ex.extract(path, "pptx", on_page=lambda done, total: seen.append((done, total)))
    assert seen == [(1, 3), (2, 3), (3, 3)]


def test_txt_checks_stop_once_and_reports_one_page(tmp_path: Path) -> None:
    path = tmp_path / "a.txt"
    path.write_text("Some plain text.", encoding="utf-8")
    seen: list[tuple[int, int]] = []
    got = ex.extract(path, "txt", on_page=lambda d, t: seen.append((d, t)))
    assert len(got.sections) == 1
    assert seen == [(1, 1)]
    stopped = ex.extract(path, "txt", stop=lambda: True, on_page=lambda d, t: seen.append((d, t)))
    assert stopped == ex.Extracted([], 0, 0)
    assert seen == [(1, 1)]


class _Boom(Exception):
    pass


def test_callback_errors_are_not_reported_as_damaged(tmp_path: Path) -> None:
    def boom(done: int, total: int) -> None:
        raise _Boom

    pdf = make_pdf(tmp_path / "a.pdf", [NOTICE])
    pptx = make_pptx(tmp_path / "a.pptx", _SLIDES)
    txt = tmp_path / "a.txt"
    txt.write_text("Some plain text.", encoding="utf-8")
    for path, ext in ((pdf, "pdf"), (pptx, "pptx"), (txt, "txt")):
        with pytest.raises(_Boom):
            ex.extract(path, ext, on_page=boom)
    with pytest.raises(_Boom):
        ex.extract(pdf, "pdf", stop=boom_stop)


def boom_stop() -> bool:
    raise _Boom


def _zip(path: Path, sizes: list[int]) -> Path:
    import zipfile

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for i, n in enumerate(sizes):
            z.writestr(f"part{i}.xml", b"a" * n)
    return path


def test_docx_with_a_huge_part_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ex, "_MAX_PART_BYTES", 1024 * 1024)
    monkeypatch.setattr(ex, "_MAX_UNPACKED_BYTES", 2 * 1024 * 1024)
    path = _zip(tmp_path / "bomb.docx", [1024 * 1024 + 1])
    assert path.stat().st_size < 100_000
    with pytest.raises(DocumentError) as e:
        ex.probe(path, "docx")
    assert e.value.code == "damaged"
    with pytest.raises(DocumentError) as e2:
        ex.extract(path, "docx")
    assert e2.value.code == "damaged"


def test_docx_whose_parts_add_up_too_big_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ex, "_MAX_PART_BYTES", 1024 * 1024)
    monkeypatch.setattr(ex, "_MAX_UNPACKED_BYTES", 2 * 1024 * 1024)
    path = _zip(tmp_path / "many.docx", [900_000, 900_000, 900_000])
    with pytest.raises(DocumentError) as e:
        ex.probe(path, "docx")
    assert e.value.code == "damaged"


def test_docx_header_lying_about_size_is_still_caught(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The header claims a small part, with a CRC that matches that prefix, and hides more data
    after it: only counting the real inflated bytes against the cap catches this."""
    import struct
    import zlib

    monkeypatch.setattr(ex, "_MAX_PART_BYTES", 1024 * 1024)
    path = _zip(tmp_path / "lie.docx", [3 * 1024 * 1024])
    raw = bytearray(path.read_bytes())
    entry = raw.rindex(b"PK\x01\x02")  # the only central directory record
    struct.pack_into("<L", raw, entry + 16, zlib.crc32(b"a" * 100))
    struct.pack_into("<L", raw, entry + 24, 100)
    path.write_bytes(bytes(raw))
    with pytest.raises(DocumentError) as e:
        ex.probe(path, "docx")
    assert e.value.code == "damaged"


def test_docx_with_an_undecodable_part_name_is_damaged(tmp_path: Path) -> None:
    path = _zip(tmp_path / "name.docx", [10])
    raw = bytearray(path.read_bytes())
    entry = raw.rindex(b"PK\x01\x02")
    raw[entry + 9] |= 0x08  # general purpose flag bit 11: the name is UTF-8
    raw[entry + 46] = 0xFF  # which this first byte of the name is not
    path.write_bytes(bytes(raw))
    with pytest.raises(DocumentError) as e:
        ex.probe(path, "docx")
    assert e.value.code == "damaged"


def test_an_ordinary_docx_still_reads(tmp_path: Path) -> None:
    path = make_docx(tmp_path / "ok.docx", [("Heading 1", "Terms"), ("Normal", NOTICE)])
    assert ex.probe(path, "docx") == 0
    assert NOTICE in ex.extract(path, "docx").sections[0].text


def _recompress(src: Path, dst: Path, how: int) -> Path:
    import zipfile

    with zipfile.ZipFile(src) as r, zipfile.ZipFile(dst, "w", how) as w:
        for info in r.infolist():
            w.writestr(info.filename, r.read(info.filename))
    return dst


def test_docx_with_a_bzip2_member_is_refused(tmp_path: Path) -> None:
    import zipfile

    ok = make_docx(tmp_path / "ok.docx", [("Normal", NOTICE)])
    bad = _recompress(ok, tmp_path / "bz.docx", zipfile.ZIP_BZIP2)
    with pytest.raises(DocumentError) as e:
        ex.probe(bad, "docx")
    assert e.value.code == "damaged"


def test_pptx_with_a_bzip2_member_is_refused(tmp_path: Path) -> None:
    import zipfile

    ok = make_pptx(tmp_path / "ok.pptx", _SLIDES)
    bad = _recompress(ok, tmp_path / "bz.pptx", zipfile.ZIP_BZIP2)
    with pytest.raises(DocumentError) as e:
        ex.probe(bad, "pptx")
    assert e.value.code == "damaged"
    assert ex.probe(ok, "pptx") == 3


def test_pptx_with_an_undecodable_part_name_is_damaged(tmp_path: Path) -> None:
    path = make_pptx(tmp_path / "name.pptx", _SLIDES)
    raw = bytearray(path.read_bytes())
    entry = raw.rindex(b"PK\x01\x02")
    raw[entry + 9] |= 0x08  # general purpose flag bit 11: the name is UTF-8
    raw[entry + 46] = 0xFF  # which this first byte of the name is not
    path.write_bytes(bytes(raw))
    with pytest.raises(DocumentError) as e:
        ex.probe(path, "pptx")
    assert e.value.code == "damaged"


def test_pptx_whose_parts_add_up_too_big_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import zipfile

    monkeypatch.setattr(ex, "_MAX_PART_BYTES", 1024 * 1024)
    monkeypatch.setattr(ex, "_MAX_UNPACKED_BYTES", 2 * 1024 * 1024)
    path = make_pptx(tmp_path / "big.pptx", _SLIDES)
    with zipfile.ZipFile(path, "a", zipfile.ZIP_DEFLATED) as z:
        for i in range(3):
            z.writestr(f"ppt/media/part{i}.bin", b"a" * 900_000)
    for read in (ex.probe, ex.extract):
        with pytest.raises(DocumentError) as e:
            read(path, "pptx")
        assert e.value.code == "damaged"
