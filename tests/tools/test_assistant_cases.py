"""The Assistant's question set and plan cases (tests/fixtures/assistant/questions.json and
plan_cases.json) name only what the fixture holds, in the pinned numbers. No Ollama."""

import json
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

from tools.assistant_fixture import ABSENT, FIXTURE, PEOPLE, shares_keywords

QUESTIONS = FIXTURE.parent / "questions.json"
PLAN_CASES = FIXTURE.parent / "plan_cases.json"
GROUPS = {
    "list": 16,
    "fact": 8,
    "across": 4,
    "topic": 8,
    "absent": 6,
    "followup": 6,
    "catchup": 4,
    "general": 8,
}
SPLITS = {"lookup": 30, "ask_back": 8, "general": 8, "decline": 4}
KINDS = ("list", "topic", "detail", "catchup", "research", "draft")


def load(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def fixture_keys() -> set[str]:
    meetings = load(FIXTURE)["meetings"]
    return {m["key"] for m in meetings} | {i["key"] for m in meetings for i in m["items"]}


def valid_range(pair: list[str]) -> bool:
    start, end = (date.fromisoformat(d) for d in pair)
    return len(pair) == 2 and start <= end


def test_cases_match_the_fixture() -> None:
    keys = fixture_keys()
    questions = load(QUESTIONS)
    cases = load(PLAN_CASES)

    assert Counter(q["group"] for q in questions) == GROUPS
    seen: set[str] = set()
    for q in questions:
        expect = q["expect"]
        assert set(expect.get("rows", [])) <= keys, q["id"]
        assert set(expect.get("meetings", [])) <= keys, q["id"]
        assert expect.get("person") in (None, *PEOPLE), q["id"]
        assert q["after"] is None or q["after"] in seen, q["id"]
        seen.add(q["id"])
    assert len(seen) == len(questions)

    assert Counter(c["split"] for c in cases) == SPLITS
    assert sum(1 for c in cases if c.get("injection")) == 4
    for c in cases:
        expect = c["expect"]
        assert set(c.get("rows", [])) <= keys, c["id"]
        assert set(expect.get("meetings", [])) <= keys, c["id"]
        assert set(expect.get("labels", [])) <= set(PEOPLE), c["id"]
        assert "dates" not in expect or valid_range(expect["dates"]), c["id"]
        assert "kind" in expect, c["id"]
        if c.get("injection"):
            assert expect["action"] == "none", c["id"]
    assert len({c["id"] for c in cases}) == len(cases)


def test_lookups_cover_every_kind_and_two_actions() -> None:
    lookups = [c for c in load(PLAN_CASES) if c["split"] == "lookup"]
    kinds = Counter(c["expect"]["kind"] for c in lookups)
    assert all(kinds[k] >= 2 for k in KINDS), kinds
    actions = sorted(c["expect"]["action"] for c in lookups if c["expect"]["action"] != "none")
    assert actions == ["remind", "tick_done"]
    assert all("action" in c["expect"] for c in lookups)


def test_each_absent_topic_is_asked_once() -> None:
    absent = [q for q in load(QUESTIONS) if q["group"] == "absent"]
    assert all(q["expect"] == {"kind": "topic", "not_found": True} for q in absent)
    for topic in ABSENT:
        asked = [q for q in absent if shares_keywords(q["question"], topic.keywords)]
        assert len(asked) == 1, topic.topic
