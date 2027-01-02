"""What the window shows of the Assistant (Task 9; RULINGs 5, 10, 16, 22): a chat as the chats
list shows it, and a message as the thread shows it. A My meetings answer's points, lists,
ask-back, chips and offer are read from its stored answer exactly as `evra.assistant.answer_json`
wrote them, and an answer's stages as the reply kept them there. The meetings and lines a point
cites, and a list's records and meetings, are read from the database as the view is built, under
their names today; one deleted since is left out. A document passage a point cites keeps its chip
as stored, its text read while the passage lasts; once its document is removed the chip says so,
with no text. Promise rows go out as ids: the window shows them from its one list of promises
(RC7). Everything here is the owner's content, for their window only: nothing logs."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from dataclasses import asdict
from typing import Any, Literal

from evra.assistant.reply import Stage
from evra.services.views import meeting_list, utterance_view
from evra.store.chats import Chat, Message
from evra.store.documents import DocumentStore
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore, Utterance
from evra.store.speakers import SpeakerStore, names_for
from evra.store.tasks import TaskStore
from evra.tasks.turn import task_view

_RECORDS: dict[str, Literal["decision", "open_question"]] = {
    "decisions": "decision",
    "open_questions": "open_question",
}


def chat_summary(chat: Chat, *, replying: bool) -> dict[str, Any]:
    """A chat as the chats list shows it; `replying` while its answer is being written."""
    return {
        "id": chat.id,
        "title": chat.title,
        "updated_at": chat.updated_at,
        "mode": chat.mode,
        "saved": chat.saved,
        "replying": replying,
    }


def message_view(
    conn: sqlite3.Connection,
    message: Message,
    *,
    live_text: str | None = None,
    stage: Stage | None = None,
    stages: Sequence[Mapping[str, Any]] | None = None,
    cpu: bool = False,
    seq: int = 0,
    said: int | None = None,
) -> dict[str, Any]:
    """A question or an answer as the thread shows it. While an answer is written, `live_text` is
    its text sent so far, `stage` the step it is on and `stages` the steps taken so far
    ({"stage", "count"}); once it is stored, its stages are the ones kept in its answer (RULING
    22). `cpu` is the notice that the model is partly on the CPU (spec §5.9), shown live only.
    `seq` counts the reply's live events the view reflects, so the window adds each later delta
    once; anything stored is 0. `said`, given only while an answer is being spoken, is how many
    characters of its text have started to sound (a `cut` answer's text is that part already).
    A My meetings answer's own text is "": the window draws it from the points and lists."""
    answer = message.answer or {}
    taken = answer.get("stages") if stages is None else stages
    view = {
        "id": message.id,
        "chat_id": message.chat_id,
        "role": message.role,
        "mode": message.mode,
        "kind": message.kind,
        "state": message.state,
        "text": message.text if live_text is None else live_text,
        "created_at": message.created_at,
        "reason": message.reason,
        "stage": stage,
        "stages": [dict(s) for s in taken or []],
        "coverage": message.coverage,
        "points": _points(conn, answer.get("points") or []),
        "lists": _lists(conn, answer.get("lists") or []),
        "ask": answer.get("ask"),
        "choices": list(answer.get("choices") or []),
        "chips": list(answer.get("chips") or []),
        "sources": [dict(s) for s in answer.get("sources") or []],
        "searches": [dict(s) for s in answer.get("searches") or []],
        "skipped": [dict(s) for s in answer.get("skipped") or []],
        "tasks": [task_view(t) for t in TaskStore(conn).of_message(message.id)],
        "offer": answer.get("offer"),  # RULING 16: "general" | "meetings", absent for none
        "dropped": message.dropped,
        "cpu": cpu,
        "model": message.model,
        "seq": seq,
        "spoken": message.spoken_ms is not None,
    }
    return view if said is None else {**view, "said": said}


def _points(conn: sqlite3.Connection, points: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Each checked point with the meetings it cites ({"id", "title", "started_at"}), for a
    detail the lines it cites, read from their meeting's current transcript under the names it
    shows there, and the document passages it cites (`_passages`). A meeting or a line gone since
    is left out."""
    if not points:
        return []
    meetings = {str(m["id"]): m for m in MeetingStore(conn).list_meetings()}
    texts = _passage_texts(conn, points)
    transcripts: dict[str, tuple[dict[str, Utterance], dict[str, str]]] = {}

    def transcript(meeting_id: str) -> tuple[dict[str, Utterance], dict[str, str]]:
        if meeting_id not in transcripts:
            store = MeetingStore(conn)
            version = store.current_transcript_version(meeting_id)
            said = store.utterances(version) if version else []
            names = names_for(SpeakerStore(conn).person_for(meeting_id))
            transcripts[meeting_id] = ({u.id: u for u in said}, names)
        return transcripts[meeting_id]

    views: list[dict[str, Any]] = []
    for point in points:
        cited = [str(m) for m in point.get("meeting_ids") or [] if str(m) in meetings]
        lines: list[dict[str, Any]] = []
        for utterance_id in point.get("utterance_ids") or []:
            for meeting_id in cited:
                said, names = transcript(meeting_id)
                line = said.get(str(utterance_id))
                if line is not None:
                    lines.append(
                        {
                            "utterance_id": line.id,
                            "meeting_id": meeting_id,
                            "start_ms": line.start_ms,
                            "speaker": utterance_view(line, names)["speaker"],
                            "text": line.text,
                        }
                    )
                    break
        views.append(
            {
                "text": str(point.get("text", "")),
                "meetings": [
                    {
                        "id": m,
                        "title": meetings[m]["title"],
                        "started_at": meetings[m]["started_at"],
                    }
                    for m in cited
                ],
                "lines": lines,
                "passages": _passages(point.get("passages") or [], texts),
            }
        )
    return views


def _passage_texts(conn: sqlite3.Connection, points: Sequence[Mapping[str, Any]]) -> dict[str, str]:
    """The text of every passage the points cite that is still stored, by its chunk id."""
    ids = list(
        dict.fromkeys(
            str(p.get("chunk_id")) for point in points for p in point.get("passages") or []
        )
    )
    return {c.id: c.text for c in DocumentStore(conn).chunks(ids)}


def _passages(cited: Sequence[Mapping[str, Any]], texts: Mapping[str, str]) -> list[dict[str, Any]]:
    """Each cited passage as its chip shows it, as stored, with its text while it is stored; a
    passage gone since (its document removed) has no text and is marked `removed`."""
    views: list[dict[str, Any]] = []
    for p in cited:
        text = texts.get(str(p.get("chunk_id")))
        views.append(
            {
                "document_id": p.get("document_id"),
                "chunk_id": p.get("chunk_id"),
                "name": p.get("name"),
                "ext": p.get("ext"),
                "page": p.get("page"),
                "heading": p.get("heading"),
                "part": p.get("part"),
                "text": text,
                "removed": text is None,
            }
        )
    return views


def _lists(conn: sqlite3.Connection, entries: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Each list with its counts and dates as stored (RULING 10) and its rows as the window shows
    them: promises by id, decisions and open questions as their records, meetings as the meeting
    list's rows. A row gone since is left out; its count stays the answer's."""
    return [
        {
            "what": entry.get("what"),
            "count": entry.get("count"),
            "meetings": entry.get("meetings"),
            "side": entry.get("side"),
            "overdue": entry.get("overdue"),
            "from": entry.get("from"),
            "to": entry.get("to"),
            "rows": _rows(conn, str(entry.get("what")), [str(i) for i in entry.get("ids") or []]),
        }
        for entry in entries
    ]


def _rows(conn: sqlite3.Connection, what: str, ids: Sequence[str]) -> list[Any]:
    if what == "promises":
        return list(ids)
    if what in _RECORDS:
        records = {r.id: r for r in ItemStore(conn).current_records(_RECORDS[what])}
        return [asdict(records[i]) for i in ids if i in records]
    if what == "meetings":
        rows = {str(m["id"]): m for m in meeting_list(conn)}
        return [rows[i] for i in ids if i in rows]
    return []
