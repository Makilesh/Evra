"""The web plan (A22), spec §5. One schema-constrained JSON call says which lookups a General
question needs. The form comes from any local model, so `checked` is the trust boundary: it never
raises, treats anything malformed as absent, keeps a link only if the owner typed it, and keeps a
currency pair only if both are 3-letter codes. Logs carry counts and seconds, never text."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import structlog

from evra.assistant.compose import Turn, long_date, newest_turns
from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import ChatMessage, ChatResult, LlmProvider
from evra.notes.context import as_data

log = structlog.get_logger(__name__)

PLAN_OUTPUT_TOKENS = 400
TURNS_TOKENS = 1500  # of the conversation, the newest
MAX_WIKIPEDIA = 2
MAX_PAGES = 3
MAX_DAYS = 7
_LINK_END = r"(?=$|[\s)\]}>\"',.;!?])"

_STRINGS = {"type": "array", "items": {"type": "string"}}
PLAN_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "question": {"type": "string"},  # first, since the searches are made from it
        "wikipedia": {**_STRINGS, "maxItems": MAX_WIKIPEDIA},
        "news": {"type": "string"},
        "weather": {
            "type": "object",
            "properties": {"place": {"type": "string"}, "days": {"type": "integer"}},
            "required": ["place", "days"],
        },
        "rates": {
            "type": "object",
            "properties": {"from": {"type": "string"}, "to": {"type": "string"}},
            "required": ["from", "to"],
        },
        "pages": {**_STRINGS, "maxItems": MAX_PAGES},
    },
    "required": ["question", "wikipedia", "news", "weather", "rates", "pages"],
}


@dataclass(frozen=True)
class WebPlan:
    wikipedia: tuple[str, ...] = ()
    news: str = ""
    weather_place: str = ""
    weather_days: int = 0
    rates: tuple[str, str] | None = None
    pages: tuple[str, ...] = ()
    question: str = ""  # the owner's, written out in full; never looked up itself

    @property
    def count(self) -> int:
        """How many lookups the plan runs."""
        return (
            len(self.wikipedia)
            + bool(self.news)
            + bool(self.weather_place)
            + (self.rates is not None)
            + len(self.pages)
        )

    @property
    def empty(self) -> bool:
        return self.count == 0


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _strings(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [s for s in (_text(v) for v in value) if s]


def _mapping(value: Any) -> Mapping[str, Any]:
    return value if isinstance(value, Mapping) else {}


def _code(value: Any) -> str | None:
    code = _text(value).upper()
    return code if len(code) == 3 and code.isascii() and code.isalpha() else None


def _days(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return 0
    try:
        return int(value)
    except (ValueError, OverflowError):  # nan, inf
        return 0


def _typed(link: str, question: str) -> bool:
    """The link is in the question whole, not just the front of a longer one."""
    return re.search(re.escape(link) + _LINK_END, question) is not None


def checked(raw: Mapping[str, Any], question: str) -> WebPlan:
    """The model's form as a plan code can trust. Never raises."""
    try:
        weather = _mapping(raw.get("weather"))
        place = _text(weather.get("place"))
        days = min(max(_days(weather.get("days")), 1), MAX_DAYS) if place else 0
        pair = _mapping(raw.get("rates"))
        source, target = _code(pair.get("from")), _code(pair.get("to"))
        links: list[str] = []
        for link in _strings(raw.get("pages")):
            if (
                link.startswith(("http://", "https://"))
                and link not in links
                and _typed(link, question)
            ):
                links.append(link)
        return WebPlan(
            wikipedia=tuple(_strings(raw.get("wikipedia"))[:MAX_WIKIPEDIA]),
            news=_text(raw.get("news")),
            weather_place=place,
            weather_days=days,
            rates=(source, target) if source and target else None,
            pages=tuple(links[:MAX_PAGES]),
            question=_text(raw.get("question")),
        )
    except Exception:  # a hostile Mapping must still give an empty plan
        log.warning("web_plan_unreadable")
        return WebPlan()


def _asked(
    question: str, turns: Sequence[Turn], searched: Sequence[str], found: Sequence[str]
) -> str:
    """A22's last message: the newest of the conversation, the question, and the search before."""
    parts: list[str] = []
    if turns:
        told = (
            f"Owner: {as_data(turn.question)}\n{APP_NAME}: {as_data(turn.answer)}"
            for turn in newest_turns(turns, TURNS_TOKENS, step=1)
        )
        parts.append("<conversation>\n" + "\n".join(told) + "\n</conversation>\n\nThe question:")
    parts.append(question)
    if searched:
        before = [f"Searched for: {as_data('; '.join(searched))}"]
        before.append(f"Found: {as_data('; '.join(found)) or 'nothing'}")
        parts.append("<searched>\n" + "\n".join(before) + "\n</searched>")
    return "\n".join(parts)


def plan_web(
    provider: LlmProvider,
    *,
    model: str,
    question: str,
    now: datetime,
    cancel: Cancel,
    turns: Sequence[Turn] = (),
    links: Sequence[str] = (),
    searched: Sequence[str] = (),
    found: Sequence[str] = (),
) -> tuple[WebPlan, ChatResult]:
    """A22 → a checked plan, and the call's result (for its token counts). A reply that is not a
    JSON object gives an empty plan. `turns` is the conversation before the question, `links` the
    owner's own earlier messages, whose links count as typed, and `searched` and `found` what an
    earlier search asked for and the titles it gave, when they did not hold the answer."""
    system = load_part("a22_web_plan").render(today=long_date(now.date()))
    result = provider.chat_json(
        model,
        [
            ChatMessage("system", system),
            ChatMessage("user", _asked(question, turns, searched, found)),
        ],
        PLAN_SCHEMA,
        max_output_tokens=PLAN_OUTPUT_TOKENS,
        cancel=cancel,
    )
    try:
        data = json.loads(result.content)
    except (ValueError, RecursionError):  # not JSON, or nested too deep
        data = None
    plan = checked(data, "\n".join([*links, question])) if isinstance(data, Mapping) else WebPlan()
    log.info("web_planned", lookups=plan.count, seconds=round(result.seconds, 2))
    return plan, result
