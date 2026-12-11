"""Frankfurter: European Central Bank reference exchange rates. No key."""

from __future__ import annotations

import math
import re

from evra.web.found import Found, as_dict, as_number, as_str
from evra.web.http import WebHttp

LATEST = "https://api.frankfurter.dev/v1/latest"
_CODE = re.compile(r"[A-Z]{3}")


def _plain(rate: float) -> str:
    """No exponent, trailing zeros trimmed: four decimals from 1 up; below 1, four significant
    figures, so a tiny rate never prints as 0."""
    if rate >= 1 or rate <= 0:
        return f"{rate:.4f}".rstrip("0").rstrip(".")
    places = 3 - math.floor(math.log10(rate))
    return f"{rate:.{places}f}".rstrip("0").rstrip(".")


def look_up(http: WebHttp, base: str, to: str) -> list[Found]:
    base, to = base.strip().upper(), to.strip().upper()
    if not _CODE.fullmatch(base) or not _CODE.fullmatch(to):
        return []
    reply = as_dict(http.get_json(LATEST, {"base": base, "symbols": to}))
    day = as_str(reply.get("date"))
    rate = as_number(as_dict(reply.get("rates")).get(to))
    text = f"1 {base} = {_plain(rate)} {to} (European Central Bank reference rate, {day})"
    return [
        Found("rates", f"{base} to {to}", "https://frankfurter.dev/", "frankfurter.dev", text, day)
    ]
