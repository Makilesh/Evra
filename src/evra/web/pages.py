"""A link the owner pasted: fetch it through the guarded layer and keep its main text."""

from __future__ import annotations

from urllib.parse import urlsplit

from evra.web.found import Found
from evra.web.http import WebHttp
from evra.web.page import page_text


def read(http: WebHttp, url: str) -> list[Found]:
    reply = http.get_page(url)
    title, text = page_text(reply.body, reply.content_type)
    if not text:
        return []
    site = urlsplit(url).hostname or ""
    return [Found("page", title or site, url, site, text)]
