"""Builds small made-up PDF, Word and PowerPoint files for tests, so no real document is ever used.

The PDF and PowerPoint files are written by hand (the smallest valid parts); Word goes through
python-docx and the locked PDFs through pypdf's own writer (RC4, or AES with `cryptography`).
"""

from __future__ import annotations

import zipfile
from collections.abc import Sequence
from pathlib import Path
from xml.sax.saxutils import escape

import docx
import pypdf


def _pdf_string(text: str) -> bytes:
    raw = text.encode("latin-1", "replace")
    return raw.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def _page_stream(text: str) -> bytes:
    lines = [text[i : i + 80] for i in range(0, len(text), 80)] or [""]
    parts = [b"BT /F1 12 Tf 14 TL 40 740 Td"]
    for line in lines:
        parts.append(b"(" + _pdf_string(line) + b") Tj T*")
    parts.append(b"ET")
    return b"\n".join(parts)


def make_pdf(path: Path, pages: Sequence[str | None]) -> Path:
    """Write a PDF with one page per item; None is a page with no text layer."""
    # Objects: 1 catalog, 2 page tree, 3 font, then (page, content) pairs.
    bodies: list[bytes] = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    kids: list[str] = []
    for text in pages:
        page_no = len(bodies) + 1
        kids.append(f"{page_no} 0 R")
        base = (
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            "/Resources << /Font << /F1 3 0 R >> >>"
        )
        if text is None:
            bodies.append((base + " >>").encode("ascii"))
        else:
            bodies.append((base + f" /Contents {page_no + 1} 0 R >>").encode("ascii"))
            stream = _page_stream(text)
            bodies.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    bodies[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    bodies[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>".encode("ascii")

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for number, body in enumerate(bodies, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref_at = len(out)
    out += b"xref\n0 %d\n" % (len(bodies) + 1)
    out += b"0000000000 65535 f \n"
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(bodies) + 1,
        xref_at,
    )
    path.write_bytes(bytes(out))
    return path


def make_locked_pdf(path: Path, password: str) -> Path:
    """Write a one-page PDF that needs a password to open (RC4-128, no extra package needed)."""
    make_pdf(path, ["A page that only opens with the password."])
    writer = pypdf.PdfWriter(clone_from=str(path))
    writer.encrypt(password, algorithm="RC4-128")
    with path.open("wb") as fh:
        writer.write(fh)
    return path


def make_owner_locked_pdf(path: Path, owner_password: str, algorithm: str = "AES-256") -> Path:
    """Write a one-page PDF encrypted with only an owner password (it opens with no password,
    as most "protected" PDFs do); AES needs the `cryptography` package, which Evra ships."""
    make_pdf(path, ["The notice period is thirty days for either party."])
    writer = pypdf.PdfWriter(clone_from=str(path))
    writer.encrypt("", owner_password=owner_password, algorithm=algorithm)
    with path.open("wb") as fh:
        writer.write(fh)
    return path


def make_docx(path: Path, blocks: Sequence[tuple[str, str]]) -> Path:
    """Write a Word file. Each block is (style, text): "Heading 1", "Heading 2", "Normal", or
    "TABLE" whose text is rows split by newline and cells split by "|"."""
    document = docx.Document()
    for style, text in blocks:
        if style == "TABLE":
            rows = [row.split("|") for row in text.split("\n")]
            table = document.add_table(rows=len(rows), cols=len(rows[0]))
            for r, cells in enumerate(rows):
                for c, cell in enumerate(cells):
                    table.cell(r, c).text = cell
        else:
            document.add_paragraph(text, style=style)
    document.save(str(path))
    return path


_NS = (
    'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
    'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
    'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main"'
)
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _paragraphs(text: str) -> str:
    return "".join(f"<a:p><a:r><a:t>{escape(line)}</a:t></a:r></a:p>" for line in text.split("\n"))


def _shape(ph: str, text: str) -> str:
    return (
        '<p:sp><p:nvSpPr><p:cNvPr id="1" name="s"/><p:cNvSpPr/>'
        f'<p:nvPr><p:ph type="{ph}"/></p:nvPr>'
        f"</p:nvSpPr><p:spPr/><p:txBody><a:bodyPr/>{_paragraphs(text)}</p:txBody></p:sp>"
    )


def _table(text: str) -> str:
    """A slide table (a graphic frame): rows split by newline, cells by "|"."""
    rows = "".join(
        "<a:tr>"
        + "".join(f"<a:tc><a:txBody><a:bodyPr/>{_paragraphs(c)}</a:txBody></a:tc>" for c in row)
        + "</a:tr>"
        for row in (line.split("|") for line in text.split("\n"))
    )
    return (
        '<p:graphicFrame><p:nvGraphicFramePr><p:cNvPr id="2" name="t"/><p:cNvGraphicFramePr/>'
        "<p:nvPr/></p:nvGraphicFramePr><p:xfrm/><a:graphic><a:graphicData "
        'uri="http://schemas.openxmlformats.org/drawingml/2006/table">'
        f"<a:tbl><a:tblGrid/>{rows}</a:tbl></a:graphicData></a:graphic></p:graphicFrame>"
    )


def _group(inner: str) -> str:
    return (
        '<p:grpSp><p:nvGrpSpPr><p:cNvPr id="3" name="g"/><p:cNvGrpSpPr/><p:nvPr/></p:nvGrpSpPr>'
        f"<p:grpSpPr/>{inner}</p:grpSp>"
    )


def _rels(items: Sequence[tuple[str, str, str]]) -> str:
    body = "".join(
        f'<Relationship Id="{rid}" Type="{_REL}/{kind}" Target="{target}"/>'
        for rid, kind, target in items
    )
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{body}</Relationships>'
    )


def make_pptx(
    path: Path,
    slides: Sequence[tuple[str, str, str]],
    *,
    tables: Sequence[str] = (),
    grouped: bool = False,
    extra: Sequence[str] = (),
    notes_links: int = 1,
) -> Path:
    """Write a PowerPoint file; each slide is (title, body, notes). Empty strings are left out.
    `tables[n]`, when given and not empty, adds a table after slide n+1's body (rows split by
    newline, cells by "|"); `grouped` puts each body inside a group shape; `extra[n]` is raw
    shape XML added to slide n+1's shape tree (for crafted, odd slides); `notes_links` is how
    many relationships of a slide point at its one notes part."""
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    overrides = [
        '<Override PartName="/ppt/presentation.xml" ContentType="application/vnd.openxmlformats-'
        'officedocument.presentationml.presentation.main+xml"/>'
    ]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("_rels/.rels", _rels([("rId1", "officeDocument", "ppt/presentation.xml")]))
        ids = "".join(f'<p:sldId id="{256 + n}" r:id="rId{n}"/>' for n in range(1, len(slides) + 1))
        z.writestr(
            "ppt/presentation.xml",
            f"{head}<p:presentation {_NS}><p:sldIdLst>{ids}</p:sldIdLst></p:presentation>",
        )
        z.writestr(
            "ppt/_rels/presentation.xml.rels",
            _rels(
                [(f"rId{n}", "slide", f"slides/slide{n}.xml") for n in range(1, len(slides) + 1)]
            ),
        )
        for n, (title, body, notes) in enumerate(slides, start=1):
            shapes = ""
            if title:
                shapes += _shape("title", title)
            if body:
                shapes += _group(_shape("body", body)) if grouped else _shape("body", body)
            if n <= len(tables) and tables[n - 1]:
                shapes += _table(tables[n - 1])
            if n <= len(extra):
                shapes += extra[n - 1]
            z.writestr(
                f"ppt/slides/slide{n}.xml",
                f"{head}<p:sld {_NS}><p:cSld><p:spTree>{shapes}</p:spTree></p:cSld></p:sld>",
            )
            rels: list[tuple[str, str, str]] = []
            if notes:
                rels.extend(
                    (f"rId{k}", "notesSlide", f"../notesSlides/notesSlide{n}.xml")
                    for k in range(1, notes_links + 1)
                )
                z.writestr(
                    f"ppt/notesSlides/notesSlide{n}.xml",
                    f"{head}<p:notes {_NS}><p:cSld><p:spTree>{_shape('body', notes)}"
                    f"{_shape('sldNum', '7')}</p:spTree></p:cSld></p:notes>",
                )
                overrides.append(
                    f'<Override PartName="/ppt/notesSlides/notesSlide{n}.xml" '
                    'ContentType="application/vnd.openxmlformats-officedocument.'
                    'presentationml.notesSlide+xml"/>'
                )
            z.writestr(f"ppt/slides/_rels/slide{n}.xml.rels", _rels(rels))
            overrides.append(
                f'<Override PartName="/ppt/slides/slide{n}.xml" ContentType="application/'
                'vnd.openxmlformats-officedocument.presentationml.slide+xml"/>'
            )
        z.writestr(
            "[Content_Types].xml",
            f'{head}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/'
            'vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f"{''.join(overrides)}</Types>",
        )
    return path
