"""Turns a file on disk into sections of text (page, heading, text). No database, no UI.

Logs carry counts and page numbers only, at DEBUG; never file names or document text.
"""

from __future__ import annotations

import posixpath
import re
import unicodedata
import zipfile
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import structlog
from lxml import etree

from evra.documents.errors import DocumentError

log = structlog.get_logger(__name__)

EXTS: tuple[str, ...] = ("pdf", "docx", "pptx", "txt", "md")
MAX_PAGES = 2000
MIN_PAGE_CHARS = 20
MAX_TEXT_CHARS = 50_000_000  # all text read from one document; a real one is far below this
MAX_HEADING_CHARS = 500  # one heading's title, as the outline keeps it
MAX_HEADING_LEVEL = 9  # Word's Heading 1-9; a deeper (or made-up) level counts as 9
_MAX_PART_BYTES = 100 * 1024 * 1024  # one unpacked zip part; guards against zip bombs
_MAX_UNPACKED_BYTES = 200 * 1024 * 1024  # all parts of one zip together
_PATH_JOIN = " › "  # noqa: RUF001

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_PKG_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_NOTES_SKIP = {"sldImg", "sldNum", "hdr", "ftr", "dt"}
_TEXT_HOLDERS = {f"{_P}sp", f"{_P}graphicFrame"}


@dataclass(frozen=True)
class Section:
    page: int | None
    heading: str
    text: str


@dataclass(frozen=True)
class Extracted:
    sections: list[Section]
    pages: int
    skipped_pages: int


class _Kept:
    """The sections kept from one document, with their running size: passing MAX_TEXT_CHARS
    refuses the document as damaged at once, as the other size caps do, before more is read."""

    def __init__(self) -> None:
        self.sections: list[Section] = []
        self._chars = 0

    def check(self, pending: int) -> None:
        if self._chars + pending > MAX_TEXT_CHARS:
            raise DocumentError("damaged")

    def count(self, size: int) -> None:
        """Text kept outside a section (a heading with no body yet)."""
        self.check(size)
        self._chars += size

    def add(self, section: Section) -> None:
        size = len(section.text) + len(section.heading)
        self.check(size)
        self._chars += size
        self.sections.append(section)


def _ignore(done: int, total: int) -> None:
    return None


def _never() -> bool:
    return False


# ---------------------------------------------------------------- PDF


def _open_pdf(path: Path) -> Any:
    """Open a PDF and return the reader; locked and unreadable files raise DocumentError."""
    import pypdf
    from pypdf import PasswordType

    try:
        reader = pypdf.PdfReader(str(path))
        if reader.is_encrypted:
            try:
                opened = reader.decrypt("")
            except Exception as exc:  # DependencyError (no crypto package), PdfReadError, ...
                raise DocumentError("locked") from exc
            if opened == PasswordType.NOT_DECRYPTED:
                raise DocumentError("locked")
        count = len(reader.pages)
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError("damaged") from exc
    if count > MAX_PAGES:
        raise DocumentError("too_many_pages")
    return reader


_LIGATURES = {
    0xFB00: "ff",
    0xFB01: "fi",
    0xFB02: "fl",
    0xFB03: "ffi",
    0xFB04: "ffl",
    0xFB05: "st",
    0xFB06: "st",
}
_CID = re.compile(r"\(cid:\d+\)")


def _clean_pdf_text(text: str) -> str:
    """Fold the Latin ligatures into letters and drop control characters, nothing else: NFC keeps
    m2, fractions, the trademark sign and joiners (needed by Persian and Indic text) as they are."""
    text = unicodedata.normalize("NFC", text).translate(_LIGATURES)
    return "".join(c for c in text if c in "\n\t" or unicodedata.category(c) != "Cc").strip()


def _readable_length(text: str) -> int:
    """Length of the text once font-mapping junk, (cid:N) tokens and U+FFFD, is taken out."""
    return len(_CID.sub("", text).replace("\ufffd", "").strip())


def _extract_pdf(
    path: Path, on_page: Callable[[int, int], None], stop: Callable[[], bool]
) -> Extracted:
    reader = _open_pdf(path)
    total = len(reader.pages)
    kept = _Kept()
    skipped = 0
    for n in range(1, total + 1):
        if stop():
            break
        text = ""
        try:
            raw = reader.pages[n - 1].extract_text()
            text = _clean_pdf_text(raw) if raw else ""
        except Exception:
            log.debug("pdf page unreadable", page=n)
        if _readable_length(text) >= MIN_PAGE_CHARS:
            kept.add(Section(n, "", text))
        else:
            skipped += 1
        on_page(n, total)
    return Extracted(kept.sections, total, skipped)


# ---------------------------------------------------------------- PPTX


_PLAIN_COMPRESSION = (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)


def _check_compression(info: zipfile.ZipInfo) -> None:
    """Office files only use stored or deflate. bzip2 and lzma members cannot be read in capped
    pieces, so they are refused before anything is decompressed."""
    if info.compress_type not in _PLAIN_COMPRESSION:
        raise DocumentError("damaged")


def _xml(z: zipfile.ZipFile, name: str) -> Any:
    parser = etree.XMLParser(resolve_entities=False, no_network=True)
    _check_compression(z.getinfo(name))
    with z.open(name) as fh:
        data = fh.read(_MAX_PART_BYTES + 1)
    if len(data) > _MAX_PART_BYTES:
        raise DocumentError("damaged")
    return etree.fromstring(data, parser)


def _rel_map(z: zipfile.ZipFile, rels_name: str, base_dir: str) -> dict[str, tuple[str, str]]:
    """Relationship id -> (type, target path inside the zip)."""
    if rels_name not in z.namelist():
        return {}
    out: dict[str, tuple[str, str]] = {}
    for rel in _xml(z, rels_name).iter(f"{_PKG_REL}Relationship"):
        target = rel.get("Target", "")
        if rel.get("TargetMode") == "External":
            continue
        full = (
            target.lstrip("/")
            if target.startswith("/")
            else posixpath.normpath(posixpath.join(base_dir, target))
        )
        out[rel.get("Id", "")] = (rel.get("Type", ""), full)
    return out


def _shape_text(shape: Any) -> str:
    """One line a paragraph; a run in a paragraph nested in another counts for the inner one
    only, so no text is read twice."""
    lines = []
    for para in shape.iter(f"{_A}p"):
        line = "".join(
            t.text or "" for t in para.iter(f"{_A}t") if next(t.iterancestors(f"{_A}p")) is para
        )
        if line.strip():
            lines.append(line.strip())
    return "\n".join(lines)


def _table_text(frame: Any) -> str:
    """A slide table's text, one row a line, its cells joined as a Word table's are; empty
    cells (merged ones are) left out. Only the frame's own table, its own rows and their own
    cells are walked; a cell's text includes anything nested in it, once."""
    table = frame.find(f"{_A}graphic/{_A}graphicData/{_A}tbl")
    if table is None:
        return ""
    lines = []
    for row in table.iterchildren(f"{_A}tr"):
        cells = [_shape_text(tc).replace("\n", " ") for tc in row.iterchildren(f"{_A}tc")]
        cells = [c for c in cells if c]
        if cells:
            lines.append(" | ".join(cells))
    return "\n".join(lines)


def _ph_type(shape: Any) -> str | None:
    ph = shape.find(f".//{_P}nvPr/{_P}ph")
    return None if ph is None else (ph.get("type") or "body")


def _slide_paths(z: zipfile.ZipFile) -> list[str]:
    pres = _xml(z, "ppt/presentation.xml")
    rels = _rel_map(z, "ppt/_rels/presentation.xml.rels", "ppt")
    paths: dict[str, None] = {}  # each slide part once, in order
    for sld in pres.iter(f"{_P}sldId"):
        rel = rels.get(sld.get(f"{_R}id", ""))
        if rel is not None:
            paths[rel[1]] = None
            if len(paths) > MAX_PAGES:
                raise DocumentError("too_many_pages")
    return list(paths)


def _open_zip(path: Path) -> zipfile.ZipFile:
    try:
        return zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError, ValueError) as exc:  # ValueError: undecodable name
        raise DocumentError("damaged") from exc


def _pptx_count(path: Path) -> int:
    try:
        with _open_zip(path) as z:
            count = len(_slide_paths(z))
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError("damaged") from exc
    if count > MAX_PAGES:
        raise DocumentError("too_many_pages")
    return count


def _read_slide(z: zipfile.ZipFile, slide_path: str, seen_notes: set[str]) -> tuple[str, str]:
    """(title, text) of one slide with its notes after the body."""
    slide = _xml(z, slide_path)
    title = ""
    parts: list[str] = []
    # Shapes (in groups too) and tables (graphic frames), in the slide's order. One inside
    # another shape or frame is skipped: the outer one's text already holds it.
    for shape in slide.iter(f"{_P}sp", f"{_P}graphicFrame"):
        if any(a.tag in _TEXT_HOLDERS for a in shape.iterancestors()):
            continue
        if shape.tag == f"{_P}graphicFrame":
            text = _table_text(shape)
            if text:
                parts.append(text)
            continue
        text = _shape_text(shape)
        if not text:
            continue
        if _ph_type(shape) in ("title", "ctrTitle") and not title:
            title = text.replace("\n", " ")
        parts.append(text)
    base, name = posixpath.split(slide_path)
    rels = _rel_map(z, f"{base}/_rels/{name}.rels", base)
    notes = dict.fromkeys(
        target
        for kind, target in rels.values()
        if kind.endswith("/notesSlide") and target in z.namelist() and target not in seen_notes
    )  # each notes part once in the document, however many links point at it
    seen_notes.update(notes)
    for target in notes:
        for shape in _xml(z, target).iter(f"{_P}sp"):
            if _ph_type(shape) in _NOTES_SKIP:
                continue
            if any(a.tag in _TEXT_HOLDERS for a in shape.iterancestors()):
                continue
            text = _shape_text(shape)
            if text:
                parts.append(text)
    return title, "\n".join(parts)


def _extract_pptx(
    path: Path, on_page: Callable[[int, int], None], stop: Callable[[], bool]
) -> Extracted:
    _check_unpacked(path)
    total = _pptx_count(path)
    kept = _Kept()
    with _open_zip(path) as z:
        try:
            slide_paths = _slide_paths(z)
        except DocumentError:
            raise
        except Exception as exc:
            raise DocumentError("damaged") from exc
        seen_notes: set[str] = set()
        for n, slide_path in enumerate(slide_paths, start=1):
            if stop():
                break
            try:
                title, text = _read_slide(z, slide_path, seen_notes)
            except DocumentError:
                raise
            except Exception as exc:
                raise DocumentError("damaged") from exc
            if text:
                kept.add(Section(n, title, text))
            on_page(n, total)
    return Extracted(kept.sections, total, 0)


# ---------------------------------------------------------------- headings


class _Outline:
    """Tracks open headings so each section knows its path ("Scope > Data")."""

    def __init__(self) -> None:
        self._stack: list[tuple[int, str]] = []

    def open(self, level: int, title: str) -> None:
        level = min(max(level, 1), MAX_HEADING_LEVEL)
        while self._stack and self._stack[-1][0] >= level:
            self._stack.pop()
        self._stack.append((level, title[:MAX_HEADING_CHARS]))

    @property
    def path(self) -> str:
        return _PATH_JOIN.join(t for _, t in self._stack)


class _Builder:
    def __init__(self) -> None:
        self._kept = _Kept()
        self._outline = _Outline()
        self._lines: list[str] = []
        self._pending = 0  # characters in the lines not yet kept
        self._heading = ""

    def heading(self, level: int, title: str) -> None:
        self._flush()
        self._outline.open(level, title)
        self._heading = self._outline.path
        self._kept.count(len(self._heading))  # a run of headings with no body counts too

    def line(self, text: str) -> None:
        self._pending += len(text) + 1
        self._kept.check(self._pending + len(self._heading))
        self._lines.append(text)

    def _flush(self) -> None:
        text = "\n".join(self._lines).strip()
        if text:
            self._kept.add(Section(None, self._heading, text))
        self._lines = []
        self._pending = 0

    def done(self) -> list[Section]:
        self._flush()
        return self._kept.sections


# ---------------------------------------------------------------- DOCX


def _heading_level(style_name: str) -> int | None:
    if style_name == "Title":
        return 1
    if style_name.startswith("Heading"):
        digits = re.search(r"\d+", style_name)
        level = int(digits.group()) if digits else 1
        return min(max(level, 1), MAX_HEADING_LEVEL)
    return None


def _check_unpacked(path: Path) -> None:
    """Refuse a zip that unpacks too big, or whose header understates a part. ZipExtFile stops at
    the header's file_size, but python-docx reads whole parts, which inflates the full stream
    before cutting it to that size. So each part is read with the size raised past the cap, the
    real bytes are counted, and they must match what the header claimed."""
    total = 0
    try:
        with zipfile.ZipFile(path) as z:
            for info in z.infolist():
                _check_compression(info)
                declared = info.file_size
                info.file_size = _MAX_PART_BYTES + 1
                part = 0
                with z.open(info) as fh:
                    while block := fh.read(1024 * 1024):
                        part += len(block)
                        total += len(block)
                        if part > _MAX_PART_BYTES or total > _MAX_UNPACKED_BYTES:
                            raise DocumentError("damaged")
                if part != declared:
                    raise DocumentError("damaged")
    except DocumentError:
        raise
    except (  # ValueError covers a part name that will not decode
        zipfile.BadZipFile,
        OSError,
        zlib.error,
        EOFError,
        NotImplementedError,
        RuntimeError,
        ValueError,
    ):
        raise DocumentError("damaged") from None


def _extract_docx(path: Path) -> Extracted:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    if not zipfile.is_zipfile(path):
        raise DocumentError("damaged")
    _check_unpacked(path)
    builder = _Builder()
    try:
        document = docx.Document(str(path))
        for block in document.iter_inner_content():
            if isinstance(block, Paragraph):
                text = block.text.strip()
                if not text:
                    continue
                style = block.style.name if block.style is not None and block.style.name else ""
                level = _heading_level(style)
                if level is None:
                    builder.line(text)
                else:
                    builder.heading(level, text)
            elif isinstance(block, Table):
                for row in block.rows:
                    seen: set[int] = set()
                    cells = []
                    for cell in row.cells:
                        if id(cell._tc) in seen:  # merged cells repeat
                            continue
                        seen.add(id(cell._tc))
                        value = cell.text.strip()
                        if value:
                            cells.append(value)
                    if cells:
                        builder.line(" | ".join(cells))
    except DocumentError:
        raise
    except Exception as exc:
        raise DocumentError("damaged") from exc
    return Extracted(builder.done(), 0, 0)


# ---------------------------------------------------------------- MD / TXT


_NUL_SHARE = 0.1  # text with more NULs than this is not text (UTF-16 without a mark, binary)


def _read_text(path: Path) -> str:
    """By its byte order mark (UTF-16 either way, UTF-8), else UTF-8, else Windows' cp1252.
    Text still full of NULs reads as no text, so it fails `no_text` instead of showing Ready."""
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        text = raw.decode("utf-16", errors="replace")
    else:
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("cp1252", errors="replace")
    if text and text.count("\0") > _NUL_SHARE * len(text):
        return ""
    return text


_ATX = re.compile(r"^ {0,3}(#{1,6})[ \t]+(.*?)[ \t]*#*[ \t]*$")
_FENCE = re.compile(r"^ {0,3}(```|~~~)")


def _extract_md(path: Path) -> Extracted:
    builder = _Builder()
    in_fence = False
    for raw_line in _read_text(path).splitlines():
        if _FENCE.match(raw_line):
            in_fence = not in_fence
        match = None if in_fence else _ATX.match(raw_line)
        if match and match.group(2):
            builder.heading(len(match.group(1)), match.group(2))
        else:
            builder.line(raw_line)
    return Extracted(builder.done(), 0, 0)


def _extract_txt(path: Path) -> Extracted:
    text = _read_text(path).strip()
    kept = _Kept()
    if text:
        kept.add(Section(None, "", text))
    return Extracted(kept.sections, 0, 0)


# ---------------------------------------------------------------- public


def probe(path: Path, ext: str) -> int:
    """Pages (PDF) or slides (PowerPoint); 0 for other types. Raises DocumentError when the file
    is locked, damaged or has too many pages."""
    if ext == "pdf":
        return len(_open_pdf(path).pages)
    if ext == "pptx":
        _check_unpacked(path)
        return _pptx_count(path)
    if ext == "docx":
        if not zipfile.is_zipfile(path):
            raise DocumentError("damaged")
        _check_unpacked(path)
    return 0


def extract(
    path: Path,
    ext: str,
    *,
    on_page: Callable[[int, int], None] = _ignore,
    stop: Callable[[], bool] = _never,
) -> Extracted:
    """Read the file into sections. `on_page(done, total)` reports progress after each page or
    slide; `stop()` is checked before each and, when true, returns what has been read so far.
    Word, Markdown and text files have no pages: `stop()` is checked once before parsing (true
    gives an empty result) and `on_page(1, 1)` is called after reading. Errors raised by the
    callbacks pass through unchanged; only reading problems become DocumentError."""
    if ext == "pdf":
        return _extract_pdf(path, on_page, stop)
    if ext == "pptx":
        return _extract_pptx(path, on_page, stop)
    readers = {"docx": _extract_docx, "md": _extract_md, "txt": _extract_txt}
    if ext not in readers:
        raise DocumentError("wrong_type")
    if stop():
        return Extracted([], 0, 0)
    got = readers[ext](path)
    on_page(1, 1)
    return got
