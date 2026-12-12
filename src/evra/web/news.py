"""Wikipedia's Current events portal: recent day pages, items that match the keywords."""

from __future__ import annotations

import re
from datetime import date, timedelta

from lxml import html as lxml_html

from evra.web.found import Found, as_dict, as_str
from evra.web.http import WebError, WebHttp

API = "https://en.wikipedia.org/w/api.php"
SITE = "en.wikipedia.org"
MONTHS = (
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
)
_MAX_ITEMS = 15
_MIN_ITEM_WORDS = 6
_WORD = re.compile(r"[^\W\d_]{3,}")
_SPACE = re.compile(r"\s+")


def _words(text: str) -> set[str]:
    return set(_WORD.findall(text.lower()))


def look_up(http: WebHttp, keywords: str, today: date, *, days: int = 7) -> list[Found]:
    headlines = keywords.strip().lower() == "headlines"  # no topic: the newest items
    wanted = _words(keywords)
    found: list[Found] = []
    last_error: WebError | None = None
    reached = 0
    for back in range(days):
        day = today - timedelta(days=back)
        name = f"{day.year} {MONTHS[day.month - 1]} {day.day}"
        page = f"Portal:Current events/{name}"
        try:
            reply = as_dict(
                http.get_json(
                    API,
                    {
                        "action": "parse",
                        "prop": "text",
                        "page": page,
                        "format": "json",
                        "formatversion": 2,
                    },
                )
            )
            body = as_str(as_dict(reply.get("parse")).get("text"))
            items = _items(body)
        except WebError as err:
            last_error = err
            continue
        reached += 1
        url = "https://en.wikipedia.org/wiki/" + page.replace(" ", "_")
        for item in items:
            if headlines or wanted & _words(item):
                found.append(
                    Found("news", f"Current events, {name}", url, SITE, item, day.isoformat())
                )
                if len(found) >= _MAX_ITEMS:
                    return found
    if reached == 0 and last_error is not None:
        raise last_error
    return found


def _items(body: str) -> list[str]:
    try:
        root = lxml_html.fromstring(body)
    except Exception as err:  # lxml raises several types (empty document, parser errors)
        raise WebError("bad_reply") from err
    items: list[str] = []
    for li in root.iter("li"):
        nested = li.xpath("./ul|./ol")
        if nested:  # the parent's own sentence comes before its first sub-list
            parts = [li.text or ""]
            for child in li:
                if child in nested:
                    break
                parts.append(child.text_content() + (child.tail or ""))
            text = _SPACE.sub(" ", "".join(parts)).strip()
        else:
            text = _SPACE.sub(" ", li.text_content()).strip()
        if len(text.split()) >= _MIN_ITEM_WORDS:
            items.append(text)
    return items
