"""What a web source hands back: one `Found` per page, forecast or rate, plus shape guards."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Literal

from evra.web.http import WebError

Tool = Literal["wikipedia", "news", "weather", "rates", "page"]


@dataclass(frozen=True)
class Found:
    tool: Tool
    title: str
    url: str
    site: str
    text: str
    date: str = ""


def as_dict(value: Any) -> dict[str, Any]:
    """`value` when it is a dict; otherwise the reply is not what the service promised."""
    if not isinstance(value, dict):
        raise WebError("bad_reply")
    return value


def as_list(value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise WebError("bad_reply")
    return value


def as_str(value: Any) -> str:
    if not isinstance(value, str):
        raise WebError("bad_reply")
    return value


def as_number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise WebError("bad_reply")
    try:
        number = float(value)  # a 400-digit integer overflows
    except OverflowError as err:
        raise WebError("bad_reply") from err
    if not math.isfinite(number):  # json.loads accepts NaN and Infinity
        raise WebError("bad_reply")
    return number


def cap_words(text: str, max_words: int) -> str:
    return " ".join(text.split()[:max_words])
