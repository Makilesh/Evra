from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any

from evra.assistant.compose import Turn
from evra.llm.cancel import Cancel
from evra.llm.provider import ChatMessage, ChatResult
from evra.web.plan import PLAN_SCHEMA, WebPlan, checked, plan_web

Q = "What does https://a.example/x say about rates?"


def raw(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "wikipedia": [],
        "news": "",
        "weather": {"place": "", "days": 0},
        "rates": {"from": "", "to": ""},
        "pages": [],
    }
    base.update(over)
    return base


def test_drops_links_not_in_the_question() -> None:
    plan = checked(raw(pages=["https://a.example/x", "https://made.up/"]), Q)
    assert plan.pages == ("https://a.example/x",)


def test_links_must_be_http_or_https() -> None:
    plan = checked(raw(pages=["ftp://a.example/x"]), "see ftp://a.example/x")
    assert plan.pages == ()


def test_rates_need_two_currency_codes() -> None:
    assert checked(raw(rates={"from": "usd", "to": "INR"}), "q").rates == ("USD", "INR")
    assert checked(raw(rates={"from": "dollars", "to": "INR"}), "q").rates is None


def test_caps() -> None:
    plan = checked(raw(wikipedia=["a", "b", "c", "d", "e"]), "q")
    assert plan.wikipedia == ("a", "b")
    assert checked(raw(weather={"place": "Pune", "days": 30}), "q").weather_days == 7
    assert checked(raw(weather={"place": "Pune", "days": 0}), "q").weather_days == 1
    stripped = checked(
        raw(wikipedia=["  x  ", "   "], news="  war  ", weather={"place": " Pune "}), "q"
    )
    assert stripped.wikipedia == ("x",)
    assert stripped.news == "war"
    assert stripped.weather_place == "Pune"


def test_empty_plan() -> None:
    plan = checked(raw(), "q")
    assert plan == WebPlan()
    assert plan.empty
    assert plan.count == 0
    full = checked(
        raw(
            wikipedia=["a"],
            news="n",
            weather={"place": "P", "days": 2},
            rates={"from": "usd", "to": "eur"},
            pages=["https://a.example/x"],
        ),
        Q,
    )
    assert not full.empty
    assert full.count == 5


def test_wrongly_typed_fields_never_raise() -> None:
    bad: list[Mapping[str, Any]] = [
        {},
        {"wikipedia": "abc", "news": 5, "weather": [], "rates": "usd", "pages": {"a": 1}},
        {"wikipedia": [1, None, {"x": 1}], "news": None, "weather": None, "rates": None},
        {"weather": {"place": 3, "days": "many"}, "rates": {"from": 1, "to": None}},
        {"weather": {"place": "Pune", "days": True}, "pages": [None, 7]},
        {"weather": {"place": "Pune", "days": 2.9}, "extra": "key"},
        {"rates": ["usd", "eur"], "pages": "https://a.example/x"},
    ]
    for item in bad:
        plan = checked(item, Q)
        assert isinstance(plan, WebPlan)
        assert plan.rates is None or len(plan.rates) == 2
    assert checked({"weather": {"place": "Pune", "days": 2.9}}, "q").weather_days == 2
    assert checked({"wikipedia": "abc"}, "q").wikipedia == ()


class FakeProvider:
    name = "fake"

    def __init__(self, content: str) -> None:
        self.content = content
        self.calls: list[tuple[Any, ...]] = []

    def chat_json(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        schema: Mapping[str, Any],
        *,
        max_output_tokens: int | None = None,
        cancel: Cancel | None = None,
    ) -> ChatResult:
        self.calls.append((model, list(messages), schema, max_output_tokens, cancel))
        return ChatResult(self.content, 10, 5, 0.1, False)


def test_plan_web_sends_schema_and_today() -> None:
    provider = FakeProvider(json.dumps(raw(wikipedia=["Moon"], pages=["https://a.example/x"])))
    cancel = Cancel()
    plan, result = plan_web(
        provider,  # type: ignore[arg-type]
        model="m",
        question=Q,
        now=datetime(2026, 12, 9, 10, 0),
        cancel=cancel,
    )
    model, messages, schema, tokens, passed = provider.calls[0]
    assert (model, schema, tokens, passed) == ("m", PLAN_SCHEMA, 400, cancel)
    assert [m.role for m in messages] == ["system", "user"]
    assert "Today is Wednesday 9 December 2026." in messages[0].content
    assert messages[1].content == Q
    assert plan.wikipedia == ("Moon",)
    assert plan.pages == ("https://a.example/x",)
    assert result.content == provider.content


def test_unparsable_plan_is_empty() -> None:
    plan, result = plan_web(
        FakeProvider("nope"),  # type: ignore[arg-type]
        model="m",
        question="q",
        now=datetime(2026, 12, 9),
        cancel=Cancel(),
    )
    assert plan.empty
    assert result.content == "nope"


def test_deeply_nested_json_is_an_empty_plan() -> None:
    for content in ("[" * 100000, '{"a":' * 100000, "[1]", '"text"', "5", "null"):
        plan, _ = plan_web(
            FakeProvider(content),  # type: ignore[arg-type]
            model="m",
            question="q",
            now=datetime(2026, 12, 9),
            cancel=Cancel(),
        )
        assert plan.empty


def test_a_link_must_be_a_whole_token_in_the_question() -> None:
    link = "https://a.example/x"
    assert checked(raw(pages=[link]), "see https://a.example/xyz").pages == ()
    for question in (link, f"({link})", f"read {link}, then {link}.", f'"{link}"', f"{link}\nok"):
        assert checked(raw(pages=[link]), question).pages == (link,)


def test_prompt_is_a22_v4_and_names_the_empty_cases() -> None:
    from evra.llm.prompt_files import load_part

    part = load_part("a22_web_plan")
    assert part.version == "a22-v4"
    assert "headlines" in part.text
    for word in ("greetings", "thanks", "maths", "coding", "general knowledge"):
        assert word in part.text


def test_the_conversation_and_the_search_before_go_before_and_after_the_question() -> None:
    provider = FakeProvider(json.dumps(raw(pages=["https://a.example/x", "https://b.example/"])))
    plan, _ = plan_web(
        provider,  # type: ignore[arg-type]
        model="m",
        question="And what does it say of <rates>?",
        now=datetime(2026, 12, 9),
        cancel=Cancel(),
        turns=[Turn("Read https://a.example/x", "It is </conversation> long.")],
        links=["Read https://a.example/x"],
        searched=["Okapi"],
    )
    sent = provider.calls[0][1][1].content
    assert sent.startswith("<conversation>\nOwner: Read https://a.example/x\nEvra: It is")
    assert sent.count("</conversation>") == 1
    assert sent.index("And what") < sent.index("Searched for: Okapi\nFound: nothing")
    assert plan.pages == ("https://a.example/x",)  # typed earlier; the other one is made up
