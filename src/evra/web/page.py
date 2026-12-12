"""A page's main text: the article or main block, without navigation and scripts."""

from __future__ import annotations

import re

from lxml import html as lxml_html

_DROP = "script style noscript nav header footer aside form svg iframe button template"
_BLOCKS = {"p", "h1", "h2", "h3", "h4", "li", "pre", "blockquote", "td"}
_MIN_WORDS = 4
_SPACE = re.compile(r"\s+")
_MARK = re.compile(r"\[\d{1,3}\]")  # footnote marks like [2] clash with Evra's own numbers


def _clean(text: str) -> str:
    return _SPACE.sub(" ", _MARK.sub("", text)).strip()


def _capped(text: str, max_words: int) -> str:
    return " ".join(text.split()[:max_words])


def page_text(body: bytes, content_type: str, *, max_words: int = 1500) -> tuple[str, str]:
    """(title, text) of a page. Plain text passes through; HTML keeps its main blocks."""
    kind = content_type.split(";", 1)[0].strip().lower()
    if kind == "text/plain":
        return "", _capped(_clean(body.decode("utf-8", errors="replace")), max_words)
    try:
        return _html_text(body, max_words)
    except Exception:  # lxml raises several types on odd input; a page never breaks the answer
        return "", ""


def _html_text(body: bytes, max_words: int) -> tuple[str, str]:
    root = lxml_html.fromstring(body)
    title = _clean(root.findtext(".//title") or "")
    h1 = root.find(".//h1")
    if not title and h1 is not None:
        title = _clean(h1.text_content())
    for element in list(root.iter(*_DROP.split())):
        if element is not root:  # a root has no parent to drop it from
            element.drop_tree()
    scope = root
    for xpath in ("//article", "//main", "//*[@role='main']", "//body"):
        found = root.xpath(xpath)
        if found:
            scope = found[0]
            break
    blocks: list[str] = []
    for element in scope.iter(*_BLOCKS):
        if any(a.tag in _BLOCKS for a in element.iterancestors() if a is not scope):
            continue  # its text is part of an enclosing block
        text = _clean(element.text_content())
        if len(text.split()) >= _MIN_WORDS:
            blocks.append(text)
    return title, _capped(" ".join(blocks), max_words)
