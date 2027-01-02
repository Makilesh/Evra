"""The Assistant's conversations: kept in SQLite (ChatStore) or only in memory (MemoryChats)."""

import json
import sqlite3
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from evra.store.chats import Chats, ChatStore, MemoryChats, Summary
from evra.store.db import connect
from evra.store.migrate import migrate
from tools.assistant_fixture import FIXTURE, load_fixture


@pytest.fixture
def conn(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    c = connect(tmp_path / "evra.db")
    migrate(c)
    yield c
    c.close()


@pytest.fixture(params=["sqlite", "memory"])
def chats(request: pytest.FixtureRequest, conn: sqlite3.Connection) -> Chats:
    return ChatStore(conn) if request.param == "sqlite" else MemoryChats()


def test_saved_flag_tells_the_two_apart(conn: sqlite3.Connection) -> None:
    assert ChatStore(conn).create(mode="meetings", title="a").saved is True
    assert MemoryChats().create(mode="meetings", title="a").saved is False


def test_messages_keep_their_order(chats: Chats) -> None:
    chat = chats.create(mode="meetings", title="Plans")
    first = chats.add(chat.id, role="user", mode="meetings", state="sent", text="one")
    second = chats.add(chat.id, role="assistant", mode="meetings", state="asking", kind="answer")
    third = chats.add(chat.id, role="user", mode="general", state="sent", text="three")
    assert [m.position for m in (first, second, third)] == [0, 1, 2]
    got = chats.messages(chat.id)
    assert [m.id for m in got] == [first.id, second.id, third.id]
    assert got[1].kind == "answer" and got[2].mode == "general"
    assert chats.message(second.id) == second
    assert chats.get(chat.id).updated_at >= chat.updated_at


def test_unknown_ids_raise_key_error(chats: Chats) -> None:
    with pytest.raises(KeyError):
        chats.get("nope")
    with pytest.raises(KeyError):
        chats.message("nope")
    with pytest.raises(KeyError):
        chats.add("nope", role="user", mode="meetings", state="sent")


def test_update_refuses_unknown_fields(chats: Chats) -> None:
    chat = chats.create(mode="meetings", title="t")
    msg = chats.add(chat.id, role="assistant", mode="meetings", state="asking")
    with pytest.raises(ValueError):
        chats.update(msg.id, position=7)
    with pytest.raises(ValueError):
        chats.update(msg.id, chat_id="other")
    assert chats.message(msg.id) == msg


def test_update_keeps_every_field(chats: Chats) -> None:
    chat = chats.create(mode="meetings", title="t")
    msg = chats.add(chat.id, role="assistant", mode="meetings", state="asking")
    done = chats.update(
        msg.id,
        state="answered",
        text="the answer",
        answer={"claims": [{"text": "x", "n": 1}]},
        coverage={"meetings": 3},
        action={"kind": "none"},
        reason=None,
        model="gemma4:12b",
        prompt_version="v5",
        tokens_in=10,
        tokens_out=20,
        cached_tokens=5,
        seconds=1.5,
        dropped=2,
        meeting_ids=("m1", "m2"),
    )
    assert chats.message(msg.id) == done
    assert done.state == "answered" and done.text == "the answer"
    assert done.answer == {"claims": [{"text": "x", "n": 1}]}
    assert done.coverage == {"meetings": 3} and done.action == {"kind": "none"}
    assert (done.model, done.prompt_version) == ("gemma4:12b", "v5")
    assert (done.tokens_in, done.tokens_out, done.cached_tokens) == (10, 20, 5)
    assert done.seconds == 1.5 and done.dropped == 2
    assert set(done.meeting_ids) == {"m1", "m2"}
    again = chats.update(msg.id, meeting_ids=("m3",), answer=None)
    assert again.meeting_ids == ("m3",) and again.answer is None and again.text == "the answer"


def test_json_is_stored_compact(conn: sqlite3.Connection) -> None:
    store = ChatStore(conn)
    chat = store.create(mode="meetings", title="t")
    msg = store.add(chat.id, role="assistant", mode="meetings", state="answered")
    store.update(msg.id, answer={"a": [1, 2], "b": "c"})
    raw = conn.execute("SELECT answer_json FROM message WHERE id = ?", (msg.id,)).fetchone()[0]
    assert raw == '{"a":[1,2],"b":"c"}'


def test_rename_by_owner_wins(chats: Chats) -> None:
    chat = chats.create(mode="meetings", title="Auto")
    assert chat.title_set is False
    assert chats.rename(chat.id, "Auto 2", by_owner=False) is True
    assert chats.get(chat.id).title == "Auto 2" and not chats.get(chat.id).title_set
    assert chats.rename(chat.id, "Mine", by_owner=True) is True
    assert chats.get(chat.id).title_set is True
    assert chats.rename(chat.id, "Machine", by_owner=False) is False
    assert chats.get(chat.id).title == "Mine"
    assert chats.rename(chat.id, "Mine again", by_owner=True) is True
    assert chats.get(chat.id).title == "Mine again"


def test_set_mode_and_fold(chats: Chats) -> None:
    chat = chats.create(mode="meetings", title="t")
    assert chat.summaries == {"meetings": Summary(), "whole": Summary()}
    chats.set_mode(chat.id, "general")
    assert chats.get(chat.id).mode == "general"


def test_fold_is_kept(chats: Chats) -> None:
    chat = chats.create(mode="meetings", title="t")
    chats.fold(chat.id, "whole", "They talked about the budget.", 5)
    budget = Summary("They talked about the budget.", 5)
    assert chats.get(chat.id).summaries == {"meetings": Summary(), "whole": budget}
    chats.fold(chat.id, "meetings", "One promise.", 3)
    chats.fold(chat.id, "meetings", "Two promises.", 7)  # its own again, the other left alone
    want = {"meetings": Summary("Two promises.", 7), "whole": budget}
    assert chats.get(chat.id).summaries == want
    assert [c.summaries for c in chats.list()] == [want]


def test_a_stale_fold_changes_nothing(chats: Chats) -> None:
    chat = chats.create(mode="general", title="t")
    assert chats.fold(chat.id, "whole", "To five.", 5) is True
    assert chats.fold(chat.id, "whole", "To three.", 3) is False
    assert chats.get(chat.id).summaries["whole"] == Summary("To five.", 5)
    assert chats.fold(chat.id, "whole", "Shorter.", 5) is True  # the same turns, said shorter
    assert chats.fold(chat.id, "meetings", "Its own.", 1) is True  # the other's upto is its own
    assert chats.get(chat.id).summaries["whole"] == Summary("Shorter.", 5)


def test_list_newest_first(chats: Chats) -> None:
    older = chats.create(mode="meetings", title="older")
    time.sleep(0.003)
    newer = chats.create(mode="general", title="newer")
    assert [c.id for c in chats.list()] == [newer.id, older.id]
    time.sleep(0.003)
    chats.add(older.id, role="user", mode="meetings", state="sent", text="hi")
    assert [c.id for c in chats.list()] == [older.id, newer.id]


def test_delete_chat_deletes_its_messages(chats: Chats) -> None:
    chat = chats.create(mode="meetings", title="t")
    keep = chats.create(mode="meetings", title="keep")
    msg = chats.add(chat.id, role="user", mode="meetings", state="sent", text="q")
    other = chats.add(keep.id, role="user", mode="meetings", state="sent", text="q")
    assert chats.delete(chat.id) is True
    assert chats.delete(chat.id) is False
    with pytest.raises(KeyError):
        chats.get(chat.id)
    with pytest.raises(KeyError):
        chats.message(msg.id)
    assert chats.message(other.id).id == other.id
    assert [c.id for c in chats.list()] == [keep.id]


def test_delete_chat_removes_sources_in_sqlite(conn: sqlite3.Connection) -> None:
    store = ChatStore(conn)
    chat = store.create(mode="meetings", title="t")
    msg = store.add(chat.id, role="assistant", mode="meetings", state="answered")
    store.update(msg.id, meeting_ids=("m1",))
    store.fold(chat.id, "whole", "S", 0)
    store.delete(chat.id)
    assert conn.execute("SELECT COUNT(*) FROM message_meeting").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM message").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM conversation_summary").fetchone()[0] == 0


def test_interrupted_marks_asking_and_streaming(conn: sqlite3.Connection) -> None:
    store = ChatStore(conn)
    chat = store.create(mode="meetings", title="t")
    states = ("sent", "asking", "streaming", "answered")
    made = [store.add(chat.id, role="assistant", mode="meetings", state=s) for s in states]  # type: ignore[arg-type]
    assert store.interrupted() == 2
    got = [store.message(m.id) for m in made]
    assert [m.state for m in got] == ["sent", "failed", "failed", "answered"]
    assert [m.reason for m in got] == [None, "interrupted", "interrupted", None]
    assert store.interrupted() == 0


def test_spoken_ms_is_kept(chats: Chats) -> None:
    chat = chats.create(mode="general", title="t")
    typed = chats.add(chat.id, role="user", mode="general", state="sent", text="typed")
    said = chats.add(
        chat.id, role="user", mode="general", state="sent", text="said", spoken_ms=1200
    )
    answer = chats.add(chat.id, role="assistant", mode="general", state="asking", spoken_ms=0)
    assert [m.spoken_ms for m in (typed, said, answer)] == [None, 1200, 0]
    cut = chats.update(answer.id, state="cut", text="What had sounded.", spoken_ms=800)
    assert (cut.state, cut.text, cut.spoken_ms) == ("cut", "What had sounded.", 800)
    assert chats.messages(chat.id) == [typed, said, cut]


def test_a_restart_skips_a_talks_unfinished_answer(conn: sqlite3.Connection) -> None:
    """Told by the answer's own spoken_ms: one typed after the owner's spoken words still fails."""
    store = ChatStore(conn)
    chat = store.create(mode="general", title="t")
    store.add(chat.id, role="user", mode="general", state="sent", text="said", spoken_ms=900)
    asking = store.add(chat.id, role="assistant", mode="general", state="asking", spoken_ms=0)
    speaking = store.add(
        chat.id, role="assistant", mode="general", state="streaming", text="half", spoken_ms=0
    )
    done = store.add(
        chat.id, role="assistant", mode="general", state="cut", text="Said.", spoken_ms=700
    )
    typed = store.add(chat.id, role="assistant", mode="general", state="streaming", text="half")
    assert store.interrupted() == 3
    got = [store.message(m.id) for m in (asking, speaking, done, typed)]
    assert [(m.state, m.text, m.reason) for m in got] == [
        ("skipped", "", None),
        ("skipped", "", None),
        ("cut", "Said.", None),
        ("failed", "half", "interrupted"),
    ]


def test_memory_chats_never_touch_disk(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    mem = MemoryChats()
    chat = mem.create(mode="general", title="t")
    mem.add(chat.id, role="user", mode="general", state="sent", text="secret")
    assert list(tmp_path.iterdir()) == []


def test_deleting_a_meeting_removes_answers_that_used_it(conn: sqlite3.Connection) -> None:
    ids = load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))
    m1, m2 = ids["m1"], ids["m2"]
    store = ChatStore(conn)
    chat = store.create(mode="meetings", title="t")
    question = store.add(chat.id, role="user", mode="meetings", state="sent", text="what?")
    cites_both = store.add(chat.id, role="assistant", mode="meetings", state="answered")
    store.update(
        cites_both.id,
        text="yes",
        answer={"a": 1},
        coverage={"c": 1},
        action={"x": 1},
        meeting_ids=(m1,),
    )
    cites_other = store.add(chat.id, role="assistant", mode="meetings", state="answered")
    store.update(cites_other.id, text="fine", answer={"a": 2}, meeting_ids=(m2,))

    conn.execute("DELETE FROM meeting WHERE id = ?", (m1,))

    gone = store.message(cites_both.id)
    assert gone.state == "removed" and gone.text == ""
    assert gone.answer is None and gone.coverage is None and gone.action is None
    assert gone.meeting_ids == ()
    assert store.message(question.id) == question
    kept = store.message(cites_other.id)
    assert kept.state == "answered" and kept.text == "fine" and kept.answer == {"a": 2}
    assert kept.meeting_ids == (m2,)
