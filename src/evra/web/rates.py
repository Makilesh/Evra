"""Frankfurter: European Central Bank reference exchange rates. No key."""

from __future__ import annotations

import re

from evra.web.found import Found, as_dict, as_number, as_str
from evra.web.http import WebHttp

LATEST = "https://api.frankfurter.dev/v1/latest"
_CODE = re.compile(r"[A-Z]{3}")


def _plain(rate: float) -> str:
    """Up to four decimals, no exponent, trailing zeros trimmed."""
    return f"{rate:.4f}".rstrip("0").rstrip(".")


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
