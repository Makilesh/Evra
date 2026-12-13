from __future__ import annotations

from itertools import pairwise

from evra.documents.extract import Section
from evra.documents.passages import OVERLAP, PASSAGE_CHARS, cut, embed_text, place
from evra.store.documents import ChunkIn


def _sentences(n_chars: int) -> str:
    out: list[str] = []
    i = 0
    while sum(len(s) + 1 for s in out) < n_chars:
        out.append(f"This is sentence number {i} about the quarterly plan and budget.")
        i += 1
    return " ".join(out)[:n_chars].rsplit(".", 1)[0] + "."


def _shared(a: str, b: str) -> int:
    """Longest suffix of a that is a prefix of b."""
    for n in range(min(len(a), len(b)), 0, -1):
        if a.endswith(b[:n]):
            return n
    return 0


def test_constants() -> None:
    assert PASSAGE_CHARS == 1600
    assert OVERLAP == 0.15


def test_short_section_is_one_passage() -> None:
    out = cut([Section(page=3, heading="H", text="Hello   there.\nWorld.")])
    assert out == [ChunkIn(ordinal=0, page=3, heading="H", text="Hello there. World.")]


def test_long_section_is_cut_near_size_with_overlap() -> None:
    out = cut([Section(page=None, heading="", text=_sentences(5000))])
    assert len(out) >= 3
    assert all(len(c.text) <= 1600 for c in out)
    for a, b in pairwise(out):
        assert 150 <= _shared(a.text, b.text) <= 300
    assert [c.ordinal for c in out] == list(range(len(out)))


def test_never_crosses_pages() -> None:
    secs = [
        Section(page=1, heading="", text=_sentences(2500)),
        Section(page=2, heading="", text=_sentences(2500)),
    ]
    out = cut(secs)
    assert {c.page for c in out} == {1, 2}
    pages = [c.page for c in out]
    assert pages == sorted(pages)
    assert [c.ordinal for c in out] == list(range(len(out)))


def test_cuts_at_paragraphs_before_sentences() -> None:
    p1 = "A" * 690 + ". " + "B" * 90 + "."
    p2 = "C" * 690 + ". " + "D" * 90 + "."
    p3 = "E" * 690 + "."
    out = cut([Section(page=None, heading="", text=f"{p1}\n\n{p2}\n\n{p3}")])
    assert len(out) == 2
    assert out[0].text.startswith(p1)
    assert p2 in out[0].text
    assert "E" not in out[0].text
    assert out[1].text.endswith(p3)


def test_a_single_huge_word_run_is_still_cut() -> None:
    out = cut([Section(page=None, heading="", text="x" * 6000)])
    assert len(out) >= 4
    assert all(len(c.text) <= 1600 for c in out)
    assert sum(len(c.text) for c in out) >= 6000


def test_huge_run_after_text_makes_progress() -> None:
    out = cut([Section(page=None, heading="", text="intro words. " + "y" * 4000 + " tail")])
    assert all(len(c.text) <= 1600 for c in out)
    assert "tail" in out[-1].text


def test_empty_sections_yield_nothing_and_ordinals_have_no_gaps() -> None:
    secs = [
        Section(page=1, heading="", text="   \n\n "),
        Section(page=2, heading="", text="Real text."),
        Section(page=3, heading="", text=""),
        Section(page=4, heading="", text="More text."),
    ]
    out = cut(secs)
    assert [(c.ordinal, c.page) for c in out] == [(0, 2), (1, 4)]


def test_place_by_type() -> None:
    assert place("pdf", 4, "", 1) == "p. 4"
    assert place("pptx", 7, "", 1) == "slide 7"
    assert place("docx", None, "Plan › Budget › Risks", 1) == "Risks"  # noqa: RUF001
    assert place("md", None, "Intro", 1) == "Intro"
    assert place("txt", None, "", 2) == "Part 2"
    assert place("docx", None, "", 3) == "Part 3"


def test_embed_text_header() -> None:
    c = ChunkIn(ordinal=0, page=None, heading="Plan › Risks", text="Body here.")  # noqa: RUF001
    assert embed_text("Plan.docx", "docx", c, 1) == "Plan.docx · Plan › Risks · Risks\nBody here."  # noqa: RUF001
    c2 = ChunkIn(ordinal=0, page=4, heading="", text="Body.")
    assert embed_text("a.pdf", "pdf", c2, 1) == "a.pdf · p. 4\nBody."
    c3 = ChunkIn(ordinal=0, page=None, heading="Intro", text="Body.")
    assert embed_text("a.md", "md", c3, 1) == "a.md · Intro\nBody."
