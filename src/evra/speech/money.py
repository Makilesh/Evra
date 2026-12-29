"""Steps for amounts: money, and numbers with a scale or a unit."""

from __future__ import annotations

import re

from evra.speech.number_words import AMOUNT, apart, number, whole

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
_PER |= {"kg": "a kilogram", "km": "a kilometre"}

_SCALE = (
    rf"(?: ?(?:{_SCALE_WORDS}s?|{'|'.join(_SPACED)})|[{''.join(_SHORT)}{''.join(_MONEY_ONLY)}])"
    r"(?![A-Za-z])"
)
_MONEY = re.compile(
    rf"({CURRENCY}) ?(-)? ?({AMOUNT})({_SCALE})?"
    rf"(?:(?:-| ?\N{{EN DASH}} ?)(?:{CURRENCY})? ?({AMOUNT})({_SCALE})?)?"
    rf"(?: ?/ ?({'|'.join(_PER)})(?![A-Za-z]))?(\+(?![+\d]))?"
)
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
        if per:
            said += f" {_PER[per]}"
        sign = ("more than " if plus else "") + ("minus " if minus else "")
        return apart(match, sign + said)

    def after(match: re.Match[str]) -> str:
        return apart(match, _amount(match[2], match[1]))

    text = _EURO_COMMA.sub(lambda m: f"{m[1] or m[3]}.{m[2] or m[4]}", text)
    return _MONEY_AFTER.sub(after, _MONEY.sub(before, text))


# Units written short, one and many. A space may stand before all but "h" and "s".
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
_MEASURE = re.compile(
    rf"(?<![A-Za-z\d.])(?<!\d,)({AMOUNT})"
    r"(?: ?(km/h|km|kg|cm|mm|ms|min|m|KB|MB|GB|TB)|(h|s)"
    rf"|([{''.join(_SHORT)}])| ?({'|'.join(_SPACED)}))(?![A-Za-z])"
)


def measures(text: str) -> str:
    """ "5kg" and "10k": the unit or scale in full, the digits left for the numbers step."""

    def measure(match: re.Match[str]) -> str:
        amount, spaced_unit, close_unit, short, spaced_scale = match.groups()
        unit = spaced_unit or close_unit
        if unit:
            return apart(match, f"{amount} {_UNITS[unit][amount != '1']}")
        return apart(match, f"{amount}{_scale(short or spaced_scale)}")

    return _MEASURE.sub(measure, text)
