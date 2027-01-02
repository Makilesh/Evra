"""A chat with a talk in it, copied into a meeting's transcript so that it can have a note (Talk
design §8.1): the whole chat, typed and spoken, the owner on channel 0 and Evra on channel 1. One
chat has one such meeting; copying again replaces its lines, and a line keeps its id. Nothing here
logs: a chat's words are content."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Sequence
from typing import Final

from evra.assistant.compose import answer_text
from evra.store.chats import ChatStore, Message
from evra.store.db import writing
from evra.store.meetings import new_id, now_ms

SOLO: Final = "solo"  # the meeting's mode, and its template
LINE_WORDS: Final = 40
TYPED_WORD_MS: Final = 400  # a typed message lasts as long as it would take to say
GAP_MS: Final = 1000
# answers with words the owner saw or heard; the others are left out, the owner's words kept
_READ: Final = ("answered", "not_found", "unchecked", "stopped", "cut")
_SENTENCE = re.compile(r"(?<=[.!?])\s+|\s*\n+\s*")


class NoTalk(ValueError):
    """The chat has no talk in it: no note is offered for it."""


def _words(message: Message) -> str:
    if message.role == "user":
        return message.text
    if message.state not in _READ:
        return ""
    return (message.text if message.spoken_ms is not None else "") or answer_text(message)


def split_lines(text: str) -> list[str]:
    """Cut at sentence ends into lines of about LINE_WORDS words at most."""
    lines: list[list[str]] = []
    for sentence in _SENTENCE.split(text):
        words = sentence.split()
        if lines and words and len(lines[-1]) + len(words) <= LINE_WORDS:
            lines[-1] += words
            continue
        lines += [words[i : i + LINE_WORDS] for i in range(0, len(words), LINE_WORDS)]
    return [" ".join(line) for line in lines]


def _told(messages: Sequence[Message]) -> list[tuple[Message, str]]:
    """Every question, and the last answer to each, where there are words to copy."""
    told: list[tuple[Message, str]] = []
    for message, after in zip(messages, [*messages[1:], None], strict=True):
        given_again = after is not None and after.role == "assistant"
        if message.role == "assistant" and given_again:
            continue
        if words := _words(message).strip():
            told.append((message, words))
    return told


def has_talk(messages: Sequence[Message]) -> bool:
    return any(m.role == "user" and m.spoken_ms is not None for m in messages)


def note_of_chat(conn: sqlite3.Connection, chat_id: str) -> str | None:
    """The meeting this chat was copied into."""
    row = conn.execute("SELECT id FROM meeting WHERE conversation_id = ?", (chat_id,)).fetchone()
    return None if row is None else str(row["id"])


def copy_chat(conn: sqlite3.Connection, chat_id: str) -> str:
    """Copy the chat as it is now; its meeting's id. The date is the day of the first talk, and
    stays. KeyError for no such saved chat, NoTalk for one with no talk in it."""
    chats = ChatStore(conn)
    with writing(conn):
        chat, messages = chats.get(chat_id), chats.messages(chat_id)
        if not has_talk(messages):
            raise NoTalk(chat_id)
        now = now_ms()
        meeting_id = note_of_chat(conn, chat_id)
        if meeting_id is None:
            meeting_id = new_id()
            began = next(m.created_at for m in messages if m.spoken_ms is not None)
            conn.execute(
                "INSERT INTO meeting (id, title, started_at, mode, template, conversation_id,"
                " created_at, updated_at, state) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'ready')",
                (meeting_id, chat.title, began, SOLO, SOLO, chat_id, now, now),
            )
            version_id = new_id()
            conn.execute(
                "INSERT INTO transcript_version (id, meeting_id, kind, model, created_at,"
                " is_current) VALUES (?, ?, 'chat', '', ?, 1)",
                (version_id, meeting_id, now),
            )
        else:
            version_id = conn.execute(
                "SELECT id FROM transcript_version WHERE meeting_id = ? AND is_current = 1",
                (meeting_id,),
            ).fetchone()["id"]
            conn.execute("DELETE FROM utterance WHERE version_id = ?", (version_id,))
        rows: list[tuple[object, ...]] = []
        at = 0
        for message, words in _told(messages):
            lines = split_lines(words)
            count = len(words.split())
            length = message.spoken_ms or count * TYPED_WORD_MS
            evra = message.role == "assistant"
            for n, line in enumerate(lines):
                end = at + max(1, round(length * len(line.split()) / count))
                rows.append(
                    (
                        f"{message.id}-{n}", version_id, meeting_id, len(rows), int(evra), at, end,
                        line, "evra" if evra else "human", message.id, message.created_at,
                    )
                )  # fmt: skip
                at = end
            at += GAP_MS
        conn.executemany(
            "INSERT INTO utterance (id, version_id, meeting_id, seq, channel, start_ms, end_ms,"
            " text, origin, message_id, said_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        conn.execute(
            "UPDATE meeting SET ended_at = started_at + ?, updated_at = ? WHERE id = ?",
            (max(0, at - GAP_MS), now, meeting_id),
        )
    return meeting_id
