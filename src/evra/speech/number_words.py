"""Numbers as words, and what the steps of `spoken` share about digits."""

from __future__ import annotations

import re

ONES = [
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
TENS = ["-", "-", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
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


def _under_thousand(value: int) -> str:
    hundreds, rest = divmod(value, 100)
    words = [f"{ONES[hundreds]} hundred"] if hundreds else []
    if rest or not words:
        if rest < 20:
            last = ONES[rest]
        else:
            tens, ones = divmod(rest, 10)
            last = f"{TENS[tens]}-{ONES[ones]}" if ones else TENS[tens]
        words += ["and", last] if words else [last]
    return " ".join(words)


def cardinal(value: int) -> str:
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


def digit_by_digit(digits: str) -> str:
    return " ".join(ONES[int(d)] for d in digits if d.isdigit())


def whole(text: str) -> str:
    """A run of digits, with or without thousands commas."""
    digits = text.replace(",", "")
    if len(digits) > _LONGEST or (len(digits) > 1 and digits.startswith("0")):
        return digit_by_digit(digits)
    return cardinal(int(digits))


def number(text: str) -> str:
    """A whole number, a decimal ("2.4") or a version ("1.2.3")."""
    first, *rest = text.split(".")
    if not first:  # ".50"
        return f"point {digit_by_digit(rest[0])}"
    if len(rest) == 1:
        return f"{whole(first)} point {digit_by_digit(rest[0])}"
    return " point ".join(whole(part) for part in (first, *rest))


def ordinal(text: str) -> str:
    words = whole(text)
    cut = max(words.rfind(" "), words.rfind("-")) + 1
    last = words[cut:]
    if last in _IRREGULAR_ORDINALS:
        last = _IRREGULAR_ORDINALS[last]
    elif last.endswith("y"):
        last = f"{last[:-1]}ieth"
    else:
        last = f"{last}th"
    return words[:cut] + last


def year(value: int) -> str:
    century, rest = divmod(value, 100)
    if value % 1000 < 10:
        thousands = f"{ONES[value // 1000]} thousand"
        return f"{thousands} and {ONES[rest]}" if rest else thousands
    if not rest:
        return f"{cardinal(century)} hundred"
    tail = f"oh {ONES[rest]}" if rest < 10 else cardinal(rest)
    return f"{cardinal(century)} {tail}"


# Digits with thousands commas, or lakhs ("1,50,000"). The lakh form is looked for only where a
# number starts: looked for at every group, "1,11,11,11" would be rescanned from each one.
GROUPED = (
    r"(?:(?<![\d,])\d{1,2}(?:,\d\d(?=,))++,\d{3}(?!\d)(?:,\d{3}(?!\d))*+"
    r"|\d+(?:,\d{3}(?!\d))*+)"
)
AMOUNT = rf"(?:{GROUPED}(?:\.\d+)?|\.\d+)"  # also ".50"


# nouns a length of time stands in front of
SECONDS_NOUNS = "timeout|delay|wait|limit|clip|break|pause|window|call|video|ad|timer|gap"


def apart(match: re.Match[str], words: str) -> str:
    """`words` in place of `match`, never run into a letter or digit beside it."""
    text, start, end = match.string, match.start(), match.end()
    before = " " if start and text[start - 1].isalnum() else ""
    after = " " if end < len(text) and text[end].isalnum() else ""
    return f"{before}{words}{after}"
