import random
from itertools import pairwise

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
    "Read J. K. Rowling, fig. 2 on p. 14, by Jan. 5 (No. 1, etc.) and Dec. 9. Etc. Yes.",
    "Open Monday - Friday, 5 - 10 people - maybe - on 3 - and Mon - Tue -- so. 5 -",
    "Do this now: 1. Call Sam. 2. Email Raj. **Then rest.** 3. Go home 4. Sleep. It is 5. Bye.",
    "   \n ",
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
        "It is by J. K. Rowling",
        "Ask George W. Bush",
        "Come on Jan. 5 at noon",
        "We met in Sept. last year",
        "You are No. 1 here",
        "Bring cups, plates, etc. and some food",
        "Bring food (cups, etc.) and drinks",
        "Look at fig. 2 now",
        "Read p. 14 first",
        "Read pp. 3 to 5 first",
        "Well then... who knows",
        "Well then\u2026 who knows",
    ],
)
def test_never_cut_inside_these(reply: str) -> None:
    lead = "Right you are."
    assert texts(f"{lead} {reply}.")[1:] == [f" {reply}."]


@pytest.mark.parametrize(
    "reply, expected",
    [
        ("Say no. Then go.", [" Say no.", " Then go."]),
        ("It ends in Jan. We wait.", [" It ends in Jan.", " We wait."]),
        ("Bring cups, etc. Then go.", [" Bring cups, etc.", " Then go."]),
        ("So do I. Then go.", [" So do I.", " Then go."]),
        ("It is on page 14. Turn to it.", [" It is on page 14.", " Turn to it."]),
        ("Look at fig. 2. It shows why.", [" Look at fig. 2.", " It shows why."]),
        ("We need 2. Then go.", [" We need 2.", " Then go."]),
        ("It was Jan.\n5 came.", [" It was Jan.", "\n5 came."]),
    ],
)
def test_still_cut_where_a_sentence_ends(reply: str, expected: list[str]) -> None:
    assert texts(f"Right you are. {reply}")[1:] == expected


@pytest.mark.parametrize(
    "reply, expected",
    [
        ("Open Monday - Friday, all day. Good.", ["Open Monday - Friday,", " all day.", " Good."]),
        ("From **May** - June it rains. Good.", ["From **May** - June it rains.", " Good."]),
        ("It takes 5 - 10 days. Good.", ["It takes 5 - 10 days.", " Good."]),
        ("It takes 5 \u2013 10 days. Good.", ["It takes 5 \u2013 10 days.", " Good."]),
        ("It costs $5 - $10 now. Good.", ["It costs $5 - $10 now.", " Good."]),
        ("We need 10 - that is all. Good.", ["We need 10 -", " that is all.", " Good."]),
        ("We ship Monday - that is all.", ["We ship Monday -", " that is all."]),
        ("We ship Monday -- Sam agrees.", ["We ship Monday --", " Sam agrees."]),
        ("Ask for Sam - Friday is late.", ["Ask for Sam -", " Friday is late."]),
    ],
)
def test_a_spaced_dash_may_be_a_range(reply: str, expected: list[str]) -> None:
    assert texts(reply) == expected


def test_the_numbers_of_a_list_within_a_line_stay_with_their_items() -> None:
    assert texts("Do this now: 1. Call Sam. 2. Email Raj. 3. Rest.") == [
        "Do this now:",
        " 1. Call Sam.",
        " 2. Email Raj.",
        " 3. Rest.",
    ]
    assert texts("Right you are. Steps: 1. Call Sam 2. Email Raj. Bye.") == [
        "Right you are.",
        " Steps: 1. Call Sam 2. Email Raj.",
        " Bye.",
    ]


@pytest.mark.parametrize("reply", ["", " ", "  \n\n "])
def test_a_reply_of_only_spaces_gives_no_piece(reply: str) -> None:
    assert cut(reply) == cut(*reply) == []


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


@pytest.mark.parametrize("reply", [reply for reply in REPLIES if reply.strip()])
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


def test_a_flushed_sentence_is_a_piece_and_the_rest_goes_on_after_it() -> None:
    pieces = Pieces()
    said = "Let me look that up. "
    assert pieces.feed(said) == []
    out = [*pieces.flush(), *pieces.feed("One or two degrees, with rain. Wear a coat.")]
    out += pieces.end()
    assert [piece.text.strip() for piece in out] == [
        "Let me look that up.", "One or two degrees,", "with rain.", "Wear a coat.",
    ]  # fmt: skip
    assert out[0].start == 0 and all(a.end == b.start for a, b in pairwise(out))
