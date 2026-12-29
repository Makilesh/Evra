"""Written text as words a voice can say."""

import random
import time
import unicodedata

import pytest

from evra.speech.spoken import spoken

FENCE = "`" * 3

TABLE = [
    ("**Priya** agreed to _send_ it.", "Priya agreed to send it."),
    ("- first\n- second", "first. second."),
    ("1. Ask Sam\n2. Wait", "Ask Sam. Wait."),
    ("See [the plan](https://a.example/x) now.", "See the plan now."),
    ("It is on https://a.example/x today.", "It is on the link today."),
    ("It fell [3][m1:12].", "It fell."),
    ("12.5% under", "twelve point five percent under"),
    ("at 5:30 pm", "at five thirty p m"),
    ("at 15:05", "at fifteen oh five"),
    ("at 9:00", "at nine o'clock"),
    ("$1,969", "one thousand nine hundred and sixty-nine dollars"),
    ("£5.50", "five pounds fifty"),
    ("€1", "one euro"),
    ("₹200", "two hundred rupees"),
    ("$1.5 million", "one point five million dollars"),
    ("in 2026", "in twenty twenty-six"),
    ("in 2005", "in two thousand and five"),
    ("in 1999", "in nineteen ninety-nine"),
    ("the 1990s", "the nineteen nineties"),
    ("2026 people", "two thousand and twenty-six people"),
    ("March 3rd", "March third"),
    ("the 21st", "the twenty-first"),
    ("2-3 days", "two to three days"),
    ("version 2.4", "version two point four"),
    ("-5 degrees", "minus five degrees"),
    ("Q3 and v2", "Q three and v two"),
    ("R&D", "R and D"),
    ("this & that", "this and that"),
    ("call 0412 555 019", "call zero four one two, five five five, zero one nine"),
    ("don't stop, it's fine", "don't stop, it's fine"),
    (f"Run this.\n{FENCE}python\nx = 1\n{FENCE}\nThen stop.", "Run this. Then stop."),
    ("---", ""),
    ("\N{THUMBS UP SIGN}", ""),
    ("", ""),
]

# cases the table leaves open: what a person reading aloud would say
OPEN_CASES = [
    ("0", "zero"),
    ("1005 rows", "one thousand and five rows"),
    ("1,000,005", "one million and five"),
    ("3.14", "three point one four"),
    (".5 of it", "point five of it"),
    ("release 1.2.3", "release one point two point three"),
    ("$0.50", "fifty cents"),
    ("\N{POUND SIGN}0.50", "fifty pence"),
    ("\N{POUND SIGN}0.01", "one penny"),
    ("£5.05", "five pounds oh five"),
    ("$5.00", "five dollars"),
    ("$5k", "five thousand dollars"),
    ("$5-10 million", "five to ten million dollars"),
    ("£5-£10", "five to ten pounds"),
    ("-$5", "minus five dollars"),
    ("5pm", "five p m"),
    ("at 5 p.m. We left.", "at five p m. We left."),
    ("at 15:00", "at fifteen hundred"),
    ("at 00:00", "at midnight"),
    ("9:00-10:30", "nine o'clock to ten thirty"),
    ("a 16:9 screen", "a sixteen to nine screen"),
    ("since 1900", "since nineteen hundred"),
    ("by 1905", "by nineteen oh five"),
    ("from 2019 to 2021", "from twenty nineteen to twenty twenty-one"),
    ("2024-2026", "twenty twenty-four to twenty twenty-six"),
    ("3 March 2026", "three March twenty twenty-six"),
    ("March 3, 2026", "March three, twenty twenty-six"),
    ("on 2026-12-29", "on December twenty-ninth, twenty twenty-six"),
    ("a list of 2000 people", "a list of two thousand people"),
    ("the '90s", "the nineties"),
    ("the 2000s", "the two thousands"),
    ("the 100th time", "the one hundredth time"),
    ("call +61 412 555 019", "call plus six one, four one two, five five five, zero one nine"),
    ("call 555-0199", "call five five five, zero one nine nine"),
    ("agent 007", "agent zero zero seven"),
    ("10-20%", "ten to twenty percent"),
    ("21\N{DEGREE SIGN}C", "twenty-one degrees Celsius"),
    ("24/7", "twenty-four seven"),
    ("1/2 and 3/4", "a half and three quarters"),
    ("2\N{VULGAR FRACTION ONE HALF} hours", "two and a half hours"),
    ("and/or", "and or"),
    ("5 m\N{SUPERSCRIPT TWO}", "five m squared"),
    ("#3 on the list", "number three on the list"),
    ("~5 min", "about five min"),
    ("2 + 2 = 4", "two plus two equals four"),
    ("3 \N{MULTIPLICATION SIGN} 4", "three times four"),
    ("GPT-4", "GPT four"),
    ("a 5-year plan", "a five-year plan"),
    ("## Next steps\n\nShip it", "Next steps. Ship it"),
    ("The options\n- [ ] one\n- [x] two", "The options. one. two."),
    ("> quoted\n> words", "quoted words"),
    ("| Name | Age |\n|---|---|\n| Sam | 4 |", "Name, Age. Sam, four."),
    ("snake_case and `code`", "snake case and code"),
    ("Done [u:3, u:4] (m:2) [user] [w:1].", "Done."),
    ("see www.a.example.", "see the link."),
    ("\N{INDIAN RUPEE SIGN}1,50,000", "one hundred and fifty thousand rupees"),
    ("20 \N{EURO SIGN}", "twenty euros"),
    ("**Summary:**\n\n- Ship it", "Summary: Ship it."),
    ("Sam agreed [1], [2].", "Sam agreed."),
    ("a 50/50 split", "a fifty fifty split"),
    ("\N{ARABIC-INDIC DIGIT FOUR}\N{ARABIC-INDIC DIGIT TWO}", "forty-two"),
]


@pytest.mark.parametrize(("written", "said"), TABLE)
def test_table(written: str, said: str) -> None:
    assert spoken(written) == said


@pytest.mark.parametrize(("written", "said"), OPEN_CASES)
def test_open_cases(written: str, said: str) -> None:
    assert spoken(written) == said


def test_largest_number_is_words() -> None:
    assert spoken("999,999,999,999") == (
        "nine hundred and ninety-nine billion nine hundred and ninety-nine million"
        " nine hundred and ninety-nine thousand nine hundred and ninety-nine"
    )


@pytest.mark.parametrize("written", ["1000000000000", "1,000,000,000,000"])
def test_longer_numbers_are_read_digit_by_digit(written: str) -> None:
    assert spoken(written) == "one" + " zero" * 12


def test_endless_digits_never_raise() -> None:
    for written in ("1" * 6000, "1" * 6000 + "th", "$" + "1" * 6000):
        assert not _has_digit(spoken(written))


def _has_digit(text: str) -> bool:
    return any(c.isdigit() or unicodedata.category(c) == "Nd" for c in text)


def test_no_digit_is_ever_left() -> None:
    alphabet = (
        "0123456789" * 4
        + "abdhkmnprstuvxAMPQTZ "
        + " " * 8
        + "\n.,:;!?-+/\\*_`~#@&%=<>()[]{}|'\"$£€₹°"
        + "\N{SUPERSCRIPT TWO}\N{SUBSCRIPT TWO}\N{CIRCLED DIGIT ONE}\N{FULLWIDTH DIGIT SEVEN}"
        + "\N{ARABIC-INDIC DIGIT FOUR}\N{DEVANAGARI DIGIT NINE}\N{VULGAR FRACTION ONE HALF}"
    )
    rng = random.Random(20261229)
    for _ in range(2000):
        written = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 40)))
        said = spoken(written)
        assert not _has_digit(said), (written, said)
        assert "\n" not in said, (written, said)
        assert said == "" or any(c.isalpha() for c in said), (written, said)


@pytest.mark.parametrize(
    "unit",
    [
        "1",
        "1,111",
        "1.",
        "1 ",
        "1-",
        "1:",
        "$1,",
        "in 1999 and ",
        " ",
        "\n",
        "- ",
        "[",
        "[1,",
        "[a](",
        "](",
        "(",
        "**_`",
        "|",
        "#",
        ">",
        "http://",
        "www.",
        ",",
        ";.",
        "20 ",
        "1,11,",
        "2000-",
        FENCE + "\n",
        "0123456789.,:;!?-*_`#[]()|> \n",
    ],
)
def test_long_text_is_fast(unit: str) -> None:
    written = (unit * (20_000 // len(unit) + 1))[:20_000]
    started = time.perf_counter()
    spoken(written)
    spoken(written + "x")
    assert time.perf_counter() - started < 1.0


CITATION_FORMS = [
    "3",
    "m:2",
    "m1:12",
    "u:3",
    "u1:2",
    "d:1",
    "n:3",
    "w:1",
    "u:a-b",
    "u12",
    "user",
    "user.3",
    "n.3",
    "d.1",
    "g",
]


@pytest.mark.parametrize("opening", ["[", "("])
@pytest.mark.parametrize("separator", [",", ", ", ";"])
@pytest.mark.parametrize("form", CITATION_FORMS)
def test_an_unclosed_citation_list_is_fast(opening: str, separator: str, form: str) -> None:
    written = opening + (form + separator) * 5000
    started = time.perf_counter()
    spoken(written)
    assert time.perf_counter() - started < 1.0


# the worst case of each pattern that repeats or looks ahead
@pytest.mark.parametrize(
    ("head", "unit"),
    [
        ("", "["),
        ("", "[u:3,"),
        ("", "(m:2,"),
        ("", "[u:3, u:3 "),
        ("1", ",11"),
        ("\N{INDIAN RUPEE SIGN}1", ",11"),
        ("", "1,11,111,"),
        ("", "1,111,11"),
        ("", "[](()"),
        ("[](", "[]()"),
        ("[](", "()"),
        ("", "> "),
        ("a" + "*" * 10_000 + "\n", "---\n"),
        ("", "\n "),
        ("in 1999", " to 1999"),
        ("a", ",;:"),
    ],
)
def test_worst_cases_are_fast(head: str, unit: str) -> None:
    written = head + unit * ((20_000 - len(head)) // len(unit))
    started = time.perf_counter()
    spoken(written)
    spoken(written + "x")
    assert time.perf_counter() - started < 1.0


@pytest.mark.parametrize(
    ("written", "said"),
    [
        ("Done [u:3,u:4; u1:2].", "Done."),
        ("Kept [u:3abc].", "Kept."),
        ("> > quoted", "quoted"),
        ("\N{INDIAN RUPEE SIGN}1,50,00,000", "fifteen million rupees"),
        ("1,50,000 people", "one hundred and fifty thousand people"),
    ],
)
def test_what_the_faster_patterns_still_say(written: str, said: str) -> None:
    assert spoken(written) == said
