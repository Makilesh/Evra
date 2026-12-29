"""Written text as words a voice can say. The chat keeps showing the original.

`spoken` runs named steps in order, and the order matters: each one still needs marks that a
later one removes, and whatever reads a number must run before the plain numbers become words.

Text can be long, so no pattern may backtrack badly: a pattern that starts with digits is
anchored to the start of its run, and none starts with an optional run of spaces.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable

_ONES = [
    "zero",
    "one",
    "two",
    "three",
    "four",
    "five",
    "six",
    "seven",
    "eight",
    "nine",
    "ten",
    "eleven",
    "twelve",
    "thirteen",
    "fourteen",
    "fifteen",
    "sixteen",
    "seventeen",
    "eighteen",
    "nineteen",
]
_TENS = ["-", "-", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_SCALES = ((1_000_000_000, "billion"), (1_000_000, "million"), (1_000, "thousand"))
_LONGEST = 12  # digits: a longer whole number is read digit by digit
_IRREGULAR_ORDINALS = {
    "one": "first",
    "two": "second",
    "three": "third",
    "five": "fifth",
    "eight": "eighth",
    "nine": "ninth",
    "twelve": "twelfth",
}
_MONTHS = [
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
]
_MONTH = "|".join(
    [
        *_MONTHS,
        *["Jan", "Feb", "Mar", "Apr", "Jun", "Jul", "Aug", "Sept", "Sep", "Oct", "Nov", "Dec"],
    ]
)


def _under_thousand(value: int) -> str:
    hundreds, rest = divmod(value, 100)
    words = [f"{_ONES[hundreds]} hundred"] if hundreds else []
    if rest or not words:
        if rest < 20:
            last = _ONES[rest]
        else:
            tens, ones = divmod(rest, 10)
            last = f"{_TENS[tens]}-{_ONES[ones]}" if ones else _TENS[tens]
        words += ["and", last] if words else [last]
    return " ".join(words)


def _cardinal(value: int) -> str:
    words: list[str] = []
    for size, name in _SCALES:
        count, value = divmod(value, size)
        if count:
            words.append(f"{_under_thousand(count)} {name}")
    if value or not words:
        if words and value < 100:
            words.append("and")
        words.append(_under_thousand(value))
    return " ".join(words)


def _digit_by_digit(digits: str) -> str:
    return " ".join(_ONES[int(d)] for d in digits if d.isdigit())


def _whole(text: str) -> str:
    """A run of digits, with or without thousands commas."""
    digits = text.replace(",", "")
    if len(digits) > _LONGEST or (len(digits) > 1 and digits.startswith("0")):
        return _digit_by_digit(digits)
    return _cardinal(int(digits))


def _number(text: str) -> str:
    """A whole number, a decimal ("2.4") or a version ("1.2.3")."""
    first, *rest = text.split(".")
    if len(rest) == 1:
        return f"{_whole(first)} point {_digit_by_digit(rest[0])}"
    return " point ".join(_whole(part) for part in (first, *rest))


def _ordinal(text: str) -> str:
    words = _whole(text)
    cut = max(words.rfind(" "), words.rfind("-")) + 1
    last = words[cut:]
    if last in _IRREGULAR_ORDINALS:
        last = _IRREGULAR_ORDINALS[last]
    elif last.endswith("y"):
        last = f"{last[:-1]}ieth"
    else:
        last = f"{last}th"
    return words[:cut] + last


def _year(value: int) -> str:
    century, rest = divmod(value, 100)
    if value % 1000 < 10:
        thousands = f"{_ONES[value // 1000]} thousand"
        return f"{thousands} and {_ONES[rest]}" if rest else thousands
    if not rest:
        return f"{_cardinal(century)} hundred"
    tail = f"oh {_ONES[rest]}" if rest < 10 else _cardinal(rest)
    return f"{_cardinal(century)} {tail}"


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


def _characters(text: str) -> str:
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
        elif start in ("```", "~~~"):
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
        line = raw.strip().lstrip("> ")  # quote marks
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


# Step: dates written as 2026-12-29.

_ISO_DATE = re.compile(r"(?<![\d-])((?:19|20)\d\d)-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])(?![\d-])")


def _dates(text: str) -> str:
    def date(match: re.Match[str]) -> str:
        month = _MONTHS[int(match[2]) - 1]
        return f"{month} {_ordinal(str(int(match[3])))}, {_year(int(match[1]))}"

    return _ISO_DATE.sub(date, text)


# Step: phone numbers, read digit by digit with a pause between the groups.

_DIGIT_GROUPS = re.compile(r"(?<![\d.,])\+?\d+(?:[ -]\d+)*")
_LOCAL_PHONE = re.compile(r"\d{3}-\d{4}")


def _phones(text: str) -> str:
    def phone(match: re.Match[str]) -> str:
        found = match[0]
        plus = found.startswith("+")
        groups = re.split("[ -]", found.lstrip("+"))
        total = sum(map(len, groups))
        if not (
            ((plus or groups[0].startswith("0")) and total >= 8)
            or (len(groups) >= 3 and total >= 9)
            or _LOCAL_PHONE.fullmatch(found)
        ):
            return found
        said = ", ".join(_digit_by_digit(group) for group in groups)
        return f"plus {said}" if plus else said

    return _DIGIT_GROUPS.sub(phone, text)


# Step: minus.

_MINUS = re.compile(r"(?<![\w.%)])[-\N{MINUS SIGN}](?=[$£€₹]?\.?\d)")


def _minus(text: str) -> str:
    return _MINUS.sub("minus ", text)


# Step: money. The unit follows the amount, and a range names it once.

_CURRENCIES = {
    "$": ("dollar", "dollars"),
    "£": ("pound", "pounds"),
    "€": ("euro", "euros"),
    "₹": ("rupee", "rupees"),
}
_SMALL_COINS = {"$": ("cent", "cents"), "€": ("cent", "cents"), "£": ("penny", "pence")}
_MAGNITUDES = {"k": "thousand", "m": "million", "bn": "billion"}
# Digits with thousands commas, or lakhs ("1,50,000"). The lakh form is looked for only where a
# number starts: looked for at every group, "1,11,11,11" would be rescanned from each one.
_GROUPED = (
    r"(?:(?<![\d,])\d{1,2}(?:,\d\d(?=,))++,\d{3}(?!\d)(?:,\d{3}(?!\d))*+"
    r"|\d+(?:,\d{3}(?!\d))*+)"
)
_AMOUNT = _GROUPED + r"(?:\.\d+)?"
_MONEY = re.compile(
    rf"([$£€₹]) ?({_AMOUNT})(?: ?[-\N{{EN DASH}}] ?[$£€₹]? ?({_AMOUNT}))?"
    r"(?: ?(thousand|million|billion|trillion|bn|k|m)(?![A-Za-z]))?"
)
_MONEY_AFTER = re.compile(rf"(?<![\d,.])({_AMOUNT}) ?([$£€₹])(?! ?\d)")


def _money(text: str) -> str:
    def money(match: re.Match[str]) -> str:
        symbol, amount, upper, scale = match.groups()
        one, many = _CURRENCIES[symbol]
        scale = _MAGNITUDES.get(scale, scale)
        if upper:
            middle = f" {scale}" if scale else ""
            return f"{_number(amount)} to {_number(upper)}{middle} {many}"
        if scale:
            return f"{_number(amount)} {scale} {many}"
        whole, _, cents = amount.partition(".")
        if len(cents) not in (0, 2):
            return f"{_number(amount)} {many}"
        unit = one if whole == "1" else many
        if cents in ("", "00"):
            return f"{_whole(whole)} {unit}"
        small = str(int(cents))
        if whole == "0" and symbol in _SMALL_COINS:
            return f"{_whole(small)} {_SMALL_COINS[symbol][small != '1']}"
        tail = f"oh {_whole(small)}" if int(cents) < 10 else _whole(small)
        return f"{_whole(whole)} {unit} {tail}"

    def after(match: re.Match[str]) -> str:
        one, many = _CURRENCIES[match[2]]
        return f"{_number(match[1])} {one if match[1] == '1' else many}"

    return _MONEY_AFTER.sub(after, _MONEY.sub(money, text))


# Step: years and decades, which are said in pairs.

_DECADE = re.compile(r"(?<![\d,.])['\N{RIGHT SINGLE QUOTATION MARK}]?(\d{4}|\d{2})'?s(?![A-Za-z])")
_YEAR = r"(?:1[1-9]\d\d|20\d\d)"
_DATED = re.compile(
    rf"\b((?:(?i:in|since|by|from|until|of|during) )"
    rf"|(?:{_MONTH}|Q[1-4])\.?,? (?:\d{{1,2}}(?:st|nd|rd|th)?,? )?)"
    rf"({_YEAR}(?![\d]|[.,]\d)(?:(?: to | and | or | ?[-\N{{EN DASH}}] ?){_YEAR}(?![\d]|[.,]\d))*)"
)
_YEAR_SPAN = re.compile(
    r"(?<![\d,.$£€₹])((?:19|20)\d\d)[-\N{EN DASH}]((?:19|20)\d\d)(?![\d]|[.,]\d)"
)
_COUNTED = re.compile(
    r" (?:people|persons?|users|customers|employees|members|votes|words|items|meetings|calls"
    r"|emails|messages|files|documents|records|pages|rows|lines|units|orders|tickets|copies"
    r"|points|times|seconds|minutes|hours|days|weeks|months|years|dollars|pounds|euros|rupees"
    r"|miles|metres|meters|kilometres|kilometers|km|kg|percent|%)(?![A-Za-z])"
)


def _decade(match: re.Match[str]) -> str:
    value = int(match[1])
    century, rest = divmod(value, 100)
    if len(match[1]) == 4 and not rest:
        if value % 1000 == 0:
            return f"{_cardinal(value // 1000)} thousands"
        return f"{_cardinal(century)} hundreds"
    if rest % 10 or not rest:
        return match[0]
    tens = "tens" if rest == 10 else f"{_TENS[rest // 10][:-1]}ies"
    return f"{_cardinal(century)} {tens}" if len(match[1]) == 4 else tens


def _years(text: str) -> str:
    def dated(match: re.Match[str]) -> str:
        if _COUNTED.match(match.string, match.end()):
            return match[0]
        years = re.sub(r" ?[-\N{EN DASH}] ?", " to ", match[2])
        return match[1] + re.sub(r"\d{4}", lambda y: _year(int(y[0])), years)

    def span(match: re.Match[str]) -> str:
        first, last = int(match[1]), int(match[2])
        if first >= last:
            return match[0]
        return f"{_year(first)} to {_year(last)}"

    return _YEAR_SPAN.sub(span, _DATED.sub(dated, _DECADE.sub(_decade, text)))


# Step: ranges. "2-3" and "5pm-6pm" are "to".

_RANGE = re.compile(r"(?:(?<=\d)|(?<=[ap]m)|(?<=%)) ?[-\N{EN DASH}] ?(?=[$£€₹]?\d)")


def _ranges(text: str) -> str:
    return _RANGE.sub(" to ", text)


# Step: times of day.

_HALF = r"[AaPp]\.?[Mm](?![A-Za-z])\.?"
_CLOCK = re.compile(rf"(?<![\d:])([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?(?!\d)( ?{_HALF})?")
_HOUR = re.compile(rf"(?<![\d.:,])(1[0-2]|0?[1-9])( ?{_HALF})")


def _half(match: re.Match[str], written: str) -> str:
    """ "p m", keeping the full stop when "p.m." also ended the sentence."""
    rest = match.string[match.end() : match.end() + 2]
    ends = written.endswith(".") and (not rest or (rest[0] == " " and rest[1:].isupper()))
    return f" {written.strip()[0].lower()} m{'.' if ends else ''}"


def _times(text: str) -> str:
    def clock(match: re.Match[str]) -> str:
        hour, minute = int(match[1]), int(match[2])
        half = match[3]
        said = _cardinal(hour)
        if minute:
            said += f" oh {_ONES[minute]}" if minute < 10 else f" {_cardinal(minute)}"
        elif not half:
            if hour == 0:
                return "midnight"
            said += " o'clock" if hour <= 12 else " hundred"
        return said + (_half(match, half) if half else "")

    def bare_hour(match: re.Match[str]) -> str:
        return _cardinal(int(match[1])) + _half(match, match[2])

    return _HOUR.sub(bare_hour, _CLOCK.sub(clock, text))


# Step: units written as signs.

_UNITS = (
    ("%", " percent"),
    ("\N{DEGREE SIGN}C", " degrees Celsius"),
    ("\N{DEGREE SIGN}F", " degrees Fahrenheit"),
    ("\N{DEGREE SIGN}", " degrees"),
)


def _units(text: str) -> str:
    for sign, words in _UNITS:
        text = text.replace(sign, words)
    return text


# Step: ordinals and fractions.

_ORDINAL = re.compile(r"(?<![\d,.])(\d+(?:,\d{3}(?!\d))*)(?:st|nd|rd|th)\b")
_SAID_FRACTIONS = {"1/2": "a half", "1/4": "a quarter", "3/4": "three quarters"}
_FRACTION = re.compile(r"(?<![\d/.])(?:1/2|1/4|3/4)(?![\d/]|\.\d)")


def _ordinals(text: str) -> str:
    return _ORDINAL.sub(lambda m: _ordinal(m[1]), text)


def _fractions(text: str) -> str:
    text = text.replace("24/7", "24 7").replace("50/50", "50 50")
    text = _FRACTION.sub(lambda m: _SAID_FRACTIONS[m[0]], text)
    text = re.sub(r"(?<=\d)/(?=\d)", " slash ", text)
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
        (r"~(?=\d)", "about "),
        (r"(?:(?<=\d)|(?<=\d )) ?<(?= ?\d)", " less than "),
        (r"(?:(?<=\d)|(?<=\d )) ?>(?= ?\d)", " more than "),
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
_NUMBER = re.compile(_GROUPED + r"(?:\.\d+)*")


def _numbers(text: str) -> str:
    text = _GLUED.sub(" ", text)
    text = _POINT.sub(lambda m: f"point {_digit_by_digit(m[1])}", text)
    return _NUMBER.sub(lambda m: _number(m[0]), text)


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
    kept = " ".join(kept.split()).replace("()", "")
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
    _dates,
    _phones,
    _minus,
    _money,
    _years,
    _ranges,
    _times,
    _units,
    _ordinals,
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
