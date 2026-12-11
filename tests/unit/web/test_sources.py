# ruff: noqa: RUF001
from __future__ import annotations

from datetime import date
from typing import Any

import pytest

from evra.web import news, pages, rates, weather, wikipedia
from evra.web.found import Found
from evra.web.http import HttpReply, WebError, WebHttp

API = "https://en.wikipedia.org/w/api.php"


class FakeHttp(WebHttp):
    """Maps (url, frozenset(params)) to a canned reply (or an exception) and records calls."""

    def __init__(self, replies: dict[Any, Any], page: HttpReply | None = None) -> None:
        super().__init__()
        self.replies = replies
        self.page = page
        self.calls: list[tuple[str, dict[str, Any]]] = []

    def get_json(self, url: str, params: Any) -> Any:
        self.calls.append((url, dict(params)))
        reply = self.replies[(url, frozenset(dict(params).items()))]
        if isinstance(reply, Exception):
            raise reply
        return reply

    def get_page(self, url: str) -> HttpReply:
        assert self.page is not None
        return self.page


def key(url: str, **params: Any) -> tuple[str, frozenset[Any]]:
    return url, frozenset(params.items())


def test_wikipedia_top_page_full_others_intro() -> None:
    long_text = " ".join(["word"] * 2000)
    search = {"query": {"search": [{"title": "A"}, {"title": "B"}, {"title": "C"}]}}
    base = {
        "action": "query",
        "prop": "extracts|info",
        "inprop": "url",
        "explaintext": 1,
        "format": "json",
        "formatversion": 2,
    }
    top = {"query": {"pages": [{"title": "A", "extract": long_text, "fullurl": "https://w/A"}]}}
    rest = {
        "query": {
            "pages": [
                {"title": "C", "extract": "intro c", "fullurl": "https://w/C"},
                {"title": "B", "extract": "intro b", "fullurl": "https://w/B"},
            ]
        }
    }
    http = FakeHttp(
        {
            key(
                API,
                action="query",
                list="search",
                srsearch="q",
                srlimit=3,
                format="json",
                formatversion=2,
            ): search,
            key(API, **base, titles="A"): top,
            key(API, **base, titles="B|C", exintro=1): rest,
        }
    )
    found = wikipedia.look_up(http, "q")
    assert [f.title for f in found] == ["A", "B", "C"]
    assert all(f.tool == "wikipedia" and f.site == "en.wikipedia.org" for f in found)
    assert found[0].url == "https://w/A"
    assert len(found[0].text.split()) == 1500
    assert len(http.calls) == 3
    assert "exintro" not in http.calls[1][1] and http.calls[2][1]["exintro"] == 1


def test_wikipedia_no_hits_and_wrong_shape() -> None:
    empty = {"query": {"search": []}}
    params = {
        "action": "query",
        "list": "search",
        "srsearch": "q",
        "srlimit": 3,
        "format": "json",
        "formatversion": 2,
    }
    assert wikipedia.look_up(FakeHttp({key(API, **params): empty}), "q") == []
    for bad in ([], {"query": []}, {"query": {"search": [{"nope": 1}]}}, {"query": {"search": 3}}):
        with pytest.raises(WebError) as info:
            wikipedia.look_up(FakeHttp({key(API, **params): bad}), "q")
        assert info.value.code == "bad_reply"


def _day(name: str) -> tuple[str, frozenset[Any]]:
    return key(
        API,
        action="parse",
        prop="text",
        page=f"Portal:Current events/{name}",
        format="json",
        formatversion=2,
    )


def _parse(html: str) -> dict[str, Any]:
    return {"parse": {"text": html}}


def test_news_keeps_matching_items_newest_first() -> None:
    today = date(2026, 12, 8)
    names = [f"2026 December {d}" for d in range(8, 1, -1)]
    replies: dict[Any, Any] = {_day(n): _parse("<ul></ul>") for n in names}
    replies[_day(names[0])] = _parse(
        "<ul><li>Politics<ul>"
        "<li>The central bank raised interest rates by a quarter point today.</li>"
        "<li>Rain flooded several towns along the river on Monday morning.</li>"
        "<li>Rates up</li></ul></li></ul>"
    )
    replies[_day(names[2])] = _parse(
        "<ul><li>Another bank announced new interest policy for the coming year.</li></ul>"
    )
    found = news.look_up(FakeHttp(replies), "Bank interest rates", today)
    assert [f.date for f in found] == ["2026-12-08", "2026-12-06"]
    assert found[0].url == "https://en.wikipedia.org/wiki/Portal:Current_events/2026_December_8"
    assert found[0].tool == "news" and found[0].site == "en.wikipedia.org"
    assert "central bank" in found[0].text


def test_news_headlines_skips_the_word_filter() -> None:
    today = date(2026, 12, 8)
    names = [f"2026 December {d}" for d in range(8, 1, -1)]
    replies: dict[Any, Any] = {_day(n): _parse("<ul></ul>") for n in names}
    replies[_day(names[0])] = _parse(
        "<ul><li>Rain flooded several towns along the river on Monday morning.</li></ul>"
    )
    replies[_day(names[1])] = _parse(
        "<ul><li>The central bank raised interest rates by a quarter point.</li></ul>"
    )
    found = news.look_up(FakeHttp(replies), "  Headlines ", today)
    assert [f.date for f in found] == ["2026-12-08", "2026-12-07"]
    only = news.look_up(FakeHttp(replies), "central bank", today)
    assert [f.date for f in only] == ["2026-12-07"]


def test_news_caps_at_fifteen_and_survives_failed_days() -> None:
    today = date(2026, 12, 8)
    items = "".join(
        f"<li>The storm number {i} hit the coast hard overnight.</li>" for i in range(20)
    )
    replies: dict[Any, Any] = {_day("2026 December 8"): WebError("http")}
    replies[_day("2026 December 7")] = _parse(f"<ul>{items}</ul>")
    found = news.look_up(FakeHttp(replies), "storm", today)
    assert len(found) == 15 and found[0].date == "2026-12-07"


def test_news_all_days_failing_raises_and_bad_shape() -> None:
    today = date(2026, 12, 8)
    names = [f"2026 December {d}" for d in range(8, 1, -1)]
    with pytest.raises(WebError) as info:
        news.look_up(FakeHttp({_day(n): WebError("timeout") for n in names}), "storm", today)
    assert info.value.code == "timeout"
    with pytest.raises(WebError) as info:
        news.look_up(FakeHttp({_day(n): [] for n in names}), "storm", today)
    assert info.value.code == "bad_reply"


GEO = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"


def test_weather_geocodes_then_forecasts() -> None:
    geo = {
        "results": [{"name": "Chennai", "country": "India", "latitude": 13.08, "longitude": 80.27}]
    }
    forecast = {
        "current": {"temperature_2m": 27.2, "weather_code": 2, "wind_speed_10m": 11.0},
        "daily": {
            "time": ["2026-12-09", "2026-12-10"],
            "temperature_2m_max": [29.1, 30.0],
            "temperature_2m_min": [24.2, 25.0],
            "precipitation_probability_max": [40, 10],
            "weather_code": [61, 0],
        },
    }
    http = FakeHttp(
        {
            key(GEO, name="Chennai", count=1): geo,
            key(
                FORECAST,
                latitude="13.08",
                longitude="80.27",
                daily="temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code",
                current="temperature_2m,weather_code,wind_speed_10m",
                timezone="auto",
                forecast_days=7,
            ): forecast,
        }
    )
    [found] = weather.look_up(http, "Chennai", 99)
    assert found.title == "Weather for Chennai, India"
    assert found.site == "open-meteo.com" and found.url == "https://open-meteo.com/"
    assert "2026-12-09: 24\u201329 °C, rain chance 40%, rain" in found.text
    assert "2026-12-10: 25\u201330 °C, rain chance 10%, clear" in found.text
    assert "Now: 27 °C, partly cloudy" in found.text


def test_weather_unknown_place_and_wrong_shape() -> None:
    for empty in ({}, {"results": []}):
        assert weather.look_up(FakeHttp({key(GEO, name="x", count=1): empty}), "x", 3) == []
    for bad in ([], {"results": [1]}, {"results": {}}, {"results": [{"name": "X"}]}):
        with pytest.raises(WebError) as info:
            weather.look_up(FakeHttp({key(GEO, name="x", count=1): bad}), "x", 3)
        assert info.value.code == "bad_reply"


def _forecast_http(forecast: Any) -> FakeHttp:
    geo = {"results": [{"name": "X", "latitude": 1.0, "longitude": 2.0}]}
    return FakeHttp(
        {
            key(GEO, name="x", count=1): geo,
            key(
                FORECAST,
                latitude="1.0",
                longitude="2.0",
                daily="temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max,weather_code",
                current="temperature_2m,weather_code,wind_speed_10m",
                timezone="auto",
                forecast_days=1,
            ): forecast,
        }
    )


def _daily_block(**columns: list[Any]) -> dict[str, Any]:
    base: dict[str, list[Any]] = {
        "time": ["2026-12-09"],
        "temperature_2m_min": [24.2],
        "temperature_2m_max": [29.1],
        "precipitation_probability_max": [40],
        "weather_code": [61],
    }
    base.update(columns)
    return {"daily": base}


def test_weather_ragged_forecast_is_a_bad_reply() -> None:
    forecast = _daily_block(weather_code=[61, 0])  # every column present, one is longer
    with pytest.raises(WebError) as info:
        weather.look_up(_forecast_http(forecast), "x", 0)
    assert info.value.code == "bad_reply"


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf"), 10**400])
def test_non_finite_numbers_are_a_bad_reply(bad: Any) -> None:
    for forecast in (
        _daily_block(temperature_2m_max=[bad]),
        _daily_block(weather_code=[bad]),
        {**_daily_block(), "current": {"temperature_2m": bad, "weather_code": 1}},
    ):
        with pytest.raises(WebError) as info:
            weather.look_up(_forecast_http(forecast), "x", 1)
        assert info.value.code == "bad_reply"
    with pytest.raises(WebError) as info:
        rates.look_up(
            FakeHttp(
                {key(LATEST, base="USD", symbols="INR"): {"date": "d", "rates": {"INR": bad}}}
            ),
            "USD",
            "INR",
        )
    assert info.value.code == "bad_reply"


def test_weather_nulls_drop_only_the_missing_part() -> None:
    forecast = {
        **_daily_block(precipitation_probability_max=[None]),
        "current": {"temperature_2m": None, "weather_code": None, "wind_speed_10m": 9.0},
    }
    [found] = weather.look_up(_forecast_http(forecast), "x", 1)
    assert found.text.splitlines() == ["Now: wind 9 km/h", "2026-12-09: 24–29 °C, rain"]
    no_code = _daily_block(weather_code=[None])
    [found] = weather.look_up(_forecast_http(no_code), "x", 1)
    assert found.text == "2026-12-09: 24–29 °C, rain chance 40%"


def test_weather_negative_zero_and_empty_result() -> None:
    cold = _daily_block(temperature_2m_min=[-0.3], temperature_2m_max=[0.2])
    [found] = weather.look_up(_forecast_http(cold), "x", 1)
    assert "0–0 °C" in found.text
    assert ": -0" not in found.text and "–-0" not in found.text
    nothing = _daily_block(temperature_2m_min=[None], temperature_2m_max=[None])
    assert weather.look_up(_forecast_http(nothing), "x", 1) == []


LATEST = "https://api.frankfurter.dev/v1/latest"


def test_rates_reads_frankfurter() -> None:
    reply = {"amount": 1.0, "base": "USD", "date": "2026-12-08", "rates": {"INR": 92.54}}
    http = FakeHttp({key(LATEST, base="USD", symbols="INR"): reply})
    [found] = rates.look_up(http, "usd", "inr")
    assert found.text == "1 USD = 92.54 INR (European Central Bank reference rate, 2026-12-08)"
    assert found.date == "2026-12-08" and found.site == "frankfurter.dev"
    assert found.tool == "rates"


@pytest.mark.parametrize(
    ("rate", "shown"),
    [
        (0.0000625, "0.0000625"),
        (0.92123, "0.9212"),
        (0.000048123, "0.00004812"),
        (83.12345, "83.1235"),
        (1.0, "1"),
        (92.54, "92.54"),
    ],
)
def test_rates_print_small_rates_with_four_significant_figures(rate: float, shown: str) -> None:
    assert rates._plain(rate) == shown


def test_rates_wrong_shape_and_bad_codes() -> None:
    for bad in (
        [],
        {"date": "2026-12-08"},
        {"date": "d", "rates": {}},
        {"date": "d", "rates": {"INR": "x"}},
    ):
        with pytest.raises(WebError) as info:
            rates.look_up(FakeHttp({key(LATEST, base="USD", symbols="INR"): bad}), "USD", "INR")
        assert info.value.code == "bad_reply"
    assert rates.look_up(FakeHttp({}), "dollars", "INR") == []


def test_page_reads_a_link() -> None:
    body = (
        b"<html><head><title>Hello</title></head><body><article>"
        b"<p>One two three four five six.</p></article></body></html>"
    )
    http = FakeHttp({}, HttpReply(200, "https://example.org/a", "text/html", body))
    [found] = pages.read(http, "https://example.org/a")
    assert found == Found(
        "page", "Hello", "https://example.org/a", "example.org", "One two three four five six."
    )


def test_page_with_no_text_gives_nothing() -> None:
    http = FakeHttp({}, HttpReply(200, "https://example.org/a", "text/html", b"<html></html>"))
    assert pages.read(http, "https://example.org/a") == []


@pytest.mark.parametrize(
    ("rate", "shown"),
    [(92.54, "92.54"), (21034.37, "21034.37"), (1000000, "1000000"), (0.0123, "0.0123")],
)
def test_rates_show_plain_numbers(rate: float, shown: str) -> None:
    reply = {"date": "2026-12-08", "rates": {"INR": rate}}
    [found] = rates.look_up(FakeHttp({key(LATEST, base="USD", symbols="INR"): reply}), "USD", "INR")
    assert found.text.startswith(f"1 USD = {shown} INR (")


def test_news_keeps_a_parent_item_and_its_children() -> None:
    today = date(2026, 12, 8)
    names = [f"2026 December {d}" for d in range(8, 1, -1)]
    replies: dict[Any, Any] = {_day(n): _parse("<ul></ul>") for n in names}
    replies[_day(names[0])] = _parse(
        "<ul><li>The storm closed the main airport and cancelled many flights today."
        "<ul><li>Officials said the storm would pass by Wednesday evening at the latest.</li>"
        "<li>Short note</li></ul></li></ul>"
    )
    found = news.look_up(FakeHttp(replies), "storm", today)
    assert [f.text for f in found] == [
        "The storm closed the main airport and cancelled many flights today.",
        "Officials said the storm would pass by Wednesday evening at the latest.",
    ]
