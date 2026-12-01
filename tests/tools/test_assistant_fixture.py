"""The Assistant's test meetings: tools/assistant_fixture.py and the committed
tests/fixtures/assistant/meetings.json. None of these needs Ollama."""

import json
import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from evra.store.db import connect
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.store.people import PersonStore
from evra.store.speakers import SpeakerStore
from tools.assistant_fixture import (
    ABSENT,
    DUE_FORMS,
    FIXTURE,
    MEETINGS,
    PEOPLE,
    load_fixture,
    shares_keywords,
)


def fixture() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return data


def items() -> list[dict[str, Any]]:
    return [item for meeting in fixture()["meetings"] for item in meeting["items"]]


def strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)


def test_fixture_loads_into_a_database(tmp_path: Path) -> None:
    data = fixture()
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    ids = load_fixture(conn, data)

    assert len(MeetingStore(conn).list_meetings()) == 8
    for meeting in MeetingStore(conn).list_meetings():
        assert meeting["ended_at"] - meeting["started_at"] == 10 * 60_000  # not the load time
    assert sorted(p.name for p in PersonStore(conn).list_people()) == sorted(PEOPLE)
    links = SpeakerStore(conn).people_by_meeting()
    assert len(links) == 7
    for meeting in data["meetings"]:
        linked = links.get(ids[meeting["key"]])
        assert (None if linked is None else linked.name) == meeting["with"]
    status = {r["id"]: r["status"] for r in conn.execute("SELECT id, status FROM action_item")}
    for item in items():
        if item["kind"] == "action_item":
            assert status[ids[item["key"]]] == item["status"], item["key"]
    open_promises = [
        i
        for i in items()
        if i["kind"] == "action_item" and i["owner"] in ("You", "Them") and i["status"] == "open"
    ]
    assert len(ItemStore(conn).open_promises()) == len(open_promises)


def test_every_planted_promise_has_a_record() -> None:
    by_key = {item["key"]: item for item in items()}
    for spec in MEETINGS:
        for planted in spec.planted:
            item = by_key.get(planted.key)
            assert item is not None, planted.key
            assert item["kind"] == planted.kind, planted.key
            assert shares_keywords(item["text"], planted.keywords), planted.key
            if planted.kind == "action_item":
                assert item["owner"] == planted.owner, planted.key
                assert item["status"] == planted.status, planted.key


def test_due_forms_are_covered() -> None:
    dues = [str(i["due"]).strip().lower() for i in items() if i.get("due")]
    for form, pattern in DUE_FORMS.items():
        assert any(re.fullmatch(pattern, due) for due in dues), form


def test_fixture_is_synthetic() -> None:
    data = fixture()
    assert set(data["people"]) <= set(PEOPLE)
    assert {m["with"] for m in data["meetings"]} - {None} <= set(PEOPLE)
    for text in strings(data):
        assert not re.search(r"\S+@\S+\.\w+", text), text
        assert not re.search(r"\d{8,}", text), text


def test_absent_topics_are_never_mentioned() -> None:
    assert len(ABSENT) == 6
    texts = [u["text"] for m in fixture()["meetings"] for u in m["utterances"]]
    texts += [t for m in fixture()["meetings"] for t in strings([m["note"], m["items"]])]
    for absent in ABSENT:
        assert not any(shares_keywords(text, absent.keywords) for text in texts), absent.topic
