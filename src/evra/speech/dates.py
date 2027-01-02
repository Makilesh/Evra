"""Steps for dates, times of day, years and decades."""

from __future__ import annotations

import re

from evra.speech.number_words import (
    ONES,
    SECONDS_NOUNS,
    TENS,
    apart,
    cardinal,
    ordinal,
    year,
)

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


_ISO_DATE = re.compile(
    r"(?<![\d/.-])((?:19|20)\d\d)([-/])(0[1-9]|1[0-2])\2(0[1-9]|[12]\d|3[01])(?![\d/-])"
    r"(?:T(\d\d:\d\d(?::\d\d)?)(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?)?"
)
_SHORT_DATE = re.compile(r"(?<![\d/.-])(\d{1,2})([/-])(\d{1,2})\2((?:19|20)\d\d)(?![\d/-]|\.\d)")
_MONTH_OF_YEAR = re.compile(r"(?<![\d/.-])((?:19|20)\d\d)-(0[1-9]|1[0-2])(?![\d/-]|\.\d)")


def _date(month: int, day: int, in_year: int) -> str:
    return f"{_MONTHS[month - 1]} {ordinal(str(day))}, {year(in_year)}"


def dates(text: str) -> str:
    def iso(match: re.Match[str]) -> str:
        said = _date(int(match[3]), int(match[4]), int(match[1]))
        if match[5]:
            said += f" at {match[5]}"  # left for the times step
        return apart(match, said)

    def short(match: re.Match[str]) -> str:
        first, second, in_year = int(match[1]), int(match[3]), int(match[4])
        if not (first and second) or min(first, second) > 12 or max(first, second) > 31:
            return match[0]
        if first > 12:
            return apart(match, _date(second, first, in_year))
        if second > 12:
            return apart(match, _date(first, second, in_year))
        # which is the month is not known: the numbers, in the order written
        return apart(match, f"{cardinal(first)}, {cardinal(second)}, {year(in_year)}")

    def month_of_year(match: re.Match[str]) -> str:
        return apart(match, f"{_MONTHS[int(match[2]) - 1]} {year(int(match[1]))}")

    text = _SHORT_DATE.sub(short, _ISO_DATE.sub(iso, text))
    return _MONTH_OF_YEAR.sub(month_of_year, text)


_HALF = r"[AaPp]\.?[Mm](?![A-Za-z])\.?"
_CLOCK = re.compile(rf"(?<![\d:])([01]?\d|2[0-4]):([0-5]\d)(?::([0-5]\d))?(?!\d)( ?{_HALF})?")
_HOUR = re.compile(rf"(?<![\d.:,])(1[0-2]|0?[1-9])( ?{_HALF})")


def _half(match: re.Match[str], written: str) -> str:
    """ "p m", keeping the full stop when "p.m." also ended the sentence."""
    rest = match.string[match.end() : match.end() + 2]
    ends = written.endswith(".") and (not rest or (rest[0] == " " and rest[1:].isupper()))
    return f" {written.strip()[0].lower()} m{'.' if ends else ''}"


def times(text: str) -> str:
    def clock(match: re.Match[str]) -> str:
        hour, minute, second = int(match[1]), int(match[2]), int(match[3] or 0)
        half = match[4]
        if hour == 24 and (minute or second):
            return match[0]
        if hour in (0, 24) and not half and (second or (match[3] and minute)):
            parts = [(minute, "minute"), (second, "second")]
            said = " ".join(f"{cardinal(n)} {unit}{'s' * (n != 1)}" for n, unit in parts if n)
            return said
        said = cardinal(hour)
        if minute:
            said += f" oh {ONES[minute]}" if minute < 10 else f" {cardinal(minute)}"
        elif not half:
            if hour in (0, 24):
                return "midnight"
            said += " o'clock" if hour <= 12 else " hundred"
        if second:
            said += f" and {cardinal(second)} second{'s' * (second != 1)}"
        return said + (_half(match, half) if half else "")

    def bare_hour(match: re.Match[str]) -> str:
        return cardinal(int(match[1])) + _half(match, match[2])

    return _HOUR.sub(bare_hour, _CLOCK.sub(clock, text))


_DECADE = re.compile(
    r"(?<![\d,.])(['\N{RIGHT SINGLE QUOTATION MARK}])?(\d{4}|\d{2})'?s(?![A-Za-z])"
)
_HUNDREDS_OF = re.compile(r"(?<![\d,.])(10|100|1000)s(?= of\b)")
_MANY = {"10": "tens", "100": "hundreds", "1000": "thousands"}
# Without the apostrophe, "30s" is thirty seconds, unless a word leads it or it is joined to
# another decade. "the 30s timeout" is seconds all the same.
_LEAD = r"(?i:the|his|her|their|my|your|our|its|low|mid|high|upper|early|late|ages|aged)[ -]"
_LEADS_DECADE = re.compile(rf"\b{_LEAD}\Z")
# the other of two joined decades says they are decades: it is led, or it is "teens"
_OTHER = rf"(?:teens|{_LEAD}(?:19|20)?[2-9]0'?s)"
_JOIN = r"(?: ?[-\N{EN DASH}] ?| (?:and|or|to|through) )"
_JOINED_BEFORE = re.compile(rf"\b{_OTHER}{_JOIN}\Z")
_JOINED_AFTER = re.compile(rf"{_JOIN}{_OTHER}(?![A-Za-z])")
_TIMED = re.compile(rf" (?:{SECONDS_NOUNS})s?(?![A-Za-z])")
_LOOK_BACK = 60  # characters: enough for any word that may lead a year


def _led_by(pattern: re.Pattern[str], match: re.Match[str]) -> bool:
    start = match.start()
    return pattern.search(match.string[max(0, start - _LOOK_BACK) : start]) is not None


def decades(text: str) -> str:
    def decade(match: re.Match[str]) -> str:
        apostrophe, digits = match[1], match[2]
        century, rest = divmod(int(digits), 100)
        long = len(digits) == 4
        if long and not rest:
            if century % 10 == 0:
                return apart(match, f"{cardinal(century // 10)} thousands")
            return apart(match, f"{cardinal(century)} hundreds")
        if rest % 10 or not rest:
            return match[0]
        if not (long or apostrophe):
            end = match.end()
            joined = rest >= 20 and (
                _led_by(_JOINED_BEFORE, match) or _JOINED_AFTER.match(match.string, end)
            )
            led = _led_by(_LEADS_DECADE, match) and not _TIMED.match(match.string, end)
            if not (joined or led):
                return match[0]
        tens = "tens" if rest == 10 else f"{TENS[rest // 10][:-1]}ies"
        return apart(match, f"{cardinal(century)} {tens}" if long else tens)

    text = _HUNDREDS_OF.sub(lambda m: _MANY[m[1]], text)
    return _DECADE.sub(decade, text)


# Years. From 1900 to 2099 a number is a year unless it is plainly a count; from 1100 to 1899 it
# is a year only after a word that leads one.
_FOUR_DIGITS = re.compile(r"(?<![\d,.$£€₹¥])(1[1-9]\d\d|20\d\d)(?![\dA-Za-z]|[.,]\d)")
_DAY = r"(?: \d{1,2}(?:st|nd|rd|th)?,?)?"
_CHAIN = r" (?:\d{4}(?: to | and | or | ))*\Z"  # "from 1850 to 1860", "in 2019 2020"
_SURELY_YEAR = re.compile(
    rf"\b(?:(?i:in|since|during|until)|(?:{_MONTH}|Q[1-4])\.?,?{_DAY}){_CHAIN}"
)
_LEADS_YEAR = re.compile(
    rf"\b(?:(?i:in|since|by|from|until|of|during)|(?:{_MONTH}|Q[1-4])\.?,?{_DAY}){_CHAIN}"
)
_COUNTED = re.compile(
    r" (?:people|persons|users|customers|employees|members|votes|words|items|meetings|calls"
    r"|emails|messages|files|documents|records|pages|rows|lines|units|orders|tickets|copies"
    r"|points|times|seconds|minutes|hours|days|weeks|months|years|dollars|pounds|euros|rupees"
    r"|yen|miles|metres|meters|kilometres|kilometers|centimetres|millimetres|kilograms"
    r"|milliseconds|kilobytes|megabytes|gigabytes|terabytes|degrees|percent"
    r"|thousand|million|billion|trillion)(?![A-Za-z])"
)


def years(text: str) -> str:
    def said(match: re.Match[str]) -> str:
        value = int(match[1])
        counted = _COUNTED.match(match.string, match.end()) is not None
        if value >= 1900:
            is_year = not counted or _led_by(_SURELY_YEAR, match)
        else:
            is_year = not counted and _led_by(_LEADS_YEAR, match)
        return year(value) if is_year else match[0]

    return _FOUR_DIGITS.sub(said, text)
