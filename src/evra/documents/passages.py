"""Cuts a document's sections into passages and labels them. Pure functions, no I/O.

A passage never spans two sections (pages, slides or headings). Nothing is logged here.
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from evra.documents.extract import Section
from evra.store.documents import Chunk, ChunkIn

PASSAGE_CHARS = 1600
OVERLAP = 0.15

_PARAGRAPH = "\n\n"
_SENTENCE_END = re.compile(r"(?<=[.?!])\s+")
_HEADING_SEP = " › "  # noqa: RUF001

# A piece is (separator before it, text). The first piece's separator is never shown.
_Piece = tuple[str, str]


def _split_long(text: str, size: int) -> list[str]:
    """Splits one run longer than `size` at spaces, hard-cutting words that are too long."""
    parts: list[str] = []
    cur = ""
    for word in text.split(" "):
        while len(word) > size:
            if cur:
                parts.append(cur)
                cur = ""
            parts.append(word[:size])
            word = word[size:]
        if not word:
            continue
        if cur and len(cur) + 1 + len(word) <= size:
            cur = f"{cur} {word}"
        else:
            if cur:
                parts.append(cur)
            cur = word
    if cur:
        parts.append(cur)
    return parts


def _pieces(text: str, size: int) -> list[_Piece]:
    out: list[_Piece] = []
    for para in re.split(r"\n\s*\n", text):
        flat = " ".join(para.split())
        if not flat:
            continue
        first = True
        for sentence in _SENTENCE_END.split(flat):
            for part in _split_long(sentence, size) if len(sentence) > size else [sentence]:
                sep = _PARAGRAPH if first and out else " "
                out.append((sep, part))
                first = False
    return out


def _length(pieces: Sequence[_Piece]) -> int:
    return sum(len(t) for _, t in pieces) + sum(len(s) for s, _ in pieces[1:])


def _render(pieces: Sequence[_Piece]) -> str:
    return "".join((text if i == 0 else sep + text) for i, (sep, text) in enumerate(pieces))


def _lead_in(pieces: Sequence[_Piece], target: int) -> list[_Piece]:
    """The shortest run of trailing whole pieces that reaches `target` characters.

    When the last piece alone is far longer than the target, its tail from a space is used.
    """
    if target <= 0 or not pieces:
        return []
    last = pieces[-1][1]
    if len(last) > 2 * target:
        tail = last[-target:]
        cut_at = tail.find(" ")
        if cut_at >= 0:
            tail = tail[cut_at + 1 :]
        return [(" ", tail)] if tail else []
    run: list[_Piece] = []
    for piece in reversed(pieces):
        run.insert(0, piece)
        if _length(run) >= target:
            break
    return run


def _cut_section(text: str, size: int, overlap: float) -> list[str]:
    target = int(overlap * size)
    passages: list[str] = []
    cur: list[_Piece] = []
    for sep, piece in _pieces(text, size):
        if cur and _length(cur) + len(sep) + len(piece) > size:
            passages.append(_render(cur))
            lead = _lead_in(cur, target)
            while lead and _length(lead) + len(sep) + len(piece) > size:
                lead = lead[1:]
            cur = [*lead, (sep, piece)]
        else:
            cur.append((sep, piece))
    if cur:
        passages.append(_render(cur))
    return passages


def cut(
    sections: Sequence[Section], *, size: int = PASSAGE_CHARS, overlap: float = OVERLAP
) -> list[ChunkIn]:
    """Passages of about `size` characters, each keeping its section's page and heading."""
    out: list[ChunkIn] = []
    for section in sections:
        for text in _cut_section(section.text, size, overlap):
            out.append(
                ChunkIn(ordinal=len(out), page=section.page, heading=section.heading, text=text)
            )
    return out


def place(ext: str, page: int | None, heading: str, part: int) -> str:
    """The short label for a citation chip: "p. 4", "slide 7", a heading, or "Part 2"."""
    kind = ext.lower().lstrip(".")
    if kind == "pdf" and page is not None:
        return f"p. {page}"
    if kind == "pptx" and page is not None:
        return f"slide {page}"
    if kind in ("docx", "md") and heading:
        return heading.rsplit(_HEADING_SEP, 1)[-1]
    return f"Part {part}"


def embed_text(name: str, ext: str, chunk: ChunkIn | Chunk, part: int) -> str:
    """What is sent to the embedding model: where the passage comes from, then its text."""
    label = place(ext, chunk.page, chunk.heading, part)
    head = [name]
    if chunk.heading and chunk.heading != label:
        head.append(chunk.heading)
    head.append(label)
    return f"{' · '.join(head)}\n{chunk.text}"
