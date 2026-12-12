"""Open-Meteo: find the place, then read its forecast. No key."""

from __future__ import annotations

from typing import Any

from evra.web.found import Found, as_dict, as_list, as_number, as_str
from evra.web.http import WebError, WebHttp

GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
DAILY = "temperature_2m_max,temperature_2m_min,precipitation_probability_max,weather_code"
_PAGE = "https://open-meteo.com/"
_SITE = "open-meteo.com"


def describe(code: int) -> str:
    """A WMO weather code in words."""
    if code == 0:
        return "clear"
    if 1 <= code <= 3:
        return "partly cloudy"
    if code in (45, 48):
        return "fog"
    if 51 <= code <= 57:
        return "drizzle"
    if 61 <= code <= 67:
        return "rain"
    if 71 <= code <= 77:
        return "snow"
    if 80 <= code <= 82:
        return "rain showers"
    if code >= 95:
        return "thunderstorm"
    return "mixed weather"


def look_up(http: WebHttp, place: str, days: int) -> list[Found]:
    geo = as_dict(http.get_json(GEOCODE, {"name": place, "count": 1}))
    results = geo.get("results")
    if results is None:
        return []
    hits = as_list(results)
    if not hits:
        return []
    top = as_dict(hits[0])
    name = as_str(top.get("name"))
    country = top.get("country")
    title = f"Weather for {name}, {as_str(country)}" if country else f"Weather for {name}"
    days = max(1, min(7, days))
    reply = as_dict(
        http.get_json(
            FORECAST,
            {
                "latitude": str(as_number(top.get("latitude"))),
                "longitude": str(as_number(top.get("longitude"))),
                "daily": DAILY,
                "current": "temperature_2m,weather_code,wind_speed_10m",
                "timezone": "auto",
                "forecast_days": days,
            },
        )
    )
    lines = [_now(reply.get("current")), *_daily(as_dict(reply.get("daily")))]
    text = "\n".join(line for line in lines if line)
    if not text:
        return []
    return [Found("weather", title, _PAGE, _SITE, text)]


def _num(value: float) -> str:
    return f"{round(value) + 0}"  # + 0 turns -0 into 0


def _opt(value: Any) -> float | None:
    """A number, or None when the service sent null for it."""
    return None if value is None else as_number(value)


def _now(current: Any) -> str:
    if current is None:
        return ""
    data = as_dict(current)
    temp, code, wind = (
        _opt(data.get(k)) for k in ("temperature_2m", "weather_code", "wind_speed_10m")
    )
    parts = []
    if temp is not None:
        parts.append(f"{_num(temp)} °C")
    if code is not None:
        parts.append(describe(int(code)))
    if wind is not None:
        parts.append(f"wind {_num(wind)} km/h")
    return f"Now: {', '.join(parts)}" if parts else ""


def _daily(daily: dict[str, Any]) -> list[str]:
    times = as_list(daily.get("time"))
    columns = [
        as_list(daily.get(key))
        for key in (
            "temperature_2m_min",
            "temperature_2m_max",
            "precipitation_probability_max",
            "weather_code",
        )
    ]
    if any(len(column) != len(times) for column in columns):
        raise WebError("bad_reply")
    lines = []
    for i, day in enumerate(times):
        low, high, rain, code = (_opt(column[i]) for column in columns)
        if low is None and high is None:
            continue
        temps = [_num(t) for t in (low, high) if t is not None]
        parts = ["–".join(temps) + " °C"]  # noqa: RUF001
        if rain is not None:
            parts.append(f"rain chance {_num(rain)}%")
        if code is not None:
            parts.append(describe(int(code)))
        lines.append(f"{as_str(day)}: {', '.join(parts)}")
    return lines
