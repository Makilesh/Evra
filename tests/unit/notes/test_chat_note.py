"""A talk's note: the chat copied into a transcript, whose idea each point was, and its tasks."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from evra.assistant.grounded import note_evidence
from evra.config import LlmSettings
from evra.notes.chat_copy import LINE_WORDS, NoTalk, copy_chat, note_of_chat, split_lines
from evra.notes.job import SavedNote, write_and_save
from evra.notes.templates import load_template
from evra.services.views import meeting_detail
from evra.store.chats import ChatStore
from evra.store.db import connect
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore, now_ms
from evra.store.migrate import migrate
from evra.store.notes import SUGGESTIONS, NoteStore
from evra.store.tasks import TaskStore, Timing
from tests.unit.notes.fakes import FakeProvider

NONE = '{"items":[]}'
YES = '{"words":"Yes, let\'s do that","answer":"yes"}'
WEEK = "You could ask for a week more."


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    yield conn
    conn.close()


def _chat(conn: sqlite3.Connection, *turns: tuple[str, str]) -> tuple[str, list[str]]:
    """A talk of (what the owner said, what Evra said); its id, and its messages' ids."""
    chats = ChatStore(conn)
    chat = chats.create(mode="general", title="The launch")
    ids: list[str] = []
    for asked, answered in turns:
        ids.append(
            chats.add(
                chat.id, role="user", mode="general", state="sent", text=asked, spoken_ms=2000
            ).id
        )
        ids.append(
            chats.add(
                chat.id,
                role="assistant",
                mode="general",
                state="answered" if answered else "skipped",
                text=answered,
                spoken_ms=1000,
            ).id
        )
    return chat.id, ids


def _step(text: str, *cited: int, due: str | None = None, owner: str | None = "You") -> str:
    item = {
        "text": text,
        "owner": owner,
        "due": due,
        "confidence": 0.9,
        "citations": [f"u:{n}" for n in cited],
    }
    return json.dumps({"items": [item]})


def _decision(text: str, *cited: int) -> str:
    item = {"statement": text, "made_by": "You", "citations": [f"u:{n}" for n in cited]}
    return json.dumps({"items": [item]})


def _draft(**sections: list[tuple[str, int]]) -> str:
    def bullets(points: list[tuple[str, int]]) -> list[dict[str, Any]]:
        return [{"text": text, "citations": [f"u:{n}"]} for text, n in points]

    summary = bullets(sections.pop("summary", []))
    rows = [{"section_id": s, "title": s, "bullets": bullets(p)} for s, p in sections.items()]
    return json.dumps({"summary": summary, "sections": rows})


def _write(
    conn: sqlite3.Connection,
    chat_id: str,
    *more: str,
    draft: str | None = None,
    steps: str = NONE,
    decisions: str = NONE,
    questions: str = NONE,
) -> tuple[str, SavedNote]:
    """The chat's note from these replies: A1, A4, A5, A6, then `more` (A29)."""
    meeting_id = copy_chat(conn, chat_id)
    store = MeetingStore(conn)
    version_id = store.current_transcript_version(meeting_id)
    assert version_id is not None
    first = conn.execute("SELECT text FROM utterance ORDER BY seq").fetchone()["text"]
    draft = draft or _draft(working_out=[(first, 1)])
    saved = write_and_save(
        conn,
        meeting=store.get_meeting(meeting_id),
        version_id=version_id,
        utterances=store.utterances(version_id),
        template=load_template("solo"),
        provider=FakeProvider([draft, steps, decisions, questions, *more]),
        model="fake:1b",
        settings=LlmSettings(),
    )
    return meeting_id, saved


def _shown(conn: sqlite3.Connection, meeting_id: str) -> dict[str, list[str]]:
    detail = meeting_detail(conn, meeting_id)
    assert detail is not None and detail["note"] is not None
    return {s["title"]: [b["text"] for b in s["blocks"]] for s in detail["note"]["sections"]}


OURS = "Evra's suggestions (not agreed)"


# --- the copy ------------------------------------------------------------------------------------


def test_lines_are_cut_at_sentence_ends() -> None:
    long = " ".join(["word"] * (LINE_WORDS + 5)) + "."
    assert split_lines(f"One. Two?\n\n{long}") == [
        "One. Two?",
        " ".join(["word"] * 40),
        "word word word word word.",
    ]


def test_the_chat_is_copied_with_evra_as_the_other_speaker(conn: sqlite3.Connection) -> None:
    chat_id, ids = _chat(conn, ("The launch date worries me.", WEEK), ("Go on.", ""))
    meeting_id = copy_chat(conn, chat_id)
    detail = meeting_detail(conn, meeting_id)
    assert detail is not None and detail["meeting"]["talk"] is True
    assert detail["meeting"]["title"] == "The launch"
    assert [(u["id"], u["speaker"]) for u in detail["utterances"]] == [
        (f"{ids[0]}-0", "You"),
        (f"{ids[1]}-0", "Evra"),
        (f"{ids[2]}-0", "You"),  # the skipped answer is left out
    ]
    assert [u["start_ms"] for u in detail["utterances"]] == [0, 3000, 5000]
    assert detail["meeting"]["duration_ms"] == 7000


def test_an_answer_given_again_is_copied_once(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(conn, ("Why?", "Because."))
    ChatStore(conn).add(chat_id, role="assistant", mode="general", state="answered", text="Again.")
    copy_chat(conn, chat_id)
    texts = [r["text"] for r in conn.execute("SELECT text FROM utterance ORDER BY seq")]
    assert texts == ["Why?", "Again."]


def test_copying_again_keeps_the_meeting_and_its_lines_ids(conn: sqlite3.Connection) -> None:
    chat_id, ids = _chat(conn, ("The launch worries me.", WEEK))
    first = copy_chat(conn, chat_id)
    began = MeetingStore(conn).get_meeting(first)["started_at"]
    ChatStore(conn).add(chat_id, role="user", mode="general", state="sent", text="More.")
    assert copy_chat(conn, chat_id) == first == note_of_chat(conn, chat_id)
    assert MeetingStore(conn).get_meeting(first)["started_at"] == began
    found = [r["id"] for r in conn.execute("SELECT id FROM utterance ORDER BY seq")]
    assert found[:2] == [f"{ids[0]}-0", f"{ids[1]}-0"] and len(found) == 3


def test_a_chat_with_no_talk_has_no_note(conn: sqlite3.Connection) -> None:
    chats = ChatStore(conn)
    chat = chats.create(mode="general", title="t")
    chats.add(chat.id, role="user", mode="general", state="sent", text="Typed.")
    with pytest.raises(NoTalk):
        copy_chat(conn, chat.id)
    assert conn.execute("SELECT COUNT(*) FROM meeting").fetchone()[0] == 0


def test_deleting_the_chat_keeps_its_note(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(conn, ("The launch date worries me.", WEEK))
    meeting_id, _ = _write(conn, chat_id)
    assert ChatStore(conn).delete(chat_id)
    assert "What you were working out" in _shown(conn, meeting_id)


def test_an_answer_emptied_with_its_meeting_takes_its_lines_and_points(
    conn: sqlite3.Connection,
) -> None:
    chat_id, ids = _chat(conn, ("The launch date worries me.", WEEK))
    draft = _draft(
        working_out=[("You worry about the launch date", 1)],
        evra_suggestions=[("Ask for a week more", 2)],
    )
    meeting_id, _ = _write(conn, chat_id, draft=draft)
    assert OURS in _shown(conn, meeting_id)
    ChatStore(conn).update(ids[1], state="removed", text="")
    assert OURS not in _shown(conn, meeting_id)
    texts = [r["text"] for r in conn.execute("SELECT text FROM utterance ORDER BY seq")]
    assert texts == ["The launch date worries me.", ""]


# --- whose idea it was ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("reply", "check", "agreed"),
    [
        ("Yes, let's do that.", [YES], True),
        ("Yes, let's do that.", ['{"words":"","answer":"no"}'], False),
        ("Yes, let's do that.", ["not json"], False),
        ("Hm, maybe.", ['{"words":"maybe","answer":"yes"}'], False),
        ("I'll think about it.", ['{"words":"I\'ll think about it","answer":"yes"}'], False),
        ("Interesting.", ['{"words":"Yes, do it","answer":"yes"}'], False),  # words nobody said
        ("Interesting.", ['{"words":"","answer":"yes"}'], False),
    ],
)
def test_an_idea_of_evras_needs_a_clear_yes(
    conn: sqlite3.Connection, reply: str, check: list[str], agreed: bool
) -> None:
    chat_id, _ = _chat(conn, ("The launch date worries me.", WEEK), (reply, "Right."))
    steps = _step("Ask for a week more", 2, 3)
    meeting_id, _ = _write(conn, chat_id, *check, steps=steps)
    shown = _shown(conn, meeting_id)
    assert shown.get("Next steps") == (["You: Ask for a week more"] if agreed else None)
    assert shown.get(OURS) == (None if agreed else ["Ask for a week more"])
    promised = [p.text for p in ItemStore(conn).open_promises()]
    assert promised == (["Ask for a week more"] if agreed else [])


def test_evras_line_alone_is_never_the_owners(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(conn, ("The launch date worries me.", WEEK), ("Anyway, lunch.", "Sure."))
    draft = _draft(
        summary=[("Ask for a week more", 2)],
        where_you_got_to=[("A week more would help", 2)],
        working_out=[("The launch date worries You", 1)],
    )
    decisions = _decision("Ask for a week more", 2)
    questions = json.dumps(
        {
            "items": [
                {
                    "question": "Could you ask for a week more?",
                    "raised_by": None,
                    "citations": ["u:2"],
                }
            ]
        }
    )
    meeting_id, _ = _write(conn, chat_id, draft=draft, decisions=decisions, questions=questions)
    shown = _shown(conn, meeting_id)
    assert set(shown) == {"What you were working out", OURS}


def test_the_owners_own_idea_needs_no_check(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(conn, ("I'll ask for a week more.", "Good. Ask for a week more, then."))
    meeting_id, _ = _write(conn, chat_id, steps=_step("Ask for a week more", 1))
    assert _shown(conn, meeting_id)["Next steps"] == ["You: Ask for a week more"]


@pytest.mark.parametrize(
    ("reply", "check", "owners"),
    [
        ("I won't ask for a week more.", "not asked", True),
        ("No, I don't want that.", '{"words":"No, I don\'t want that","answer":"yes"}', True),
        ("I don't know about that.", '{"words":"","answer":"no"}', False),
        ("Hm.", '{"words":"","answer":"no"}', False),
    ],
)
def test_the_owners_no_to_evras_idea_is_their_decision(
    conn: sqlite3.Connection, reply: str, check: str, owners: bool
) -> None:
    chat_id, _ = _chat(conn, ("The launch date worries me.", WEEK), (reply, "Right."))
    draft = _draft(working_out=[("The launch date worries You", 1)])
    meeting_id, _ = _write(
        conn, chat_id, check, draft=draft, decisions=_decision("Don't ask for a week more", 2, 3)
    )
    shown = _shown(conn, meeting_id)
    assert shown.get("Decisions") == (["Don't ask for a week more"] if owners else None)
    assert OURS not in shown  # it suggested the opposite


def test_the_owners_no_said_first_is_not_a_yes(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(
        conn,
        ("I don't want to raise prices.", "Why not raise prices by five percent?"),
        ("Interesting.", "Is it?"),
    )
    no = '{"words":"","answer":"no"}'
    meeting_id, _ = _write(conn, chat_id, no, steps=_step("Raise prices by five percent", 1, 2))
    assert "Next steps" not in _shown(conn, meeting_id)


def test_an_idea_repeated_as_a_question_is_still_evras(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(conn, ("It's late.", WEEK), ("Ask for a week more?", "Yes."))
    no = '{"words":"","answer":"no"}'
    meeting_id, _ = _write(conn, chat_id, no, steps=_step("Ask for a week more", 3))
    assert "Next steps" not in _shown(conn, meeting_id)


def test_an_idea_agreed_to_is_not_listed_as_a_suggestion_too(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(conn, ("The launch date worries me.", WEEK), ("Yes, let's do that.", "Ok."))
    draft = _draft(
        working_out=[("The launch date worries You", 1)],
        evra_suggestions=[("Ask the client for a week more on Monday", 2), ("Will you?", 2)],
    )
    steps = _step("Ask for a week more", 2, 3)
    meeting_id, _ = _write(conn, chat_id, YES, draft=draft, steps=steps)
    shown = _shown(conn, meeting_id)
    assert shown["Next steps"] == ["You: Ask for a week more"] and OURS not in shown


def test_a_task_is_never_evras_and_a_named_person_shows(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(conn, ("Priya will book the room.", "I will look for a cake."))
    steps = json.loads(_step("Book the room", 1, owner="Priya"))["items"]
    steps += json.loads(_step("Look for a cake", 2, owner="Evra"))["items"]
    meeting_id, _ = _write(conn, chat_id, steps=json.dumps({"items": steps}))
    assert _shown(conn, meeting_id)["Next steps"] == ["Priya: Book the room"]
    assert [p.owner for p in ItemStore(conn).open_promises()] == ["Them"]


def test_my_meetings_never_reads_evras_suggestions(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(conn, ("The launch date worries me.", WEEK))
    draft = _draft(
        working_out=[("The launch date worries You", 1)],
        evra_suggestions=[("Ask for a week more", 2)],
    )
    _write(conn, chat_id, draft=draft)
    rows = MeetingStore(conn).list_meetings()
    evidence = note_evidence(conn, rows, "launch date worries", None)
    assert evidence is not None and "week more" not in evidence.text


# --- its tasks -----------------------------------------------------------------------------------


def _saved(conn: sqlite3.Connection, chat_id: str, answer_id: str, text: str) -> str:
    timing = Timing(due="by Friday", remind_at=now_ms() + 10**8)
    return TaskStore(conn).add(text=text, timing=timing, chat_id=chat_id, message_id=answer_id).id


def test_a_task_saved_in_the_chat_is_the_one_that_counts(conn: sqlite3.Connection) -> None:
    chat_id, ids = _chat(conn, ("I'll send Priya the quote by Friday.", "Good."))
    task_id = _saved(conn, chat_id, ids[1], "Send Priya the quote")
    steps = _step("Send the quote to Priya", 1, due="by Friday")
    meeting_id, _ = _write(conn, chat_id, steps=steps)
    assert ItemStore(conn).open_promises() == []  # not listed twice
    assert [t.id for t in TaskStore(conn).open()] == [task_id]
    detail = meeting_detail(conn, meeting_id)
    assert detail is not None
    [item] = [b["item"] for s in detail["note"]["sections"] for b in s["blocks"] if b.get("item")]
    assert item["remind_at"] is not None
    assert ItemStore(conn).set_status(item["id"], "done")
    assert TaskStore(conn).get(task_id).status == "done"
    _write(conn, chat_id, steps=steps)  # written again: still that one, still ticked
    assert TaskStore(conn).open() == [] and ItemStore(conn).open_promises() == []


def test_a_task_taken_back_does_not_come_back(conn: sqlite3.Connection) -> None:
    chat_id, ids = _chat(conn, ("I'll send Priya the quote by Friday.", "Good."))
    store = TaskStore(conn)
    assert store.undo(_saved(conn, chat_id, ids[1], "Send Priya the quote"))
    assert store.of_message(ids[1]) == []
    meeting_id, _ = _write(conn, chat_id, steps=_step("Send Priya the quote", 1, due="by Friday"))
    assert "Next steps" not in _shown(conn, meeting_id)
    assert store.open() == [] and ItemStore(conn).open_promises() == []
    ChatStore(conn).delete(chat_id)
    assert conn.execute("SELECT text FROM task").fetchone()["text"] == ""


def test_a_step_with_a_time_to_come_becomes_one_task(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(conn, ("Priya will call the bank tomorrow at 10.", "Good."))
    steps = _step("Call the bank", 1, due="tomorrow at 10", owner="Priya")
    for _ in range(2):  # written again: still one
        _write(conn, chat_id, steps=steps)
        [task] = TaskStore(conn).open()
        assert (task.text, task.who, task.chat_id) == ("Call the bank", "Priya", chat_id)
        assert task.remind_at is not None and task.remind_at > now_ms()


def test_a_due_day_is_read_from_the_day_it_was_said(conn: sqlite3.Connection) -> None:
    chat_id, ids = _chat(conn, ("The launch.", "Yes?"), ("I'll call Ben tomorrow.", "Good."))
    conn.execute(
        "UPDATE message SET created_at = ? WHERE id IN (?, ?)", (1_700_000_000_000, *ids[:2])
    )
    conn.execute("UPDATE message SET created_at = ? WHERE id = ?", (1_700_432_000_000, ids[2]))
    _write(conn, chat_id, steps=_step("Call Ben", 3, due="tomorrow"))
    [promise] = ItemStore(conn).open_promises()
    said = datetime.fromtimestamp(1_700_432_000).date()  # five days after the talk began
    assert promise.due_on == (said + timedelta(days=1)).isoformat()
    note = NoteStore(conn).current_note(promise.meeting_id or "")
    assert note is not None and not [b for b in note.blocks if b.section == SUGGESTIONS]


def test_a_step_is_another_task_when_it_says_something_else(conn: sqlite3.Connection) -> None:
    chat_id, ids = _chat(
        conn,
        ("I'll send the quote to Priya.", "You could send the contract to Priya too."),
        ("Maybe, I'm not sure.", "Fine."),
    )
    quote = _saved(conn, chat_id, ids[1], "Send the quote to Priya")
    steps = json.loads(_step("Send the contract to Priya", 2, 3))["items"]
    steps += json.loads(_step("Send the quote to Priya", 1))["items"]
    no = '{"words":"","answer":"no"}'
    meeting_id, _ = _write(conn, chat_id, no, steps=json.dumps({"items": steps}))
    assert _shown(conn, meeting_id)["Next steps"] == ["You: Send the quote to Priya (by Friday)"]
    [linked] = conn.execute("SELECT task_id FROM action_item").fetchall()
    assert linked["task_id"] == quote


def test_a_task_undone_and_said_again_counts(conn: sqlite3.Connection) -> None:
    chat_id, ids = _chat(conn, ("I'll call the bank.", "Good."), ("I'll call the bank.", "Good."))
    assert TaskStore(conn).undo(_saved(conn, chat_id, ids[1], "Call the bank"))
    again = _saved(conn, chat_id, ids[3], "Call the bank")
    _write(conn, chat_id, steps=_step("Call the bank", 1, 3))
    assert conn.execute("SELECT task_id FROM action_item").fetchone()["task_id"] == again


def test_a_task_from_the_note_is_known_in_the_chat_and_not_doubled(
    conn: sqlite3.Connection,
) -> None:
    chat_id, ids = _chat(conn, ("I'll send Priya the quote tomorrow at 10.", "Good."))
    _write(conn, chat_id, steps=_step("Send the quote to Priya", 1, due="tomorrow at 10"))
    store = TaskStore(conn)
    [task] = store.of_messages(ids, 5)
    assert task.message_id == ids[1]
    _write(conn, chat_id, steps=_step("Email Priya the quote", 1, due="tomorrow at 10"))
    assert [t.id for t in store.open()] == [task.id]


def test_what_someone_named_will_do_is_on_promises(conn: sqlite3.Connection) -> None:
    chat_id, _ = _chat(conn, ("Arjun's sending me the numbers.", "Good."))
    _write(conn, chat_id, steps=_step("Send the numbers", 1, owner="Arjun"))
    [promise] = ItemStore(conn).open_promises()
    assert (promise.owner, promise.who) == ("Them", "Arjun")
