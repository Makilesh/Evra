"""What a talk stores when the database refuses for a while."""

import sqlite3
from collections.abc import Iterator, Mapping
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest

from evra.assistant.compose import history_turns
from evra.assistant.lookup import carried_private, conversation
from evra.assistant.reply import Outcome
from evra.store.chats import ChatStore, Message
from evra.store.db import connect
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.talk.keeper import TRIES, Keeper
from evra.talk.messages import Finish, Grow, Store
from evra.talk.partner import PartnerResult, partner_turns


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


@pytest.mark.parametrize("state", ["answered", "cut"])
def test_a_lookup_keeps_the_words_said_and_the_points_found(rig: Rig, state: Any) -> None:
    with closing(connect(rig.db)) as conn:
        meeting = MeetingStore(conn).create_meeting(
            title="Weekly", mode="one_on_one", situation="call_headphones", template="one_on_one"
        )
    point = {"text": "Zorblatt pays 41,500.", "meeting_ids": [meeting], "utterance_ids": []}
    found = Outcome(
        state="answered", kind="topic", text="", answer={"points": [point]}, coverage=None,
        action=None, reason=None, meeting_ids=(meeting,), model="m", prompt_version="",
        tokens_in=1, tokens_out=1, cached_tokens=0, seconds=0.1, dropped=0,
    )  # fmt: skip
    rig.keeper.store(Store(1, "Who pays?", 900))
    words = "Let me look. Zorblatt does."
    result = PartnerResult(words, 1, 1, 0.1, False, looked=found)
    rig.keeper.finish(Finish(1, state, words, result=result, spoken_ms=900))
    _, answer = rig.rows()
    assert (answer.mode, answer.state, answer.text) == ("meetings", state, words)
    view = rig.events[-1][1]["message"]
    assert view["text"] == words and view["points"][0]["meetings"][0]["title"] == "Weekly"
    # the partner reads the words; the writer of a web search neither these nor the points
    assert partner_turns(rig.rows(), -1)[0].answer == "Zorblatt does."
    with closing(connect(rig.db)) as conn:
        chat = ChatStore(conn).get(rig.chat)
        private = carried_private(rig.rows(), chat)
        assert "zorblatt" in private and "41500" in private
        assert "Zorblatt" not in str(conversation(rig.rows(), chat))


def test_finding_nothing_leaves_the_typed_plan_its_last_list(rig: Rig) -> None:
    nothing = Outcome(
        state="not_found", kind="topic", text="", answer={"points": []}, coverage=None,
        action=None, reason=None, meeting_ids=(), model="m", prompt_version="",
        tokens_in=1, tokens_out=1, cached_tokens=0, seconds=0.1, dropped=0,
    )  # fmt: skip
    rig.keeper.store(Store(1, "Who pays?", 900))
    words = "Let me look. I couldn't find that in your meetings."
    result = PartnerResult(words, 1, 1, 0.1, False, looked=nothing)
    rig.keeper.finish(Finish(1, "answered", words, result=result, spoken_ms=900))
    assert history_turns(rig.rows(), mode="meetings", after=-1) == []
