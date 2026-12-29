import random

import pytest

from evra.talk.pieces import Piece, Pieces


def cut(*parts: str) -> list[Piece]:
    pieces = Pieces()
    out = [piece for part in parts for piece in pieces.feed(part)]
    return out + pieces.end()


def texts(reply: str) -> list[str]:
    return [piece.text for piece in cut(reply)]


LONG_COMMAS = "This one goes on and on, " * 12 + "until it stops."
LONG_WORDS = "word " * 60 + "end. Then more."
UNBROKEN = "x" * 250 + " tail words here."

REPLIES = [
    "Okay, so what gets worse? Last time a delay cost you the pilot. Is that fine?",
    "That is risky: the team is away; nobody signs off \u2014 and you know it.",
    "Dr. Rao meets you at 10:30, e.g. about v2.0 in the U.S. market. It's 3.5 times... maybe.",
    'She said "ship it." (Then she left.) "Really?" I asked.',
    "## Options\n- Wait a week - it is cheap\n- Ship now\n\n1. Tell Sam.\n2. Move it.\n",
    "Yes. No. Maybe so, but only if the numbers hold up.",
    "Sure\u2014but what happens then\u2014nothing? Wait -- think.",
    "  Leading and trailing space, kept as it is.   \n\n",
    "It costs $1,000, or 12.5% more\u2026 which is a lot?! Fine!",
    LONG_COMMAS,
    LONG_WORDS,
    UNBROKEN,
    "**Note.** This is *important*. `code.` Done.",
    "",
]


@pytest.mark.parametrize(
    ("reply", "expected"),
    [
        ("Okay, so what gets worse?", ["Okay, so what gets worse?"]),
        ("That is risky, so wait. Really, do.", ["That is risky,", " so wait.", " Really, do."]),
        ("The short of it; do not.", ["The short of it;", " do not."]),
        ("Here is the thing: wait.", ["Here is the thing:", " wait."]),
        ("Here is the thing - wait.", ["Here is the thing -", " wait."]),
        ("Here is the thing\u2014wait.", ["Here is the thing\u2014", "wait."]),
        ("That is all. More now.", ["That is all.", " More now."]),
        ("Yes. I think so. Go.", ["Yes. I think so.", " Go."]),
        ('He said "no more." Then left.', ['He said "no more."', " Then left."]),
        ("(It is done.) Next one.", ["(It is done.)", " Next one."]),
    ],
)
def test_the_first_piece_is_a_clause_and_then_sentences(reply: str, expected: list[str]) -> None:
    assert texts(reply) == expected


@pytest.mark.parametrize(
    "reply",
    [
        "Please ask Dr. Rao about it",
        "Bring fruit, e.g. apples",
        "It is about 3.5 metres",
        "Come at 10:30 sharp",
        "We ship v2.0 soon",
        "Sales in the U.S. rose",
        "Well then... who knows",
        "Well then\u2026 who knows",
    ],
)
def test_never_cut_inside_these(reply: str) -> None:
    lead = "Right you are."
    assert texts(f"{lead} {reply}.")[1:] == [f" {reply}."]


def test_a_list_and_a_heading_are_cut_at_line_ends() -> None:
    assert texts("## Plan\n- first thing\n- second\n1. third\n2. fourth") == [
        "## Plan",
        "\n- first thing",
        "\n- second",
        "\n1. third",
        "\n2. fourth",
    ]


@pytest.mark.parametrize("reply", [LONG_COMMAS, LONG_WORDS])
def test_a_long_sentence_is_cut_at_a_comma_or_a_space(reply: str) -> None:
    pieces = texts(reply)
    assert len(pieces) > 1
    assert all(len(piece.strip()) <= 200 for piece in pieces)
    assert all(piece.startswith(" ") for piece in pieces[1:])
    if reply == LONG_COMMAS:
        assert all(piece.endswith(",") for piece in pieces[:-1])


def test_a_word_longer_than_a_piece_is_not_broken() -> None:
    assert texts(UNBROKEN) == ["x" * 250, " tail words here."]


def test_a_cut_waits_for_the_next_word() -> None:
    pieces = Pieces()
    assert pieces.feed("It is version 2.") == []
    assert pieces.feed(" ") == []
    assert pieces.feed("N") == [Piece("It is version 2.", 0, 16)]
    assert pieces.end() == [Piece(" N", 16, 18)]
    assert pieces.end() == []


@pytest.mark.parametrize("reply", REPLIES)
def test_the_pieces_cover_the_reply(reply: str) -> None:
    pieces = cut(reply)
    assert "".join(piece.text for piece in pieces) == reply
    at = 0
    for piece in pieces:
        assert (piece.start, piece.end) == (at, at + len(piece.text))
        assert piece.text.strip()
        at = piece.end
    assert at == len(reply)


@pytest.mark.parametrize("reply", REPLIES)
def test_any_split_gives_the_same_pieces(reply: str) -> None:
    whole = cut(reply)
    for at in range(len(reply) + 1):
        assert cut(reply[:at], reply[at:]) == whole, at
    assert cut(*reply) == whole
    rng = random.Random(1230)
    for _ in range(300):
        ends = sorted(rng.sample(range(len(reply) + 1), min(len(reply) + 1, rng.randint(1, 9))))
        parts = [reply[a:b] for a, b in zip([0, *ends], [*ends, len(reply)], strict=True)]
        assert cut(*parts) == whole, ends
