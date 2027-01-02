"""What a talk stores in its chat, and what the window hears of it. One thread calls all of this, in
order, so the window never hears of a turn before it is stored. Words go to the window and the
chat's own store only; logs get counts and codes."""

from __future__ import annotations

import dataclasses
import sqlite3
import threading
import time
from collections.abc import Callable, Mapping
from contextlib import closing, nullcontext
from dataclasses import dataclass
from typing import Any, Final

import structlog

from evra.assistant.title import first_title
from evra.assistant.views import message_view
from evra.llm.prompt_files import load_part
from evra.store.chats import Chat, ChatMode, Chats, ChatStore, MemoryChats, Message
from evra.store.db import writing
from evra.talk.messages import Finish, Grow, Show, Store, StoreResult

log = structlog.get_logger(__name__)

TRIES: Final = 3  # a database that is busy is asked again
TRY_AGAIN_S: Final = 0.2
NEW_TITLE: Final = "Talk"  # a new chat's, until its first words give it one


@dataclass(eq=False)
class _Kept:
    text: str
    spoken_ms: int | None
    question: Message | None = None  # None: it could not be stored
    answer: Message | None = None
    seq: int = 0  # the live views sent
    behind: bool = False  # the question has words that are not stored yet


class Keeper:
    def __init__(
        self,
        *,
        connect: Callable[[], sqlite3.Connection],
        memory: MemoryChats | None,  # the chat's store when it is not saved
        model: Callable[[], str],
        emit: Callable[[str, Mapping[str, Any]], object],
        sleep: Callable[[float], None] = time.sleep,
        mode: Callable[[], ChatMode] = lambda: "general",  # a new chat's
    ) -> None:
        self._connect = connect
        self._memory = memory
        self._model = model
        self._emit = emit
        self._sleep = sleep
        self._mode = mode
        self._turns: dict[int, _Kept] = {}  # those not finished
        self._live: dict[str, Any] | None = None  # the answer being given, as last shown
        self._making = threading.Lock()  # held while the chat is made, never in a transaction
        self._new: Chat | None = None
        self.made = ""  # the chat this talk made
        self.chat_id = ""
        self.untitled = False  # its title waits for the first words

    def live(self, message_id: str) -> dict[str, Any] | None:
        """The answer being given, as the window last heard of it. Any thread may ask."""
        live = self._live
        return live if live is not None and live["id"] == message_id else None

    def new_chat(self) -> Chat:
        """The talk's own chat, made once: as the microphone opens, or for words typed before."""
        with self._making:
            if self._new is None:
                with closing(self._connect()) as conn:
                    self._new = self._chats(conn).create(mode=self._mode(), title=NEW_TITLE)
                self.untitled = True
                self.chat_id = self.made = self._new.id
            return self._new

    def store(self, turn: Store) -> StoreResult:
        kept = self._turns[turn.turn] = _Kept(turn.text, turn.spoken_ms)
        return self._store(kept)

    def grow(self, turn: Grow) -> None:
        kept = self._turns.get(turn.turn)
        if kept is None:
            return
        kept.text, kept.spoken_ms = turn.text, turn.spoken_ms
        if kept.question is None:  # stored as it is now, later
            return
        kept.behind = True
        if self._patiently(lambda conn, chats: self._catch_up(kept, chats)) == "ok":
            self._tell_turn(kept)

    def show(self, shown: Show) -> None:
        kept = self._turns.get(shown.turn)
        if kept is None or kept.answer is None:
            return
        kept.seq += 1
        answer = dataclasses.replace(kept.answer, state="streaming")
        self._tell_answer(answer, live_text=shown.text, seq=kept.seq, said=shown.said)

    def finish(self, end: Finish) -> None:
        """The answer as it stays. Words of the question that could not be stored are tried once
        more: they must not be lost."""
        kept = self._turns.pop(end.turn, None)
        if kept is None or (kept.answer is None and self._store(kept) != "ok"):
            return
        answer, behind = kept.answer, kept.behind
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
            if result.web is not None:
                fields["answer"] = result.web
            if (looked := result.looked) is not None:  # its points stand, also when cut off
                fields |= {
                    "mode": "meetings",
                    "kind": looked.kind,
                    "answer": looked.answer,
                    "coverage": looked.coverage,
                    "dropped": looked.dropped,
                    "reason": end.reason or looked.reason,
                    "meeting_ids": looked.meeting_ids,
                }

        def write(conn: sqlite3.Connection, chats: Chats) -> StoreResult:
            self._catch_up(kept, chats)
            chats.update(answer.id, **fields)
            return "ok"

        result_of = self._patiently(write)
        if result_of == "ok" and behind:
            self._tell_turn(kept)
        self._live = None
        if result_of != "gone":
            fields.pop("meeting_ids", None)  # the store's own, not the message's
            self._tell_answer(dataclasses.replace(answer, **fields))

    def abandon(self) -> None:
        """The talk broke off: no answer stays under way."""
        for number in list(self._turns):
            self.finish(Finish(number, "skipped"))

    def _store(self, kept: _Kept) -> StoreResult:
        def add(conn: sqlite3.Connection, chats: Chats) -> StoreResult:
            if not self.chat_id:
                self.new_chat()
            with writing(conn) if self._memory is None else nullcontext():  # both or neither
                # the chat's own switch stays: only these messages are General ones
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
            kept.question, kept.answer = question, answer
            return "ok"

        stored = self._patiently(add)
        if stored == "ok":
            self.untitled = False
            self._tell_turn(kept)
            self._emit("chats.changed", {})
        return stored

    def _catch_up(self, kept: _Kept, chats: Chats) -> StoreResult:
        """The question as stored has all the words it has grown by."""
        if kept.behind and kept.question is not None:
            kept.question = chats.update(kept.question.id, text=kept.text, spoken_ms=kept.spoken_ms)
            kept.behind = False
        return "ok"

    def _patiently(self, write: Callable[[sqlite3.Connection, Chats], StoreResult]) -> StoreResult:
        """`write`, on a connection of its own, asked again while the database refuses. "gone"
        when the chat was deleted; "failed", never an exception, for anything else."""
        for left in reversed(range(TRIES)):
            try:
                with closing(self._connect()) as conn:
                    return write(conn, self._chats(conn))
            except KeyError:
                return "gone"
            except Exception as exc:
                log.warning("talk_not_stored", error=type(exc).__name__, tries_left=left)
                if left:
                    self._sleep(TRY_AGAIN_S)
        return "failed"

    # --- the window, which can do without: what can't be shown is stored all the same ----------

    def _tell_turn(self, kept: _Kept) -> None:
        assert kept.question is not None and kept.answer is not None
        kept.seq += 1
        try:
            with closing(self._connect()) as conn:
                question = message_view(conn, kept.question)
                view = message_view(conn, kept.answer, live_text="", seq=kept.seq, said=0)
        except Exception as exc:
            log.warning("talk_not_shown", error=type(exc).__name__)
            return
        self._live = view
        self._emit("talk.turn", {"chat_id": self.chat_id, "question": question, "answer": view})

    def _tell_answer(
        self,
        answer: Message,
        *,
        live_text: str | None = None,
        seq: int = 0,
        said: int | None = None,
    ) -> None:
        try:
            with closing(self._connect()) as conn:
                view = message_view(conn, answer, live_text=live_text, seq=seq, said=said)
        except Exception as exc:
            log.warning("talk_not_shown", error=type(exc).__name__)
            return
        if live_text is not None:
            self._live = view
        self._emit("assistant.updated", {"chat_id": self.chat_id, "message": view})

    def _chats(self, conn: sqlite3.Connection) -> Chats:
        return ChatStore(conn) if self._memory is None else self._memory
