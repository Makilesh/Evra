"""Steps for amounts: money, and numbers with a scale or a unit."""

from __future__ import annotations

import re

from evra.speech.number_words import AMOUNT, SECONDS_NOUNS, apart, number, whole

# A scale written short. Money takes all of them; a bare number only those that cannot be a unit
# or a name: "5m" is metres and "5B" a gate.
_SHORT = {"k": "thousand", "K": "thousand", "M": "million"}
_SPACED = {"mn": "million", "Mn": "million", "MN": "million"}
_SPACED |= {"bn": "billion", "Bn": "billion", "BN": "billion"}
_SPACED |= {"tn": "trillion", "Tn": "trillion", "TN": "trillion"}
_MONEY_ONLY = {"m": "million", "b": "billion", "B": "billion"}
_SCALES = _SHORT | _SPACED | _MONEY_ONLY
_SCALE_WORDS = r"(?i:thousand|million|billion|trillion|lakh|crore)"

_CURRENCIES = {
    "$": ("dollar", "dollars"),
    "US$": ("US dollar", "US dollars"),
    "CA$": ("Canadian dollar", "Canadian dollars"),
    "A$": ("Australian dollar", "Australian dollars"),
    "\N{POUND SIGN}": ("pound", "pounds"),
    "\N{EURO SIGN}": ("euro", "euros"),
    "\N{INDIAN RUPEE SIGN}": ("rupee", "rupees"),
    "\N{YEN SIGN}": ("yen", "yen"),
}
_COINS = {
    "$": ("cent", "cents"),
    "US$": ("cent", "cents"),
    "CA$": ("cent", "cents"),
    "A$": ("cent", "cents"),
    "\N{EURO SIGN}": ("cent", "cents"),
    "\N{POUND SIGN}": ("penny", "pence"),
}
CURRENCY = r"(?:(?<![A-Za-z])(?:US|CA|A)\$|[$£€₹¥])"
_PER = {"mo": "a month", "month": "a month", "yr": "a year", "year": "a year"}
_PER |= {"week": "a week", "day": "a day", "hr": "an hour", "hour": "an hour"}
_PER |= {"user": "a user", "seat": "a seat", "person": "a person", "unit": "a unit"}
_PER |= {"kg": "a kilogram", "km": "a kilometre", "KB": "a kilobyte", "MB": "a megabyte"}
_PER |= {"GB": "a gigabyte", "TB": "a terabyte"}

_SCALE = (
    rf"(?: ?(?:{_SCALE_WORDS}s?|{'|'.join(_SPACED)})(?![A-Za-z])"
    rf"| ?[{''.join(_SHORT)}m](?![A-Za-z\d])|[bB](?![A-Za-z]))"
)
_MONEY = re.compile(
    rf"({CURRENCY}) ?(-)? ?({AMOUNT})({_SCALE})?"
    rf"(?: ?[-\N{{EN DASH}}] ?(?:{CURRENCY})? ?({AMOUNT})({_SCALE})?)?"
    rf"(?: ?/ ?({'|'.join(_PER)})(?![A-Za-z]))?(\+(?![+\d]))?"
)
_WORD = re.compile(r" ([A-Za-z]+)")
_MONEY_AFTER = re.compile(rf"(?<![\d,.])({AMOUNT}) ?([$£€₹¥])(?! ?[\d.])")
# "1,50 €": only beside a euro sign is the comma a decimal point
_EURO_COMMA = re.compile(r"(?<![\d,.])(\d+),(\d\d)(?= ?€)|(?<=€)(\d+),(\d\d)(?![\d,])")


def _scale(written: str | None) -> str:
    if not written:
        return ""
    written = written.strip()
    return " " + _SCALES.get(written, written.lower().removesuffix("s"))


def _amount(currency: str, amount: str) -> str:
    """One amount and its unit: "five pounds fifty"."""
    one, many = _CURRENCIES[currency]
    units, _, cents = amount.partition(".")
    units = units or "0"
    if len(cents) not in (0, 2) or (cents and currency not in _COINS):
        return f"{number(amount)} {many}"
    unit = one if units == "1" else many
    if cents in ("", "00"):
        return f"{whole(units)} {unit}"
    small = int(cents)
    if units == "0":
        return f"{whole(str(small))} {_COINS[currency][small != 1]}"
    tail = f"oh {whole(str(small))}" if small < 10 else whole(str(small))
    return f"{whole(units)} {unit} {tail}"


def money(text: str) -> str:
    """The unit follows the amount, and a range names it once."""

    def before(match: re.Match[str]) -> str:
        currency, minus, amount, scale, upper, upper_scale, per, plus = match.groups()
        many = _CURRENCIES[currency][1]
        if upper:
            said = f"{number(amount)}{_scale(scale)} to {number(upper)}{_scale(upper_scale)} {many}"
        elif scale:
            said = f"{number(amount)}{_scale(scale)} {many}"
        else:
            said = _amount(currency, amount)
        # "$1 billion dollars": the currency is already written out
        written = many.split()[-1]
        word = _WORD.match(match.string, match.end())
        if word and word[1] == written:
            said = said.removesuffix(f" {written}")
        if per:
            said += f" {_PER[per]}"
        sign = ("more than " if plus else "") + ("minus " if minus else "")
        return apart(match, sign + said)

    def after(match: re.Match[str]) -> str:
        return apart(match, _amount(match[2], match[1]))

    text = _EURO_COMMA.sub(lambda m: f"{m[1] or m[3]}.{m[2] or m[4]}", text)
    return _MONEY_AFTER.sub(after, _MONEY.sub(before, text))


# Units written short, one and many.
_UNITS = {
    "km/h": ("kilometre an hour", "kilometres an hour"),
    "km": ("kilometre", "kilometres"),
    "kg": ("kilogram", "kilograms"),
    "cm": ("centimetre", "centimetres"),
    "mm": ("millimetre", "millimetres"),
    "ms": ("millisecond", "milliseconds"),
    "min": ("minute", "minutes"),
    "m": ("metre", "metres"),
    "KB": ("kilobyte", "kilobytes"),
    "MB": ("megabyte", "megabytes"),
    "GB": ("gigabyte", "gigabytes"),
    "TB": ("terabyte", "terabytes"),
    "h": ("hour", "hours"),
    "s": ("second", "seconds"),
}
_NUMBER_START = r"(?<![A-Za-z\d.])(?<!\d,)"
_MEASURE = re.compile(
    rf"{_NUMBER_START}({AMOUNT})"
    r"(?: ?(km/h|km|kg|cm|mm|ms|min|m|KB|MB|GB|TB|h|s)(?![A-Za-z])(/s(?:ec)?(?![A-Za-z]))?"
    rf"|(?:([{''.join(_SHORT)}])(?![A-Za-z\d])| ?({'|'.join(_SPACED)})(?![A-Za-z])))"
    r"(\+(?![+\d]| ?\d))?"
)
# "1h 30m" and "3m 20s": beside hours or seconds, "m" is minutes
_TWO_PARTS = re.compile(rf"{_NUMBER_START}({AMOUNT}) ?(h|min|m) ?(\d+) ?(min|m|s)(?![A-Za-z])")
_PAIRS = {("h", "m"), ("h", "min"), ("m", "s"), ("min", "s")}
_ARTICLE = re.compile(r"\b(?i:a|an|the) \Z")
_MINUTES_NOUNS = frozenset(
    [
        *SECONDS_NOUNS.split("|"),
        *["meeting", "session", "walk", "drive", "run", "slot", "chat", "talk", "demo"],
        *["interview", "standup", "nap", "commute", "ride"],
        *["sync", "workshop", "discussion", "block", "planning"],
        *["follow-up", "follow up", "one-on-one"],
    ]
)
# after "a" or "the", the unit before one of these is singular: "a two hour meeting"
_MODIFIED = _MINUTES_NOUNS | {"race"}
_NOUN = re.compile(r" ((?i:follow[- ]up|one-on-one)(?![A-Za-z])|[A-Za-z]+)")
_MILLIONS_OF = frozenset(["users", "people", "customers", "downloads", "budget"])
# "4K monitor" and "a 5K run" keep their letter
_K_NOUNS = frozenset(
    [
        *["monitor", "screen", "tv", "video", "display", "resolution", "footage", "camera"],
        *["run", "race", "walk"],
    ]
)


# Beside one of these in its sentence, a bare "5m" is minutes. `decades` ran before: an "s" that
# is still here means seconds.
_DURATION = re.compile(rf"{_NUMBER_START}{AMOUNT}(?:s|h|min|hr)(?![A-Za-z])")
_SENTENCE_END = re.compile(r"(?<=[.!?] )|(?<=[.!?][\"')] )")
_POWERS = ("squared", "cubed")


def _next_word(match: re.Match[str]) -> str:
    found = _NOUN.match(match.string, match.end())
    return found[1] if found else ""


def _modifies(match: re.Match[str]) -> bool:
    """Whether the amount stands as "a five kilometre run" does."""
    start = match.start()
    if not _ARTICLE.search(match.string[max(0, start - 5) : start]):
        return False
    word = _next_word(match).lower()
    return word in _MODIFIED or word.removesuffix("s") in _MODIFIED


def _unit(amount: str, unit: str, singular: bool) -> str:
    return f"{amount} {_UNITS[unit][not (singular or amount == '1')]}"


def measures(text: str) -> str:
    """ "5kg" and "10k": the unit or scale in full, the digits left for the numbers step."""
    return "".join(map(_measures, _SENTENCE_END.split(text)))


def _measures(sentence: str) -> str:
    timed = _DURATION.search(sentence) is not None

    def two_parts(match: re.Match[str]) -> str:
        first, unit, second, smaller = match.groups()
        if (unit, smaller) not in _PAIRS:
            return match[0]
        singular = _modifies(match)
        unit, smaller = ("min" if u == "m" else u for u in (unit, smaller))
        return apart(match, f"{_unit(first, unit, singular)} {_unit(second, smaller, singular)}")

    def measure(match: re.Match[str]) -> str:
        amount, unit, per_second, short, spaced_scale, plus = match.groups()
        word = _next_word(match)
        noun = word.lower().removesuffix("s")
        if unit == "m" and word in _MILLIONS_OF and " " not in match[0]:
            said = f"{amount} million"
        elif unit:
            before_noun = unit == "m" and (word.lower() in _MINUTES_NOUNS or noun in _MINUTES_NOUNS)
            bare = unit == "m" and " " not in match[0] and not per_second and word not in _POWERS
            minutes = before_noun or (timed and bare)
            said = _unit(amount, "min" if minutes else unit, before_noun or _modifies(match))
            if per_second:
                said += " a second"
        elif short in ("k", "K") and (word.lower() in _K_NOUNS or noun in _K_NOUNS):
            said = f"{amount} K"
        else:
            said = f"{amount}{_scale(short or spaced_scale)}"
        return apart(match, f"more than {said}" if plus else said)

    return _MEASURE.sub(measure, _TWO_PARTS.sub(two_parts, sentence))
