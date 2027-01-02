"""JSON-ready views of meetings for the window (M3c spec §3.3). Their text goes only to the
user's own window, never to logs. Once the owner has said who a 1:1 was with, its transcript
lines and its records name that person where they would say "Them"."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from typing import Any

from evra.notes.extract import ITEM_SECTIONS
from evra.notes.templates import load_template
from evra.notes.validate import shared_words
from evra.store.items import ItemStore, StoredItem
from evra.store.meetings import MeetingStore, Utterance
from evra.store.notepad import NoteLine, NotepadStore
from evra.store.notes import SUMMARY, NoteStore, StoredNote
from evra.store.questions import QuestionStore, StoredQuestion
from evra.store.speakers import SpeakerStore, names_for
from evra.transcribe.labels import speaker_label

MAX_TITLE = 200


def meeting_summary(row: Mapping[str, Any]) -> dict[str, Any]:
    ended = row.get("ended_at")
    return {
        "id": row["id"],
        "title": row["title"],
        "started_at": row["started_at"],
        "duration_ms": None if ended is None else int(ended) - int(row["started_at"]),
        "state": row["state"],
        "has_note": bool(row.get("has_note", False)),
        "with_name": row.get("with_name"),
        "talk": row.get("mode") == "solo",  # a chat's copy
    }


def utterance_view(utterance: Utterance, names: Mapping[str, str] | None = None) -> dict[str, Any]:
    label = speaker_label(utterance.channel, utterance.origin)
    return {
        "id": utterance.id,
        "channel": utterance.channel,
        "speaker": (names or {}).get(label, label),
        "start_ms": utterance.start_ms,
        "end_ms": utterance.end_ms,
        "text": utterance.text,
    }


def item_text(kind: str, owner: str | None, text: str, due: str | None) -> str:
    """An item as the note shows it. A task names its owner first, and its due date once:
    "You: Send the vendor quote (by Friday)". A decision or a question stands alone; who made
    or raised it stays in the record."""
    shown = f"{owner}: {text}" if owner and kind == "action_item" else text
    if due and due.casefold() not in text.casefold():
        shown = f"{shown} ({due})"
    return shown


def _sharing_most(text: str, lines: Sequence[NoteLine], at_least: int) -> NoteLine | None:
    """The line sharing the most of the text's words (the word check's measure), the earlier on
    a tie; None when no line shares `at_least` of them."""
    best: NoteLine | None = None
    most = at_least - 1
    for line in lines:
        shared = shared_words(text, line.text)
        if shared > most:
            best, most = line, shared
    return best


def user_quote(
    text: str, citations: Sequence[str], lines: Sequence[NoteLine]
) -> dict[str, str] | None:
    """The owner's line a point that cites their notes rests on (RB40, RB61): a line linked to
    one the point cites; else a typed line that shares its words, and only then a long paste
    (context: it shares more words by its length, and usually sits first). Within each, the line
    sharing the most of the point's words, the earlier on a tie. None when the point cites no
    notes, or nothing is linked to it and no line shares a word (kept by its meaning alone)."""
    if "user" not in citations:
        return None
    cited = set(citations)
    linked = [line for line in lines if any(uid in cited for uid, _ in line.aligned)]
    typed = [line for line in lines if not line.is_context]
    pasted = [line for line in lines if line.is_context]
    for pool, at_least in ((linked, 0), (typed, 1), (pasted, 1)):  # a link needs no shared word
        best = _sharing_most(text, pool, at_least)
        if best is not None:
            return {"id": best.id, "text": best.text}
    return None


def point_view(
    text: str, citations: Sequence[str], starts: Mapping[str, int], lines: Sequence[NoteLine]
) -> dict[str, Any]:
    """A note's or an answer's point: its time tabs (the lines it cites that are still there),
    and the owner's line it quotes when it cites their notes."""
    view: dict[str, Any] = {
        "text": text,
        "citations": [{"utterance_id": c, "start_ms": starts[c]} for c in citations if c in starts],
    }
    quote = user_quote(text, citations, lines)
    if quote is not None:
        view["user_quote"] = quote
    return view


def note_view(
    note: StoredNote,
    utterances: Sequence[Utterance],
    items: Sequence[StoredItem] = (),
    *,
    lines: Sequence[NoteLine] = (),
    names: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """The summary, then the template's sections in order: the note's own points, and in the
    sections the records fill, the generation's items (a dismissed one is left out). An older
    note kept its lists as points, so those still show. A point that cites the owner's notes
    carries the typed line it quotes (`lines`, in the pad's order). A record's owner shows as
    the person it stands for (`names`), in the record and at the start of a task's text (C3)."""
    try:
        known = load_template(note.template).sections
    except KeyError:
        known = ()
    titles = {SUMMARY: "Summary", **{s.id: s.title for s in known}}
    starts = {u.id: u.start_ms for u in utterances}

    def point(text: str, citations: Sequence[str]) -> dict[str, Any]:
        return point_view(text, citations, starts, lines)

    blocks: dict[str, list[dict[str, Any]]] = {}
    for block in note.blocks:
        blocks.setdefault(block.section, []).append(point(block.text, block.citations))
    for item in items:
        if item.status == "dismissed":
            continue
        owner = None if item.owner is None else (names or {}).get(item.owner, item.owner)
        shown = item_text(item.kind, owner, item.text, item.due)
        blocks.setdefault(ITEM_SECTIONS[item.kind], []).append(
            point(shown, item.citations)
            | {
                "item": {
                    "id": item.id,
                    "kind": item.kind,
                    "status": item.status,
                    "owner": owner,
                    "due": item.due,
                    "remind_at": item.remind_at,
                },
            }
        )
    order = [SUMMARY, *(s.id for s in known)]
    order += [sid for sid in blocks if sid not in order]  # a section the template doesn't name
    sections = [
        {
            "id": sid,
            "title": titles.get(sid) or sid.replace("_", " ").capitalize(),
            "blocks": blocks[sid],
        }
        for sid in order
        if blocks.get(sid)
    ]
    view: dict[str, Any] = {
        "model": note.model,
        "sections": sections,
        "dropped": note.dropped_claims,
    }
    by_kind = {str(k): s for k, s in ITEM_SECTIONS.items()}  # a list's section, by its kind
    lists = [
        titles.get(by_kind[k]) or by_kind[k].replace("_", " ").capitalize()  # as sections are named
        for k in note.missing.kinds
        if k in by_kind
    ]
    if lists or note.missing.parts:  # what couldn't be made: said, with a way to try again
        view["missing"] = {
            "lists": lists,
            "parts": [{"start_ms": start, "end_ms": end} for start, end in note.missing.parts],
        }
    return view


def question_view(
    question: StoredQuestion, starts: Mapping[str, int], lines: Sequence[NoteLine] = ()
) -> dict[str, Any]:
    """An Ask question and its answer. Its points are drawn as a note's are: one that cites the
    owner's notes quotes the typed line it rests on (`lines`, in the pad's order)."""
    view: dict[str, Any] = {
        "id": question.id,
        "text": question.text,
        "asked_at": question.asked_at,
        "state": question.state,
        "points": [point_view(p.text, p.citations, starts, lines) for p in question.points],
        "excerpt": question.excerpt,
    }
    if question.state == "failed":
        view["reason"] = question.reason
    if question.state == "answered" and question.model is not None:
        view["model"] = question.model
    return view


def note_line_view(line: NoteLine, started_at: int, starts: Mapping[str, int]) -> dict[str, Any]:
    """A typed line as the My notes tab reads it (RB2): when it was typed (epoch ms, and ms into
    the call), whether it was a long paste, and the transcript lines it is linked to, in the
    call's order (a line the transcript no longer has is left out)."""
    linked = sorted((starts[uid], uid) for uid, _ in line.aligned if uid in starts)
    at_ms = line.captured_at_ms
    return {
        "id": line.id,
        "text": line.text,
        "captured_at": None if at_ms is None else started_at + at_ms,
        "pasted": line.is_context,
        "captured_ms": at_ms,
        "phase": line.phase,
        "aligned": [{"utterance_id": uid, "start_ms": start} for start, uid in linked],
    }


def meeting_detail(conn: sqlite3.Connection, meeting_id: str) -> dict[str, Any] | None:
    """A meeting as its page shows it, and who its 1:1 was with (`with`, None until said)."""
    store = MeetingStore(conn)
    try:
        meeting = store.get_meeting(meeting_id)
    except KeyError:
        return None
    version = store.current_transcript_version(meeting_id)
    utterances = store.utterances(version) if version else []
    note = NoteStore(conn).current_note(meeting_id)
    starts = {u.id: u.start_ms for u in utterances}
    items = ItemStore(conn).for_generation(note.generation_id) if note is not None else []
    started_at = int(meeting["started_at"])
    lines = NotepadStore(conn).lines(meeting_id)
    person = SpeakerStore(conn).person_for(meeting_id)
    names = names_for(person)
    with_name = None if person is None else person.name
    return {
        "meeting": meeting_summary(
            {**meeting, "has_note": note is not None, "with_name": with_name}
        ),
        "with": None if person is None else {"id": person.id, "name": person.name},
        "utterances": [utterance_view(u, names) for u in utterances],
        "note": (
            None if note is None else note_view(note, utterances, items, lines=lines, names=names)
        ),
        "questions": [
            question_view(q, starts, lines) for q in QuestionStore(conn).for_meeting(meeting_id)
        ],
        "notes": [note_line_view(line, started_at, starts) for line in lines],
    }


def clean_title(title: str) -> str | None:
    cleaned = " ".join(title.split())
    return cleaned if 1 <= len(cleaned) <= MAX_TITLE else None


def meeting_list(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every meeting, newest first, each with who its 1:1 was with."""
    named = {mid: person.name for mid, person in SpeakerStore(conn).people_by_meeting().items()}
    return [
        meeting_summary({**row, "with_name": named.get(row["id"])})
        for row in MeetingStore(conn).list_meetings()
    ]
