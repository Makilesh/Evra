"""Written text as words a voice can say. The chat keeps showing the original.

`spoken` runs named steps in order, and the order matters: each one still needs marks that a
later one removes, and whatever reads a number must run before the plain numbers become words.

Text can be long, so no pattern may backtrack badly: a pattern that starts with digits is
anchored to the start of its run, and none starts with an optional run of spaces. The steps for
numbers with a meaning are in `money` and `dates`, their words in `number_words`.

Known and left alone:
- thousands grouped by spaces ("10 000") are read as two numbers;
- some phone shapes, such as "(02) 9999 1234", are read as numbers;
- a bracketed index ("list[0]") is taken for a citation.
"""

from __future__ import annotations

import html
import re
import unicodedata
from collections.abc import Callable

from evra.speech.dates import dates, decades, times, years
from evra.speech.money import measures, money
from evra.speech.number_words import (
    AMOUNT,
    GROUPED,
    apart,
    cardinal,
    digit_by_digit,
    number,
    ordinal,
)

# Step: characters. Every digit of any script becomes 0-9, so later steps see only those.

_SPACES = re.compile(r"[^\S\n]+")
_BREAKS = re.compile(r"\n[ \n]*\n")
_FRACTIONS = {
    "\N{VULGAR FRACTION ONE HALF}": "a half",
    "\N{VULGAR FRACTION ONE QUARTER}": "a quarter",
    "\N{VULGAR FRACTION THREE QUARTERS}": "three quarters",
    "\N{VULGAR FRACTION ONE THIRD}": "a third",
    "\N{VULGAR FRACTION TWO THIRDS}": "two thirds",
}
_POWERS = {"\N{SUPERSCRIPT TWO}": " squared", "\N{SUPERSCRIPT THREE}": " cubed"}


# the length is bounded: a number of thousands of digits would make `html.unescape` raise
_ENTITY = re.compile(r"&(?:#\d{1,7}|#[xX][\da-fA-F]{1,6}|[A-Za-z][A-Za-z\d]{1,31});")
# hyphen, non-breaking hyphen, figure dash, minus sign
_HYPHENS = str.maketrans(dict.fromkeys("\u2010\u2011\u2012\u2212", "-"))


def _characters(text: str) -> str:
    text = _ENTITY.sub(lambda m: html.unescape(m[0]), text).translate(_HYPHENS)
    out: list[str] = []
    previous = ""
    for char in text.replace("\r\n", "\n").replace("\r", "\n"):
        if char in _FRACTIONS:
            joined = "and " if previous.isdigit() else ""
            out.append(f" {joined}{_FRACTIONS[char]} ")
        elif char in _POWERS and previous.isalnum():
            out.append(_POWERS[char])
        elif char.isdecimal():
            out.append(str(unicodedata.decimal(char)))
        elif char.isdigit():  # superscripts, circled digits
            out.append(f" {unicodedata.digit(char)} ")
        else:
            out.append(char)
        previous = char
    # one space and at most one blank line in a row: later patterns rely on it
    return _BREAKS.sub("\n\n", _SPACES.sub(" ", "".join(out)))


# Step: code. A fenced block is not read out, closed or not.


def _code(text: str) -> str:
    kept: list[str] = []
    fence = ""
    for line in text.split("\n"):
        start = line.lstrip()[:3]
        if fence:
            if start == fence:
                fence = ""
        # backticks further along the line make it inline code, not a fence
        elif start == "~~~" or (start == "```" and "`" not in line.lstrip().lstrip("`")):
            fence = start
            kept.append("")
        else:
            kept.append(line)
    return "\n".join(kept)


# Step: links. A named link is its name; a bare address is "the link".

_NAMED_LINK = re.compile(r"!?\[([^\[\]\n]*)\]\((?:[^()\s]|\([^()\s]*\))*\)")
_ADDRESS = re.compile(r"(?:https?://|www\.)[^\s<>\[\]]+")


def _links(text: str) -> str:
    def address(match: re.Match[str]) -> str:
        found = match[0]
        return "the link" + found[len(found.rstrip(".,;:!?)'\"")) :]

    return _ADDRESS.sub(address, _NAMED_LINK.sub(r"\1", text))


# Step: citations. "[3]", "[m1:12]", "[u:3, user]" and "(m:2)" are marks, not words.

# No two alternatives read the same text, and an item once read is never read another way: with
# either fault a long unclosed list takes exponential time.
_CITED = (
    r"(?>\d{1,3}|m\d{0,6}:\d{1,9}|u\d{1,6}:\d{1,9}|[udnw]:[\w-]+|u\d+"
    r"|user(?:\.\d+)?|[nd]\.\d+|g)"
)
_CITATION = re.compile(
    rf"\[{_CITED}(?>(?: ?[,;] ?{_CITED}))*+\]|\((?>[md]:\d+)(?>(?: ?, ?[md]:\d+))*+\)"
)


def _citations(text: str) -> str:
    return _CITATION.sub("", text)


# Step: lines. A list item, a heading and a table row each end as a sentence.

_RULE = re.compile(r"[-*_=|: ]+")
_MARKER = re.compile(r"(?:#{1,6} |[-*+\N{BULLET}] (?:\[[ xX]\] ?)?|\d{1,3}[.)] )")


# ">" opens a quote unless a number follows it straight away, when it means "more than"
_QUOTE = re.compile(r"(?:>(?!=?[$£€₹¥~+-]?\.?\d) *+)++")


def _lines(text: str) -> str:
    lines: list[str] = []
    unended = False  # whether the last line may still need its full stop

    def end_sentence() -> None:
        nonlocal unended
        if unended:
            last = lines[-1].rstrip("*_` ")
            if last and last[-1] not in ".!?:;,":
                lines[-1] += "."
            unended = False

    for raw in text.split("\n"):
        line = raw.strip()
        quote = _QUOTE.match(line)
        if quote:
            line = line[quote.end() :]
        marker = _MARKER.match(line)
        if not line or _RULE.fullmatch(line):
            end_sentence()
            continue
        item = True
        if marker:
            line = line[marker.end() :].rstrip("# ")
        elif line.startswith("|"):
            line = ", ".join(cell for cell in (c.strip() for c in line.split("|")) if cell)
        else:
            item = False
        if item:
            end_sentence()
        lines.append(line)
        unended = True
        if item:
            end_sentence()
    return " ".join(lines)


# Step: emphasis. Stars, underscores and backticks are never said.

_TIMES = re.compile(r"(?<=\d) ?[*\N{MULTIPLICATION SIGN}] ?(?=\d)")


def _emphasis(text: str) -> str:
    text = _TIMES.sub(" times ", text)
    return text.replace("*", "").replace("`", "").replace("~~", "").replace("_", " ")


# Step: okay. The voice often babbles after a bare "OK", and hardly ever after "okay".

# "O.K." keeps its last stop where that ends the sentence
_OK = re.compile(r"\b[Oo][Kk]\b|(?<![\w.])[Oo]\.[Kk]\b(?:\.(?= ?[a-z,;:?!)]))?")
_PLACE = re.compile(r"\b([A-Z][a-z]+), \Z")
_ZIP = re.compile(r" \d{5}\b")
# before ", OK" these are no place, so it is not Oklahoma's code
_NO_PLACES = frozenset(
    [
        *["Yes", "Yeah", "Yep", "No", "Well", "Sure", "Right", "Alright", "Fine", "So", "Oh"],
        *["Ah", "Hmm", "Now", "Then", "And", "But", "Great", "Good", "Perfect", "Cool", "Thanks"],
        *["Sorry", "Hey", "Hi", "Hello"],
    ]
)


def _okay(text: str) -> str:
    def said(match: re.Match[str]) -> str:
        if match[0] == "OK":
            start = match.start()
            place = _PLACE.search(text[max(0, start - 30) : start])
            if (place and place[1] not in _NO_PLACES) or _ZIP.match(text, match.end()):
                return match[0]
        return "okay"

    return _OK.sub(said, text)


# Step: marks. Comparisons, arrows and the other signs that change what the numbers mean, before
# anything turns those numbers into words.

_COMPARISONS = {"<": "less than", ">": "more than", "<=": "at most", ">=": "at least"}
_MARKS: tuple[tuple[re.Pattern[str], str], ...] = tuple(
    (re.compile(pattern), words)
    for pattern, words in (
        (r"->|=>|[\u2192\u21d2]", " to "),
        ("\u2264", " at most "),
        ("\u2265", " at least "),
        (r"\bC\+\+", "C plus plus"),
        (r"\b([CF])#(?!\w)", r"\1 sharp"),
        # between two single letters: "x<y". Anything longer may be a tag
        (r"(?<![^\s(])([A-Za-z]) ?< ?(?=[A-Za-z](?![A-Za-z>]))", r"\1 less than "),
        (r"(?<![^\s(])([A-Za-z]) ?> ?(?=[A-Za-z](?![A-Za-z>]))", r"\1 more than "),
        (r"[~\u2248] ?(?=[$£€₹¥]?\.?\d)", "about "),
        ("\u00f7", " divided by "),
        (r"(?<=\w)\^(?=-?\d)", " to the power of "),
        (r"(?<=\d)x(?![A-Za-z\d])", " times"),
        (r"\b(I|[Ww]e|[Yy]ou|[Tt]hey) <3(?![\d.])", r"\1 love"),
    )
)
_COMPARISON = re.compile(r"(?<![<>=-])([<>]=?) ?(?=(?:US|CA|A)?[-$£€₹¥]?\.?\d)")
_OR_MORE = re.compile(rf"(?<![\d.$£€₹¥])(?<!\d,)({GROUPED}(?:\.\d+)?)(%|[kKM])?\+(?![+\d]| ?\d)")


# what makes the text before a hyphen the end of a number
_NUMBER_BEFORE = (
    r"(?:(?<=\d)|(?<=[ap]m)|(?<=%)|(?<=\d[kKMmhs])|(?<=\dmin)"
    r"|(?<=\d(?:kg|km|cm|mm|ms|mn|bn|tn|KB|MB|GB|TB))"
    r"|(?<=\d [kKMmhs])|(?<=\d min)|(?<=\d (?:kg|km|cm|mm|ms|mn|bn|tn|KB|MB|GB|TB)))"
)
# A spaced hyphen is a range, like any other. Only in a sum being worked ("= 7", "is 10") is it
# minus.
_WORKED = re.compile(
    rf"{_NUMBER_BEFORE} - (?=(?:US|CA|A)?[$£€₹¥]?{AMOUNT}(?: ?(?:%|[A-Za-z]{{1,3}}\b))?"
    r" ?(?:=|is\b|equals\b) ?-?[$£€₹¥]?\.?\d)"
)
# "4s" after "iPhone" is a model, not four seconds
_IPHONES = re.compile(r"\b(?i:iphone) [4-6]s(?:(?:, | and | or |/)[4-6]s)*(?![A-Za-z])")
_MODEL = re.compile(r"([4-6])s")


def _iphones(match: re.Match[str]) -> str:
    return _MODEL.sub(lambda m: f"{cardinal(int(m[1]))} s", match[0])


def _marks(text: str) -> str:
    for pattern, words in _MARKS:
        text = pattern.sub(words, text)
    text = _COMPARISON.sub(lambda m: f" {_COMPARISONS[m[1]]} ", text)
    text = _IPHONES.sub(_iphones, _WORKED.sub(" minus ", text))
    return _OR_MORE.sub(lambda m: apart(m, f"more than {m[1]}{m[2] or ''}"), text)


# Step: phone numbers, read digit by digit with a pause between the groups.

_DIGIT_GROUPS = re.compile(r"(?<![\d.,])\+?\d+(?:[ -]\d+)*")
_LOCAL_PHONE = re.compile(r"\d{3}-\d{4}")
_A_YEAR = re.compile(r"(?:19|20)\d\d")


def _phones(text: str) -> str:
    def phone(match: re.Match[str]) -> str:
        found = match[0]
        plus = found.startswith("+")
        groups = re.split("[ -]", found.lstrip("+"))
        total = sum(map(len, groups))
        if all(_A_YEAR.fullmatch(group) for group in groups):
            return found
        if not (
            ((plus or groups[0].startswith("0")) and total >= 8)
            or (len(groups) >= 3 and total >= 9)
            or _LOCAL_PHONE.fullmatch(found)
        ):
            return found
        said = ", ".join(digit_by_digit(group) for group in groups)
        return f"plus {said}" if plus else said

    return _DIGIT_GROUPS.sub(phone, text)


# Step: minus.

_MINUS = re.compile(r"(?<![\w.%)$£€₹¥])-(?=(?:US|CA|A)?[$£€₹¥]?\.?\d)")


def _minus(text: str) -> str:
    return _MINUS.sub("minus ", text)


# Step: ranges. "2-3" and "5pm-6pm" are "to".

_RANGE = re.compile(rf"{_NUMBER_BEFORE} ?[-\N{{EN DASH}}] ?(?=[$£€₹¥]?\d)")
_QUARTERS = re.compile(r"\b(Q[1-4]) ?[-\N{EN DASH}] ?(?=Q[1-4])")


def _ranges(text: str) -> str:
    return _RANGE.sub(" to ", _QUARTERS.sub(r"\1 to ", text))


# Step: units written as signs.

_UNITS = {
    "%": "percent",
    "\N{DEGREE SIGN}C": "degrees Celsius",
    "\N{DEGREE SIGN}F": "degrees Fahrenheit",
    "\N{DEGREE SIGN}": "degrees",
}
_UNIT_SIGN = re.compile("%|\N{DEGREE SIGN}[CF]?")


def _units(text: str) -> str:
    return _UNIT_SIGN.sub(lambda m: apart(m, _UNITS[m[0]]), text)


# Step: ordinals and fractions.

_ORDINAL = re.compile(r"(?<![\d,.])(\d+(?:,\d{3}(?!\d))*)(?:st|nd|rd|th)\b")
_FRACTION_WORDS = {
    "1/2": ("a half", "a half"),  # alone, and after a whole number
    "1/3": ("one third", "a third"),
    "2/3": ("two thirds", "two thirds"),
    "1/4": ("a quarter", "a quarter"),
    "3/4": ("three quarters", "three quarters"),
}
_NAMED = "|".join(_FRACTION_WORDS)
_MIXED = re.compile(rf"(?<![\d/.,])(\d+) ({_NAMED})(?![\d/]|\.\d)")
_FRACTION = re.compile(rf"(?<![\d/.])(?:{_NAMED})(?![\d/]|\.\d)")


def _ordinals(text: str) -> str:
    return _ORDINAL.sub(lambda m: ordinal(m[1]), text)


def _fractions(text: str) -> str:
    text = text.replace("24/7", "24 7").replace("50/50", "50 50")
    text = _MIXED.sub(lambda m: f"{m[1]} and {_FRACTION_WORDS[m[2]][1]}", text)
    text = _FRACTION.sub(lambda m: apart(m, _FRACTION_WORDS[m[0]][0]), text)
    text = re.sub(r"(?<=\d)/(?=\d)", " over ", text)
    return text.replace("/", " ")


# Step: signs that stand for words.

_SIGNS = tuple(
    (re.compile(pattern), words)
    for pattern, words in (
        (r"&", " and "),
        (r"@", " at "),
        (r"=", " equals "),
        (r"\+(?= ?\d)", " plus "),
        (r"#(?=\d)", "number "),
        (r"(?<=\d):(?=\d)", " to "),
    )
)


def _signs(text: str) -> str:
    for pattern, words in _SIGNS:
        text = pattern.sub(words, text)
    return text


# Step: numbers. Letters glued to digits come apart ("Q3"), then every digit left is words.

_GLUED = re.compile(r"(?<=[^\W\d_])-?(?=\d)|(?<=\d)(?=[^\W\d_])")
_POINT = re.compile(r"(?<![\w.])\.(\d+)")
_NUMBER = re.compile(GROUPED + r"(?:\.\d+)*")


def _numbers(text: str) -> str:
    text = _GLUED.sub(" ", text)
    text = _POINT.sub(lambda m: f"point {digit_by_digit(m[1])}", text)
    return _NUMBER.sub(lambda m: number(m[0]), text)


# Step: tidy. Only letters, spaces and the punctuation of speech reach the voice.

_SPOKEN_MARKS = frozenset(
    " .,!?;:'\"()-"
    "\N{HORIZONTAL ELLIPSIS}\N{EM DASH}\N{EN DASH}"
    "\N{LEFT SINGLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK}"
    "\N{LEFT DOUBLE QUOTATION MARK}\N{RIGHT DOUBLE QUOTATION MARK}"
)


def _tidy(text: str) -> str:
    kept = "".join(
        c if c in _SPOKEN_MARKS or unicodedata.category(c)[0] in "LM" else " " for c in text
    )
    kept = " ".join(kept.split()).replace("( ", "(").replace(" )", ")").replace("()", "")
    kept = re.sub(r" (?=[.,!?;:](?: |$|[.,!?;:]))", "", " ".join(kept.split()))
    kept = re.sub(r"([.,!?;:])[,;:]+", r"\1", kept)
    kept = re.sub(r"(?<![,;:])[,;:]+(?=[.!?])", "", kept)
    kept = kept.lstrip(" .,!?;:)-\N{EM DASH}\N{EN DASH}").rstrip(" -(")
    return kept if any(c.isalpha() for c in kept) else ""


_STEPS: tuple[Callable[[str], str], ...] = (
    _characters,
    _code,
    _links,
    _citations,
    _lines,
    _emphasis,
    _okay,
    _marks,
    dates,
    _phones,
    _minus,
    money,
    _ranges,
    times,
    _units,
    _ordinals,
    decades,
    measures,
    years,
    _fractions,
    _signs,
    _numbers,
    _tidy,
)


def spoken(text: str) -> str:
    """`text` as a voice should say it, on one line; "" when there is nothing to say."""
    for step in _STEPS:
        text = step(text)
    return text
