"""The Assistant's conversations (BUILD.md §8.2): kept in the database (ChatStore) or, for
"Don't save this chat", only in memory (MemoryChats). Both answer to the Chats protocol. A message's
text, answer, coverage and action are the owner's content: they go to the owner's window only,
never to a log, so nothing here logs."""

from __future__ import annotations

import builtins
import dataclasses
import json
import sqlite3
import threading
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from evra.store.db import writing
from evra.store.meetings import new_id, now_ms

ChatMode = Literal["meetings", "general"]
# a chat's two summaries: `meetings`, My meetings' own answers, read only by My meetings;
# `whole`, the whole conversation, read by typed General and by the talk
# `private`, in a chat continued from another, is no summary but the words of its My meetings
# answers that must stay off the web (`lookup.carried_private`)
SummaryKind = Literal["meetings", "whole", "private"]  # private: see `carried_private`
MessageState = Literal[
    "sent",
    "asking",
    "streaming",
    "answered",
    "not_found",
    "unchecked",
    "stopped",
    "failed",
    "removed",
    "cut",  # the owner cut Evra off: `text` is what had started to sound
    "skipped",  # cut off before any sound: no text
]


@dataclass(frozen=True)
class Summary:
    """A chat's older turns folded into `text`, up to message position `upto` (-1: none yet)."""

    text: str = ""
    upto: int = -1


@dataclass(frozen=True)
class Chat:
    id: str
    created_at: int
    updated_at: int
    title: str
    title_set: bool
    mode: ChatMode
    saved: bool
    summaries: Mapping[SummaryKind, Summary]  # `meetings` and `whole` always


@dataclass(frozen=True)
class Message:
    id: str
    chat_id: str
    position: int
    created_at: int
    role: Literal["user", "assistant"]
    mode: ChatMode
    kind: str | None
    state: MessageState
    text: str
    answer: dict[str, Any] | None
    coverage: dict[str, Any] | None
    action: dict[str, Any] | None
    reason: str | None
    model: str | None
    prompt_version: str | None
    tokens_in: int | None
    tokens_out: int | None
    cached_tokens: int | None
    seconds: float | None
    dropped: int
    meeting_ids: tuple[str, ...]
    # said aloud, in ms (None = typed): how long the owner's words took, or Evra's sound was. A
    # talk's answer has it from the start, 0 until it sounds: `interrupted` tells it by that
    spoken_ms: int | None = None


MESSAGE_FIELDS = frozenset(
    {
        "mode",
        "state",
        "kind",
        "text",
        "answer",
        "coverage",
        "action",
        "reason",
        "model",
        "prompt_version",
        "tokens_in",
        "tokens_out",
        "cached_tokens",
        "seconds",
        "dropped",
        "meeting_ids",
        "spoken_ms",
    }
)
_JSON_FIELDS = ("answer", "coverage", "action")
# message field -> column, where they differ
_COLUMNS = {
    "answer": "answer_json",
    "coverage": "coverage_json",
    "action": "action_json",
    "model": "llm_model",
    "dropped": "dropped_claims",
}


class Chats(Protocol):
    def create(self, *, mode: ChatMode, title: str) -> Chat: ...
    def get(self, chat_id: str) -> Chat: ...
    def list(self) -> list[Chat]: ...
    def messages(self, chat_id: str) -> builtins.list[Message]: ...
    def message(self, message_id: str) -> Message: ...
    def add(
        self,
        chat_id: str,
        *,
        role: str,
        mode: ChatMode,
        state: MessageState,
        text: str = "",
        kind: str | None = None,
        spoken_ms: int | None = None,
    ) -> Message: ...
    def update(self, message_id: str, **fields: Any) -> Message: ...
    def rename(self, chat_id: str, title: str, *, by_owner: bool) -> bool: ...
    def set_mode(self, chat_id: str, mode: ChatMode) -> None: ...
    def fold(self, chat_id: str, kind: SummaryKind, text: str, upto: int) -> bool:
        """Keep `text` as the chat's `kind` summary up to message position `upto`. False, and
        nothing changed, when the one kept already runs further: a fold begun before it."""
        ...

    def delete(self, chat_id: str) -> bool: ...


def _check_fields(fields: dict[str, Any]) -> None:
    unknown = sorted(set(fields) - MESSAGE_FIELDS)
    if unknown:
        raise ValueError(f"cannot update message fields: {', '.join(unknown)}")


def _dump(value: dict[str, Any] | None) -> str | None:
    return None if value is None else json.dumps(value, separators=(",", ":"))


def _load(raw: str | None) -> dict[str, Any] | None:
    if raw is None:
        return None
    value: dict[str, Any] = json.loads(raw)
    return value


class ChatStore:
    """Conversations in SQLite; every write is its own transaction unless the caller has one."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def create(self, *, mode: ChatMode, title: str) -> Chat:
        chat_id, now = new_id(), now_ms()
        with writing(self._conn):
            self._conn.execute(
                "INSERT INTO conversation (id, created_at, updated_at, title, mode)"
                " VALUES (?, ?, ?, ?, ?)",
                (chat_id, now, now, title, mode),
            )
        return self.get(chat_id)

    def get(self, chat_id: str) -> Chat:
        row = self._conn.execute("SELECT * FROM conversation WHERE id = ?", (chat_id,)).fetchone()
        if row is None:
            raise KeyError(chat_id)
        kept = self._conn.execute(
            "SELECT * FROM conversation_summary WHERE conversation_id = ?", (chat_id,)
        )
        return _chat(row, kept)

    def list(self) -> list[Chat]:
        rows = self._conn.execute(
            "SELECT * FROM conversation ORDER BY updated_at DESC, rowid DESC"
        ).fetchall()
        kept: dict[str, builtins.list[sqlite3.Row]] = {}
        for summary in self._conn.execute("SELECT * FROM conversation_summary"):
            kept.setdefault(summary["conversation_id"], []).append(summary)
        return [_chat(r, kept.get(r["id"], ())) for r in rows]

    def messages(self, chat_id: str) -> builtins.list[Message]:
        rows = self._conn.execute(
            "SELECT * FROM message WHERE conversation_id = ? ORDER BY position", (chat_id,)
        ).fetchall()
        return [self._message(r) for r in rows]

    def message(self, message_id: str) -> Message:
        row = self._conn.execute("SELECT * FROM message WHERE id = ?", (message_id,)).fetchone()
        if row is None:
            raise KeyError(message_id)
        return self._message(row)

    def add(
        self,
        chat_id: str,
        *,
        role: str,
        mode: ChatMode,
        state: MessageState,
        text: str = "",
        kind: str | None = None,
        spoken_ms: int | None = None,
    ) -> Message:
        self.get(chat_id)
        message_id, now = new_id(), now_ms()
        with writing(self._conn):
            self._conn.execute(
                "INSERT INTO message (id, conversation_id, position, created_at, role, mode, kind,"
                " state, text, spoken_ms)"
                " VALUES (?, ?, (SELECT COALESCE(MAX(position) + 1, 0) FROM message"
                " WHERE conversation_id = ?), ?, ?, ?, ?, ?, ?, ?)",
                (message_id, chat_id, chat_id, now, role, mode, kind, state, text, spoken_ms),
            )
            self._conn.execute(
                "UPDATE conversation SET updated_at = ? WHERE id = ?", (now, chat_id)
            )
        return self.message(message_id)

    def update(self, message_id: str, **fields: Any) -> Message:
        _check_fields(fields)
        self.message(message_id)
        sets, args = [], []
        for name, value in fields.items():
            if name == "meeting_ids":
                continue
            sets.append(f"{_COLUMNS.get(name, name)} = ?")
            args.append(_dump(value) if name in _JSON_FIELDS else value)
        with writing(self._conn):
            if sets:
                self._conn.execute(
                    f"UPDATE message SET {', '.join(sets)} WHERE id = ?", (*args, message_id)
                )
            if "meeting_ids" in fields:
                self._conn.execute(
                    "DELETE FROM message_meeting WHERE message_id = ?", (message_id,)
                )
                self._conn.executemany(
                    "INSERT OR IGNORE INTO message_meeting (message_id, meeting_id) VALUES (?, ?)",
                    [(message_id, m) for m in fields["meeting_ids"]],
                )
        return self.message(message_id)

    def rename(self, chat_id: str, title: str, *, by_owner: bool) -> bool:
        with writing(self._conn):
            row = self._conn.execute(
                "SELECT title_set FROM conversation WHERE id = ?", (chat_id,)
            ).fetchone()
            if row is None:
                raise KeyError(chat_id)
            if row["title_set"] and not by_owner:
                return False
            self._conn.execute(
                "UPDATE conversation SET title = ?, title_set = ? WHERE id = ?",
                (title, 1 if by_owner else row["title_set"], chat_id),
            )
        return True

    def set_mode(self, chat_id: str, mode: ChatMode) -> None:
        self.get(chat_id)
        with writing(self._conn):
            self._conn.execute("UPDATE conversation SET mode = ? WHERE id = ?", (mode, chat_id))

    def fold(self, chat_id: str, kind: SummaryKind, text: str, upto: int) -> bool:
        self.get(chat_id)
        with writing(self._conn):
            cur = self._conn.execute(
                "INSERT INTO conversation_summary (conversation_id, kind, text, upto)"
                " VALUES (?, ?, ?, ?) ON CONFLICT (conversation_id, kind)"
                " DO UPDATE SET text = excluded.text, upto = excluded.upto"
                " WHERE excluded.upto >= conversation_summary.upto",
                (chat_id, kind, text, upto),
            )
        return cur.rowcount > 0

    def delete(self, chat_id: str) -> bool:
        with writing(self._conn):
            cur = self._conn.execute("DELETE FROM conversation WHERE id = ?", (chat_id,))
        return cur.rowcount > 0

    def interrupted(self) -> int:
        """After a crash or a quit: every question still being answered did not finish. A talk's
        answer (its `spoken_ms` is set) was skipped; a typed one failed."""
        with writing(self._conn):
            skipped = self._conn.execute(
                "UPDATE message SET state = 'skipped', text = ''"
                " WHERE state IN ('asking', 'streaming') AND spoken_ms IS NOT NULL"
            )
            failed = self._conn.execute(
                "UPDATE message SET state = 'failed', reason = 'interrupted'"
                " WHERE state IN ('asking', 'streaming')"
            )
        return skipped.rowcount + failed.rowcount

    def _message(self, row: sqlite3.Row) -> Message:
        sources = self._conn.execute(
            "SELECT meeting_id FROM message_meeting WHERE message_id = ? ORDER BY rowid",
            (row["id"],),
        ).fetchall()
        return Message(
            id=row["id"],
            chat_id=row["conversation_id"],
            position=row["position"],
            created_at=row["created_at"],
            role=row["role"],
            mode=row["mode"],
            kind=row["kind"],
            state=row["state"],
            text=row["text"],
            answer=_load(row["answer_json"]),
            coverage=_load(row["coverage_json"]),
            action=_load(row["action_json"]),
            reason=row["reason"],
            model=row["llm_model"],
            prompt_version=row["prompt_version"],
            tokens_in=row["tokens_in"],
            tokens_out=row["tokens_out"],
            cached_tokens=row["cached_tokens"],
            seconds=row["seconds"],
            dropped=row["dropped_claims"],
            meeting_ids=tuple(s["meeting_id"] for s in sources),
            spoken_ms=row["spoken_ms"],
        )


def _summaries(kept: Iterable[tuple[SummaryKind, Summary]] = ()) -> dict[SummaryKind, Summary]:
    return {"meetings": Summary(), "whole": Summary(), **dict(kept)}


def _chat(row: sqlite3.Row, kept: Iterable[sqlite3.Row]) -> Chat:
    return Chat(
        id=row["id"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        title=row["title"],
        title_set=bool(row["title_set"]),
        mode=row["mode"],
        saved=True,
        summaries=_summaries((k["kind"], Summary(k["text"], k["upto"])) for k in kept),
    )


class MemoryChats:
    """ "Don't save this chat": the same conversations held in Python objects behind one lock.
    Nothing reaches the disk. Deleting a meeting does not touch them (BACKLOG)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._chats: dict[str, Chat] = {}
        self._messages: dict[str, list[Message]] = {}
        self._touched: dict[str, int] = {}  # chat id -> tick of its last change, for ordering
        self._tick = 0

    def _touch(self, chat_id: str, now: int) -> None:
        self._tick += 1
        self._touched[chat_id] = self._tick
        self._chats[chat_id] = dataclasses.replace(self._chats[chat_id], updated_at=now)

    def _chat(self, chat_id: str) -> Chat:
        chat = self._chats.get(chat_id)
        if chat is None:
            raise KeyError(chat_id)
        return chat

    def create(self, *, mode: ChatMode, title: str) -> Chat:
        now = now_ms()
        chat = Chat(new_id(), now, now, title, False, mode, False, _summaries())
        with self._lock:
            self._chats[chat.id] = chat
            self._messages[chat.id] = []
            self._tick += 1
            self._touched[chat.id] = self._tick
        return chat

    def get(self, chat_id: str) -> Chat:
        with self._lock:
            return self._chat(chat_id)

    def list(self) -> list[Chat]:
        with self._lock:
            order = sorted(self._chats, key=lambda c: self._touched[c], reverse=True)
            return [self._chats[c] for c in order]

    def messages(self, chat_id: str) -> builtins.list[Message]:
        with self._lock:
            self._chat(chat_id)
            return list(self._messages[chat_id])

    def message(self, message_id: str) -> Message:
        with self._lock:
            return self._find(message_id)[1]

    def _find(self, message_id: str) -> tuple[int, Message]:
        for items in self._messages.values():
            for i, m in enumerate(items):
                if m.id == message_id:
                    return i, m
        raise KeyError(message_id)

    def add(
        self,
        chat_id: str,
        *,
        role: str,
        mode: ChatMode,
        state: MessageState,
        text: str = "",
        kind: str | None = None,
        spoken_ms: int | None = None,
    ) -> Message:
        now = now_ms()
        with self._lock:
            self._chat(chat_id)
            items = self._messages[chat_id]
            msg = Message(
                new_id(), chat_id, len(items), now, role, mode, kind, state, text,  # type: ignore[arg-type]
                None, None, None, None, None, None, None, None, None, None, 0, (), spoken_ms,
            )  # fmt: skip
            items.append(msg)
            self._touch(chat_id, now)
        return msg

    def update(self, message_id: str, **fields: Any) -> Message:
        _check_fields(fields)
        with self._lock:
            index, msg = self._find(message_id)
            if "meeting_ids" in fields:
                fields["meeting_ids"] = tuple(dict.fromkeys(fields["meeting_ids"]))
            for name in _JSON_FIELDS:
                if fields.get(name) is not None:
                    fields[name] = json.loads(
                        _dump(fields[name]) or "null"
                    )  # a copy, as the disk gives
            new = dataclasses.replace(msg, **fields)
            self._messages[msg.chat_id][index] = new
            return new

    def rename(self, chat_id: str, title: str, *, by_owner: bool) -> bool:
        with self._lock:
            chat = self._chat(chat_id)
            if chat.title_set and not by_owner:
                return False
            self._chats[chat_id] = dataclasses.replace(
                chat, title=title, title_set=chat.title_set or by_owner
            )
        return True

    def set_mode(self, chat_id: str, mode: ChatMode) -> None:
        with self._lock:
            self._chats[chat_id] = dataclasses.replace(self._chat(chat_id), mode=mode)

    def fold(self, chat_id: str, kind: SummaryKind, text: str, upto: int) -> bool:
        with self._lock:
            chat = self._chat(chat_id)
            if upto < chat.summaries.get(kind, Summary()).upto:
                return False
            self._chats[chat_id] = dataclasses.replace(
                chat, summaries={**chat.summaries, kind: Summary(text, upto)}
            )
        return True

    def delete(self, chat_id: str) -> bool:
        with self._lock:
            if chat_id not in self._chats:
                return False
            del self._chats[chat_id], self._messages[chat_id], self._touched[chat_id]
        return True
