"""Written text as words a voice can say."""

import random
import re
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
    ("5 m\N{SUPERSCRIPT TWO}", "five metres squared"),
    ("#3 on the list", "number three on the list"),
    ("~5 min", "about five minutes"),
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


# fix round 1: every finding, with the wording asked for
FINDINGS = [
    # scales, with and without a currency, on either end of a range
    ("$1.2M", "one point two million dollars"),
    ("$2B valuation", "two billion dollars valuation"),
    ("$400K", "four hundred thousand dollars"),
    ("$5 Million", "five million dollars"),
    ("$3tn", "three trillion dollars"),
    ("$5b", "five billion dollars"),
    ("Costs \u20ac1.5M", "Costs one point five million euros"),
    ("\u20b92 crore", "two crore rupees"),
    ("\u20b91.5 lakh", "one point five lakh rupees"),
    ("$5k-$10k", "five thousand to ten thousand dollars"),
    ("$1.5M-2M", "one point five million to two million dollars"),
    ("1.2M users", "one point two million users"),
    ("10k users", "ten thousand users"),
    ("5 bn", "five billion"),
    ("5 m", "five metres"),
    ("5m", "five metres"),
    ("5M", "five million"),
    ("5mn", "five million"),
    ("$5m", "five million dollars"),
    # comparisons with one side
    ("<200 ms", "less than two hundred milliseconds"),
    ("uptime >99.9%", "uptime more than ninety-nine point nine percent"),
    ("\u22655%", "at least five percent"),
    ("\u226410%", "at most ten percent"),
    (">=5", "at least five"),
    ("x<y", "x less than y"),
    (">5 people", "more than five people"),
    ("> 5 people", "five people"),
    (">quoted", "quoted"),
    # signs
    ("from 5% \u2192 7%", "from five percent to seven percent"),
    ("20+ customers", "more than twenty customers"),
    ("10^6", "ten to the power of six"),
    ("5 \u00f7 2", "five divided by two"),
    ("~$200 a month", "about two hundred dollars a month"),
    ("3x last year", "three times last year"),
    # other hyphens
    ("6\u20118 weeks", "six to eight weeks"),
    ("6\u20108 weeks", "six to eight weeks"),
    ("6\u20128 weeks", "six to eight weeks"),
    ("\u22125 degrees", "minus five degrees"),
    # fractions
    ("1 1/2 hours", "one and a half hours"),
    ("1 1/4", "one and a quarter"),
    ("2/3 of", "two thirds of"),
    ("1/3", "one third"),
    ("3/4", "three quarters"),
    ("7/9", "seven over nine"),
    # minus and ranges
    ("10 - 3 = 7", "ten minus three equals seven"),
    ("15 - 5 is 10", "fifteen minus five is ten"),
    ("10 \u2013 12", "ten to twelve"),
    # seconds
    ("at 1:23:45", "at one twenty-three and forty-five seconds"),
    ("at 0:05:30", "at five minutes thirty seconds"),
    # money
    ("US$1,200", "one thousand two hundred US dollars"),
    ("CA$20", "twenty Canadian dollars"),
    ("A$20", "twenty Australian dollars"),
    ("\u00a5500", "five hundred yen"),
    ("$-5", "minus five dollars"),
    ("-$5", "minus five dollars"),
    ("$.50", "fifty cents"),
    ("1,50 \u20ac", "one euro fifty"),
    ("$20/month", "twenty dollars a month"),
    # dates
    ("29/12/2026", "December twenty-ninth, twenty twenty-six"),
    ("29-12-2026", "December twenty-ninth, twenty twenty-six"),
    ("2026/12/29", "December twenty-ninth, twenty twenty-six"),
    ("12/29/2026", "December twenty-ninth, twenty twenty-six"),
    ("03/04/2026", "three, four, twenty twenty-six"),
    ("due 2026-12", "due December twenty twenty-six"),
    ("2026-12-29T15:05", "December twenty-ninth, twenty twenty-six at fifteen oh five"),
    # a fence that is not one
    (f"{FENCE}git pull{FENCE}\nThen build.", "git pull Then build."),
    # years
    ("In 2026 orders rose 5%.", "In twenty twenty-six orders rose five percent."),
    ("The 2026 plan", "The twenty twenty-six plan"),
    ("2026 people", "two thousand and twenty-six people"),
    ("Dec 12-15, 2026", "Dec twelve to fifteen, twenty twenty-six"),
    ("in 2019 2020 2021", "in twenty nineteen twenty twenty twenty twenty-one"),
    ("in 2000 sales rose", "in two thousand sales rose"),
    ("2000 chairs", "two thousand chairs"),
    ("in 1850", "in eighteen fifty"),
    ("1500 chairs", "one thousand five hundred chairs"),
    # units
    ("5kg", "five kilograms"),
    ("5km", "five kilometres"),
    ("200 ms", "two hundred milliseconds"),
    ("60 km/h", "sixty kilometres an hour"),
    ("16GB", "sixteen gigabytes"),
    ("50MB", "fifty megabytes"),
    ("30s", "thirty seconds"),
    ("5 min", "five minutes"),
    ("2h", "two hours"),
    ("1kg", "one kilogram"),
    ("100s of", "hundreds of"),
    ("1000s of", "thousands of"),
    ("Q1-Q3", "Q one to Q three"),
    ("at 24:00", "at midnight"),
    ("this &amp; that", "this and that"),
    ("C++", "C plus plus"),
    ("C#", "C sharp"),
    ("$5/kg", "five dollars a kilogram"),
    ("(<5)", "(less than five)"),
]


@pytest.mark.parametrize(("written", "said"), FINDINGS)
def test_findings(written: str, said: str) -> None:
    assert spoken(written) == said


_UNIT_WORDS = [
    *["dollar", "pound", "euro", "rupee", "cent", "second", "minute", "hour"],
    *["kilogram", "kilometre", "centimetre", "millimetre", "metre", "millisecond"],
    *["kilobyte", "megabyte", "gigabyte", "terabyte"],
]
_VOCABULARY = frozenset(
    [
        *_UNIT_WORDS,
        *(f"{word}s" for word in _UNIT_WORDS),
        *["yen", "penny", "pence", "percent"],
        *["thousand", "million", "billion", "trillion", "lakh", "crore"],
    ]
)


def test_money_scale_and_unit_words_stand_alone() -> None:
    currencies = ["", "$", "US$", "A$", "CA$", "\u00a3", "\u20ac", "\u20b9", "\u00a5"]
    scales = [
        "",
        "k",
        "K",
        "m",
        "M",
        "mn",
        "bn",
        "BN",
        "b",
        "B",
        "tn",
        " Million",
        " lakh",
        " crore",
    ]
    units = ["", "kg", " km", "ms", "km/h", "GB", "s", "h", " min", "m", "%", "/month", "+", "x"]
    for currency in currencies:
        for amount in ["1", "1.5", ".50", "1,200"]:
            for scale in scales:
                for unit in units:
                    quantity = f"{currency}{amount}{scale}{unit}"
                    for written in (
                        quantity,
                        f"q{quantity}q",
                        f"{quantity}-{quantity}",
                        f"{amount}{scale} {currency}{unit}",
                    ):
                        said = spoken(written)
                        for token in re.findall("[A-Za-z]+", said):
                            # a word glued to a letter as written ("lakhq") is not the voice
                            glued = any(word in token for word in _VOCABULARY)
                            if glued and token not in written:
                                assert token in _VOCABULARY, (written, said)


def test_all_of_unicode_gives_one_line() -> None:
    for start in range(0, 0x110000, 4096):
        characters = "".join(map(chr, range(start, start + 4096)))
        for written in (characters, "5".join(characters[::7])):
            said = spoken(written)
            assert "\n" not in said and not _has_digit(said), hex(start)


@pytest.mark.parametrize(
    "written",
    ["&#" + "1" * 6000 + ";", "&#x" + "f" * 6000 + ";", "$" + "1" * 6000 + "M", "1" * 6000 + "kg"],
)
def test_huge_marks_never_raise(written: str) -> None:
    assert not _has_digit(spoken(written))


@pytest.mark.parametrize(
    "unit",
    [
        "$1k-",
        "$1 ",
        "A$",
        "1,11 \u20ac",
        "1k",
        "1kg-",
        "1 kg ",
        "5+",
        "1 - ",
        "1/2/",
        "1 1/2 ",
        "29/12/2026 ",
        "2026-12-29T15:05",
        "1:11:11 ",
        "in 1999 ",
        "May 1, 1999 ",
        "1999 ",
        "<1",
        "x<",
        "> ",
        ">5",
        "~",
        "&amp;",
        "&#1",
        "&",
        "1s ",
        "100s of ",
        "```a`\n",
        "Q1-",
    ],
)
def test_the_new_patterns_are_fast(unit: str) -> None:
    written = (unit * (20_000 // len(unit) + 1))[:20_000]
    started = time.perf_counter()
    spoken(written)
    spoken(written + "x")
    assert time.perf_counter() - started < 1.0


# fix round 2: common phrases the unit rules misread
ROUND_TWO = [
    # decades, led by a word or joined to another
    ("low 20s", "low twenties"),
    ("high 80s", "high eighties"),
    ("in the upper 70s", "in the upper seventies"),
    ("into its early 40s", "into its early forties"),
    ("the 80s and 90s", "the eighties and nineties"),
    ("her 20s and 30s", "her twenties and thirties"),
    ("in his 20s or 30s", "in his twenties or thirties"),
    ("in their teens and 20s", "in their teens and twenties"),
    ("Ages 20s-30s", "Ages twenties to thirties"),
    ("Ages 20s through 40s", "Ages twenties through forties"),
    # still seconds
    ("30s", "thirty seconds"),
    ("wait 30s", "wait thirty seconds"),
    ("a 30s timeout", "a thirty second timeout"),
    ("after 20s and 45s", "after twenty seconds and forty-five seconds"),
    ("the 30s timeout", "the thirty second timeout"),
    # "m" as minutes, and as millions
    ("1h 30m", "one hour thirty minutes"),
    ("2h 15m", "two hours fifteen minutes"),
    ("1h30m", "one hour thirty minutes"),
    ("a 45m call", "a forty-five minute call"),
    ("15m walk", "fifteen minute walk"),
    ("15 m walk", "fifteen minute walk"),
    ("5m users", "five million users"),
    ("5m people", "five million people"),
    ("5m customers", "five million customers"),
    ("5m downloads", "five million downloads"),
    ("5m budget", "five million budget"),
    ("5m long", "five metres long"),
    ("5m away", "five metres away"),
    ("5m\N{SUPERSCRIPT TWO}", "five metres squared"),
    ("2 h max", "two hours max"),
    ("1h", "one hour"),
    ("5 min 30 s", "five minutes thirty seconds"),
    ("3m 20s", "three minutes twenty seconds"),
    ("3-4 s", "three to four seconds"),
    # singular in front of a noun
    ("a 5 km run", "a five kilometre run"),
    ("a 2h meeting", "a two hour meeting"),
    ("a 30 min call", "a thirty minute call"),
    # "+"
    ("16GB+ RAM", "more than sixteen gigabytes RAM"),
    ("200ms+", "more than two hundred milliseconds"),
    ("5h+", "more than five hours"),
    ("$5M+", "more than five million dollars"),
    # a spaced hyphen
    ("Jan 5 - 7", "Jan five to seven"),
    ("9 - 10 works", "nine to ten works"),
    ("10 - 3 = 7", "ten minus three equals seven"),
    ("3 - 5 = -2", "three minus five equals minus two"),
    ("7 - 7", "seven to seven"),
    ("$5 - $10", "five to ten dollars"),
    ("$5 m - $10 m", "five million to ten million dollars"),
    ("5kg - 10kg", "five kilograms to ten kilograms"),
    ("30 min - 1 h", "thirty minutes to one hour"),
    # a scale after a space
    ("\N{POUND SIGN}5 m", "five million pounds"),
    ("$5 m", "five million dollars"),
    ("$5 M", "five million dollars"),
    ("$5 K", "five thousand dollars"),
    # K
    ("4K monitor", "four K monitor"),
    ("4K TV", "four K TV"),
    ("5K footage", "five K footage"),
    ("a 5K run", "a five K run"),
    ("a 10K race", "a ten K race"),
    ("a 5k walk", "a five K walk"),
    ("iPhone 4s", "iPhone four s"),
    ("iPhone 5s", "iPhone five s"),
    ("iPhone 6s", "iPhone six s"),
    ("iPhone 4s, 5s and 6s", "iPhone four s, five s and six s"),
    ("I <3 it", "I love it"),
    # rates
    ("$5/GB", "five dollars a gigabyte"),
    ("5 MB/s", "five megabytes a second"),
    ("50 m/s", "fifty metres a second"),
    ("$1 billion dollars", "one billion dollars"),
]


@pytest.mark.parametrize(("written", "said"), ROUND_TWO)
def test_round_two(written: str, said: str) -> None:
    assert spoken(written) == said


@pytest.mark.parametrize(
    "unit",
    [
        "1 - ",
        "1 - 2 = ",
        "1h 1m ",
        "1h1",
        "a 1 km ",
        "20s and ",
        "the 20s ",
        "teens-",
        "iPhone 4s, ",
        "4s, ",
        "I <3 ",
        "$1 m ",
        "$1 dollars ",
        "1 MB/s ",
        "5m users ",
    ],
)
def test_the_round_two_patterns_are_fast(unit: str) -> None:
    written = (unit * (20_000 // len(unit) + 1))[:20_000]
    started = time.perf_counter()
    spoken(written)
    spoken("iPhone " + written + "x")
    assert time.perf_counter() - started < 1.0


# fix round 3: simpler rules
ROUND_THREE = [
    ("The call is 10:30 - 11:00", "The call is ten thirty to eleven o'clock"),
    ("Meet 2:45 - 3:15 pm", "Meet two forty-five to three fifteen p m"),
    ("Lunch 12 - 1", "Lunch twelve to one"),
    ("from 11 - 1", "from eleven to one"),
    ("10 - 3 = 7", "ten minus three equals seven"),
    ("15 - 5 is 10", "fifteen minus five is ten"),
    ("$10 - $3 = $7", "ten dollars minus three dollars equals seven dollars"),
    ("Jan 5 - 7", "Jan five to seven"),
    ("9 - 10 works", "nine to ten works"),
    (
        "$1,599 M3 MacBook",
        "one thousand five hundred and ninety-nine dollars M three MacBook",
    ),
    ("$5 M", "five million dollars"),
    ("$5 k2", "five dollars k two"),
    ("30s to 60s", "thirty seconds to sixty seconds"),
    ("Retry after 30s or 60s", "Retry after thirty seconds or sixty seconds"),
    ("the 80s and 90s", "the eighties and nineties"),
    ("her 20s and 30s", "her twenties and thirties"),
    ("Ages 20s-30s", "Ages twenties to thirties"),
    ("aged 20s to 30s", "aged twenties to thirties"),
    ("The 30 min it took", "The thirty minutes it took"),
    ("the 2h I spent", "the two hours I spent"),
    ("a 2h meeting", "a two hour meeting"),
    ("a 10 km race", "a ten kilometre race"),
]


@pytest.mark.parametrize(("written", "said"), ROUND_THREE)
def test_round_three(written: str, said: str) -> None:
    assert spoken(written) == said


@pytest.mark.parametrize(
    "unit",
    ["1 - 1 is ", "1:11 - ", "$1 - $", "1 min - ", "the 20s and ", "teens to 20s or ", "a 1h "],
)
def test_the_round_three_patterns_are_fast(unit: str) -> None:
    written = (unit * (20_000 // len(unit) + 1))[:20_000]
    started = time.perf_counter()
    spoken(written)
    spoken(written + "x")
    assert time.perf_counter() - started < 1.0


# the polish round: "OK" as a word, and lengths before more kinds of meeting
POLISH = [
    ("OK", "okay"),
    ("OK, I'll do it.", "okay, I'll do it."),
    ("Is that ok?", "Is that okay?"),
    ("**Ok**. Next", "okay. Next"),
    ("Yes, OK.", "Yes, okay."),
    ("Is Priya OK with it?", "Is Priya okay with it?"),
    ("She OK'd it", "She okay'd it"),
    ("It's O.K. to go", "It's okay to go"),
    ("O.K., go", "okay, go"),
    ("It is O.K. We left.", "It is okay. We left."),
    ("That is o.k.", "That is okay."),
    ("a BOOK and a TOKEN", "a BOOK and a TOKEN"),
    ("Tulsa, OK", "Tulsa, OK"),
    ("the Oklahoma City, OK office", "the Oklahoma City, OK office"),
    ("a 30 min sync", "a thirty minute sync"),
    ("a 30m sync", "a thirty minute sync"),
    ("the 45 min workshop", "the forty-five minute workshop"),
    ("a 2h workshop", "a two hour workshop"),
    ("a 30 min discussion", "a thirty minute discussion"),
    ("a 30 min block", "a thirty minute block"),
    ("a 30 min follow-up", "a thirty minute follow-up"),
    ("a 30 min follow up", "a thirty minute follow up"),
    ("a 30 min one-on-one", "a thirty minute one-on-one"),
    ("a 1h 30m planning meeting", "a one hour thirty minute planning meeting"),
    ("The 30 min one of us lost", "The thirty minutes one of us lost"),
]


@pytest.mark.parametrize(("written", "said"), POLISH)
def test_the_polish_round(written: str, said: str) -> None:
    assert spoken(written) == said


@pytest.mark.parametrize(
    "unit", ["OK ", "O.K.", "Tulsa, OK, ", "A", "Aa, ", "a 1h follow-", "a 1 min one-on-"]
)
def test_the_polish_patterns_are_fast(unit: str) -> None:
    written = (unit * (20_000 // len(unit) + 1))[:20_000]
    started = time.perf_counter()
    spoken(written)
    assert time.perf_counter() - started < 0.5


# "5m" is minutes when its sentence has another duration
MINUTES = [
    ("Wait 30s, then 5m", "Wait thirty seconds, then five minutes"),
    ("Wait 5m, then 30s.", "Wait five minutes, then thirty seconds."),
    ("It took 2h, not 5m.", "It took two hours, not five minutes."),
    ("1h 30m, then 5m", "one hour thirty minutes, then five minutes"),
    ("15min or 5m", "fifteen minutes or five minutes"),
    ("30s, then 1m", "thirty seconds, then one minute"),
    ("30s, then 1-5m", "thirty seconds, then one to five minutes"),
    ("30s, then a 15m walk", "thirty seconds, then a fifteen minute walk"),
    # the duration is in another sentence
    ("Wait 30s. The cable is 5m.", "Wait thirty seconds. The cable is five metres."),
    ("It is 5m long. Wait 30s.", "It is five metres long. Wait thirty seconds."),
    ("- Wait 30s\n- Take 5m", "Wait thirty seconds. Take five metres."),
    # no duration, or not a bare "5m"
    ("a 5m cable", "a five metres cable"),
    ("5m users in 30s", "five million users in thirty seconds"),
    ("5M in 30s", "five million in thirty seconds"),
    ("5 m in 30s", "five metres in thirty seconds"),
    ("5m/s for 30s", "five metres a second for thirty seconds"),
    ("5m\N{SUPERSCRIPT TWO} in 2h", "five metres squared in two hours"),
    ("5m in 30 seconds", "five metres in thirty seconds"),
    ("5m in 30ms", "five metres in thirty milliseconds"),
    # decades and models are no durations
    ("In the 10s it was 5m", "In the tens it was five metres"),
    ("In the 1990s it was 5m", "In the nineteen nineties it was five metres"),
    ("10s of cables, each 5m", "tens of cables, each five metres"),
    ("An iPhone 4s fell 5m", "An iPhone four s fell five metres"),
]


@pytest.mark.parametrize(("written", "said"), MINUTES)
def test_metres_or_minutes(written: str, said: str) -> None:
    assert spoken(written) == said


def test_hr_beside_metres_makes_them_minutes() -> None:
    assert spoken("2hr, then 5m").endswith(", then five minutes")


@pytest.mark.parametrize("unit", ["5m ", "5m, 30s. ", "5m. ", "30s 5m ", "1,11,", "1h 5m ", ". "])
def test_metres_or_minutes_is_fast(unit: str) -> None:
    written = (unit * (20_000 // len(unit) + 1))[:20_000]
    started = time.perf_counter()
    spoken(written)
    assert time.perf_counter() - started < 0.5
