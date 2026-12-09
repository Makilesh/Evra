"""Wikipedia through the MediaWiki API: the top hit in full, the next two as intros."""

from __future__ import annotations

from evra.web.found import Found, as_dict, as_list, as_str, cap_words
from evra.web.http import WebHttp

API = "https://en.wikipedia.org/w/api.php"
SITE = "en.wikipedia.org"
_MAX_WORDS = 1500


def look_up(http: WebHttp, query: str) -> list[Found]:
    reply = as_dict(
        http.get_json(
            API,
            {
                "action": "query",
                "list": "search",
                "srsearch": query,
                "srlimit": 3,
                "format": "json",
                "formatversion": 2,
            },
        )
    )
    hits = as_list(as_dict(reply.get("query")).get("search"))
    titles = [as_str(as_dict(hit).get("title")) for hit in hits]
    if not titles:
        return []
    found = _extracts(http, titles[:1], intro=False)
    if len(titles) > 1:
        found += _extracts(http, titles[1:], intro=True)
    ranked = {title: i for i, title in enumerate(titles)}
    return sorted(found, key=lambda f: ranked.get(f.title, len(ranked)))


def _extracts(http: WebHttp, titles: list[str], *, intro: bool) -> list[Found]:
    params: dict[str, str | int] = {
        "action": "query",
        "prop": "extracts|info",
        "inprop": "url",
        "explaintext": 1,
        "titles": "|".join(titles),
        "format": "json",
        "formatversion": 2,
    }
    if intro:
        params["exintro"] = 1
    reply = as_dict(http.get_json(API, params))
    pages = as_list(as_dict(reply.get("query")).get("pages"))
    out: list[Found] = []
    for raw in pages:
        page = as_dict(raw)
        text = cap_words(as_str(page.get("extract", "")), _MAX_WORDS)
        if not text:
            continue  # a missing page has no extract
        out.append(
            Found("wikipedia", as_str(page.get("title")), as_str(page.get("fullurl")), SITE, text)
        )
    return out
