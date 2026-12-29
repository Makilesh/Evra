"""What a talk stores when the database refuses for a while."""

import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from evra.store.chats import ChatStore, Message
from evra.store.db import connect
from evra.store.migrate import migrate
from evra.talk.keeper import TRIES, Keeper
from evra.talk.messages import Finish, Grow, Store


class Rig:
    def __init__(self, folder: Path) -> None:
        self.db = folder / "talk.db"
        with closing(connect(self.db)) as conn:
            migrate(conn)
            self.chat = ChatStore(conn).create(mode="general", title="Talk").id
        self.failing = 0
        self.events: list[tuple[str, Mapping[str, Any]]] = []
        self.keeper = Keeper(
            connect=self.connect,
            memory=None,
            model=lambda: "fake:1b",
            emit=lambda name, payload: self.events.append((name, payload)),
            sleep=lambda seconds: None,
        )
        self.keeper.chat_id = self.chat

    def connect(self) -> sqlite3.Connection:
        if self.failing:
            self.failing -= 1
            raise sqlite3.OperationalError("unable to open database file")
        return connect(self.db)

    def rows(self) -> list[Message]:
        with closing(connect(self.db)) as conn:
            return ChatStore(conn).messages(self.chat)


@pytest.fixture
def rig(tmp_path: Path) -> Iterator[Rig]:
    yield Rig(tmp_path)


def test_opening_the_database_is_tried_again_too(rig: Rig) -> None:
    rig.failing = TRIES - 1
    assert rig.keeper.store(Store(1, "What now?", 900)) == "ok"
    rig.failing = TRIES - 1
    rig.keeper.grow(Grow(1, "What now? Today.", 1800))
    rig.failing = TRIES - 1
    rig.keeper.finish(Finish(1, "answered", "Yes."))
    question, answer = rig.rows()
    assert (question.text, answer.state, answer.text) == ("What now? Today.", "answered", "Yes.")


def test_a_database_that_stays_away_is_told(rig: Rig) -> None:
    rig.failing = 99
    assert rig.keeper.store(Store(1, "What now?", 900)) == "failed"
    rig.failing = 0
    rig.keeper.finish(Finish(1, "skipped"))
    assert [row.text for row in rig.rows()] == ["What now?", ""]


def test_words_added_when_it_refused_are_stored_with_the_answer(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(self: ChatStore, message_id: str, **fields: Any) -> Message:
        raise sqlite3.OperationalError("database is locked")

    rig.keeper.store(Store(1, "What now?", 900))
    monkeypatch.setattr(ChatStore, "update", full)
    rig.keeper.grow(Grow(1, "What now? Today.", 1800))
    assert rig.rows()[0].text == "What now?"
    monkeypatch.undo()
    rig.keeper.finish(Finish(1, "answered", "Yes."))
    question, answer = rig.rows()
    assert (question.text, question.spoken_ms) == ("What now? Today.", 1800)
    assert answer.state == "answered"
    turns = [payload for name, payload in rig.events if name == "talk.turn"]
    assert turns[-1]["question"]["text"] == "What now? Today."  # the window hears of it too
