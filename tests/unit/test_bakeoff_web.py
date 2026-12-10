from __future__ import annotations

from evra.web.plan import WebPlan
from tools.bakeoff_web import CASES, Case, cited_numbers, score, unlisted


def test_scores_a_plan() -> None:
    wiki = Case("w", "Who wrote Dune?", frozenset({"wikipedia"}))
    none = Case("n", "Hello", frozenset())
    both = Case("b", "x", frozenset({"weather", "rates"}))
    assert score(wiki, WebPlan(wikipedia=("Dune",)))
    assert not score(wiki, WebPlan())
    assert not score(wiki, WebPlan(wikipedia=("Dune",), news="dune"))
    assert score(none, WebPlan())
    assert not score(none, WebPlan(news="hi"))
    assert score(both, WebPlan(weather_place="Oslo", weather_days=2, rates=("USD", "EUR")))
    assert score(Case("p", "x", frozenset({"page"})), WebPlan(pages=("https://a.example/",)))


def test_the_cases_split_sixteen_and_eight() -> None:
    assert len(CASES) == 24
    assert sum(1 for c in CASES if c.tools) == 16
    assert len({c.id for c in CASES}) == 24
    assert {t for c in CASES for t in c.tools} == {"wikipedia", "news", "weather", "rates", "page"}


def test_citations_are_checked_against_the_listed_sources() -> None:
    assert cited_numbers("Yes [1] and [3], also [1].") == {1, 3}
    assert unlisted("Yes [1] and [3].", 2) == {3}
    assert unlisted("No marks.", 2) == set()
