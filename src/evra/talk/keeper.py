"""What a talk stores in its chat, and what the window hears of it. One thread calls all of this, in
order, so the window never hears of a turn before it is stored. Words go to the window and the
chat's own store only; logs get counts and codes."""

from __future__ import annotations

import dataclasses
import sqlite3
import time
from collections.abc import Callable, Iterator, Mapping
from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass
from typing import Any, Final

import structlog

from evra.assistant.title import first_title
from evra.assistant.views import message_view
from evra.llm.prompt_files import load_part
from evra.store.chats import Chats, ChatStore, MemoryChats, Message
from evra.store.db import writing
from evra.talk.messages import Finish, Grow, Show, Store, StoreResult

log = structlog.get_logger(__name__)

TRIES: Final = 3  # a database that is busy is asked again
TRY_AGAIN_S: Final = 0.2


@dataclass(eq=False)
class _Kept:
    text: str
    spoken_ms: int | None
    question: Message | None = None  # None: it could not be stored
    answer: Message | None = None
    seq: int = 0  # the live views sent


class Keeper:
    def __init__(
        self,
        *,
        connect: Callable[[], sqlite3.Connection],
        memory: MemoryChats | None,  # the chat's store when it is not saved
        model: Callable[[], str],
        emit: Callable[[str, Mapping[str, Any]], object],
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._connect = connect
        self._memory = memory
        self._model = model
        self._emit = emit
        self._sleep = sleep
        self._turns: dict[int, _Kept] = {}  # those not finished
        self._live: dict[str, Any] | None = None  # the answer being given, as last shown
        self.chat_id = ""
        self.untitled = False  # its title waits for the first words

    def live(self, message_id: str) -> dict[str, Any] | None:
        """The answer being given, as the window last heard of it. Any thread may ask."""
        live = self._live
        return live if live is not None and live["id"] == message_id else None

    def store(self, turn: Store) -> StoreResult:
        kept = self._turns[turn.turn] = _Kept(turn.text, turn.spoken_ms)
        return self._store(kept)

    def grow(self, turn: Grow) -> None:
        kept = self._turns.get(turn.turn)
        if kept is None:
            return
        kept.text, kept.spoken_ms = turn.text, turn.spoken_ms
        question = kept.question
        if question is None:
            return
        with self._chats() as (conn, chats):
            stored = _patiently(
                lambda: chats.update(question.id, text=turn.text, spoken_ms=turn.spoken_ms),
                self._sleep,
            )
            if isinstance(stored, Message):
                kept.question = stored
                self._tell_turn(conn, kept)

    def show(self, shown: Show) -> None:
        kept = self._turns.get(shown.turn)
        if kept is None or kept.answer is None:
            return
        kept.seq += 1
        answer = dataclasses.replace(kept.answer, state="streaming")
        with closing(self._connect()) as conn:
            view = message_view(conn, answer, live_text=shown.text, seq=kept.seq, said=shown.said)
        self._live = view
        self._emit("assistant.updated", {"chat_id": self.chat_id, "message": view})

    def finish(self, end: Finish) -> None:
        """The answer as it stays. A question that could not be stored is tried once more: its
        words must not be lost."""
        kept = self._turns.pop(end.turn, None)
        if kept is None or (kept.answer is None and self._store(kept) != "ok"):
            return
        answer = kept.answer
        assert answer is not None
        fields: dict[str, Any] = {
            "state": end.state,
            "text": end.text,
            "reason": end.reason,
            "spoken_ms": end.spoken_ms,
        }
        if (result := end.result) is not None:
            fields |= {
                "model": self._model(),
                "prompt_version": load_part("a27_talk").version,
                "tokens_in": result.tokens_in,
                "tokens_out": result.tokens_out,
                "seconds": result.seconds,
            }
        with self._chats() as (conn, chats):
            stored = _patiently(lambda: chats.update(answer.id, **fields), self._sleep)
            self._live = None
            if stored == "gone":
                return
            shown = stored if isinstance(stored, Message) else dataclasses.replace(answer, **fields)
            view = message_view(conn, shown)
        self._emit("assistant.updated", {"chat_id": self.chat_id, "message": view})

    def abandon(self) -> None:
        """The talk broke off: no answer stays under way."""
        for number in list(self._turns):
            self.finish(Finish(number, "skipped"))

    def _store(self, kept: _Kept) -> StoreResult:
        with self._chats() as (conn, chats):

            def add() -> tuple[Message, Message]:
                with writing(conn) if self._memory is None else nullcontext():  # both or neither
                    if chats.get(self.chat_id).mode != "general":
                        chats.set_mode(self.chat_id, "general")
                    if self.untitled:
                        chats.rename(self.chat_id, first_title(kept.text), by_owner=False)
                    question = chats.add(
                        self.chat_id,
                        role="user",
                        mode="general",
                        state="sent",
                        text=kept.text,
                        spoken_ms=kept.spoken_ms,
                    )
                    answer = chats.add(
                        self.chat_id,
                        role="assistant",
                        mode="general",
                        state="asking",
                        kind="answer",
                        spoken_ms=0,  # so a restart knows that a talk left it
                    )
                return question, answer

            stored = _patiently(add, self._sleep)
            if isinstance(stored, str):
                return stored
            kept.question, kept.answer = stored
            self.untitled = False
            self._tell_turn(conn, kept)
        self._emit("chats.changed", {})
        return "ok"

    def _tell_turn(self, conn: sqlite3.Connection, kept: _Kept) -> None:
        assert kept.question is not None and kept.answer is not None
        kept.seq += 1
        view = message_view(conn, kept.answer, live_text="", seq=kept.seq, said=0)
        self._live = view
        question = message_view(conn, kept.question)
        self._emit("talk.turn", {"chat_id": self.chat_id, "question": question, "answer": view})

    @contextmanager
    def _chats(self) -> Iterator[tuple[sqlite3.Connection, Chats]]:
        with closing(self._connect()) as conn:
            yield conn, (ChatStore(conn) if self._memory is None else self._memory)


def _patiently[T](write: Callable[[], T], sleep: Callable[[float], None]) -> T | StoreResult:
    """`write`, asked again while the database is busy. "gone" when the chat was deleted."""
    for left in reversed(range(TRIES)):
        try:
            return write()
        except KeyError:
            return "gone"
        except sqlite3.Error as exc:
            log.warning("talk_not_stored", error=type(exc).__name__, tries_left=left)
            if left:
                sleep(TRY_AGAIN_S)
    return "failed"
