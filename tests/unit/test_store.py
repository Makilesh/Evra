import sqlite3
from pathlib import Path

import pytest

from evra.store.db import connect
from evra.store.migrate import Migration, bundled_migrations, current_version, migrate

EXPECTED_TABLES = {
    "meeting",
    "audio_segment",
    "gap",
    "transcript_version",
    "utterance",
    "person",
    "voiceprint",
    "speaker",
    "note_block",
    "generation",
    "output_block",
    "action_item",
    "decision",
    "open_question",
    "topic",
    "job",
    "question",
    "brief",
    "conversation",
    "conversation_summary",
    "message",
    "message_meeting",
    "instruction",
    "document",
    "chunk",
    "chunk_fts",
    "chunk_fts_data",
    "chunk_fts_idx",
    "chunk_fts_docsize",
    "chunk_fts_config",
    "task",
    "reminder",
}


def _tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {r[0] for r in rows}


def test_fresh_database_gets_phase1_schema(tmp_path: Path) -> None:
    conn = connect(tmp_path / "evra.db")
    assert migrate(conn) == 10
    assert current_version(conn) == 10
    assert _tables(conn) == EXPECTED_TABLES
    indexes = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    assert {
        "utt_meeting",
        "job_ready",
        "question_meeting",
        "action_item_status",
        "brief_person",
    } <= indexes
    columns = {r["name"] for r in conn.execute("PRAGMA table_info(action_item)")}
    assert "status_changed_at" in columns


def test_migrations_through_0005(tmp_path: Path) -> None:
    conn = connect(tmp_path / "evra.db")
    assert migrate(conn) == 10
    columns = {r["name"] for r in conn.execute("PRAGMA table_info(action_item)")}
    assert "due_on" in columns
    conn.execute(
        "INSERT INTO meeting (id, title, started_at, mode, situation, template, state,"
        " created_at, updated_at) VALUES ('m1', 't', 1, 'one_on_one', 'x', 'x', 'done', 1, 1)"
    )
    conn.execute(
        "INSERT INTO conversation (id, created_at, updated_at, title, mode)"
        " VALUES ('c1', 1, 1, 'q', 'meetings')"
    )
    conn.execute(
        "INSERT INTO message (id, conversation_id, position, created_at, role, mode, state,"
        " text, answer_json) VALUES ('a1', 'c1', 1, 1, 'assistant', 'meetings', 'answered',"
        " 'words', '{}')"
    )
    conn.execute("INSERT INTO message_meeting (message_id, meeting_id) VALUES ('a1', 'm1')")
    conn.execute("DELETE FROM meeting WHERE id = 'm1'")
    row = conn.execute("SELECT state, text, answer_json FROM message WHERE id = 'a1'").fetchone()
    assert (row["state"], row["text"], row["answer_json"]) == ("removed", "", None)
    assert conn.execute("SELECT COUNT(*) FROM message_meeting").fetchone()[0] == 0


def test_a_note_saved_before_0006_reads_as_complete(tmp_path: Path) -> None:
    """0006 keeps what a note left out; a note written before it has no gaps on record."""
    from evra.store.notes import Missing, NoteStore

    conn = connect(tmp_path / "evra.db")
    migrate(conn, bundled_migrations()[:5])
    conn.execute(
        "INSERT INTO meeting (id, title, started_at, mode, situation, template, state,"
        " created_at, updated_at) VALUES ('m1', 't', 1, 'one_on_one', 'x', 'x', 'ready', 1, 1)"
    )
    conn.execute(
        "INSERT INTO generation (id, meeting_id, created_at, llm_provider, llm_model,"
        " prompt_version, template, transcript_version_id, dropped_claims, is_current)"
        " VALUES ('g1', 'm1', 1, 'ollama', 'gemma4:12b', 'a0-v1', 'one_on_one', 'v1', 2, 1)"
    )
    assert migrate(conn) == 10
    note = NoteStore(conn).current_note("m1")
    assert note is not None and (note.dropped_claims, note.missing) == (2, Missing())


def test_0008_keeps_every_chat_as_typed(tmp_path: Path) -> None:
    """0008 adds how long a message was spoken; one from before it was typed (NULL)."""
    from evra.store.chats import ChatStore, Summary

    conn = connect(tmp_path / "evra.db")
    migrate(conn, bundled_migrations()[:7])
    conn.execute(
        "INSERT INTO meeting (id, title, started_at, mode, situation, template, state,"
        " created_at, updated_at) VALUES ('m1', 't', 1, 'one_on_one', 'x', 'x', 'ready', 1, 1)"
    )
    conn.execute(
        "INSERT INTO conversation (id, created_at, updated_at, title, mode, summary, summary_upto)"
        " VALUES ('c1', 1, 1, 'q', 'general', 'So far.', 1), ('c2', 1, 1, 'q', 'general', '', -1)"
    )
    conn.executemany(
        "INSERT INTO message (id, conversation_id, position, created_at, role, mode, state, text,"
        " answer_json) VALUES (?, 'c1', ?, 1, ?, ?, ?, ?, ?)",
        [
            ("q1", 0, "user", "meetings", "sent", "who?", None),
            ("a1", 1, "assistant", "meetings", "answered", "", '{"points":[{"text":"Priya"}]}'),
            ("q2", 2, "user", "general", "sent", "news?", None),
            ("a2", 3, "assistant", "general", "answered", "Rain [1].", '{"sources":[{"n":1}]}'),
        ],
    )
    conn.execute("INSERT INTO message_meeting (message_id, meeting_id) VALUES ('a1', 'm1')")
    before = [dict(r) for r in conn.execute("SELECT * FROM message ORDER BY position")]
    others = (
        "SELECT name, sql FROM sqlite_master WHERE name NOT IN ('message', 'conversation')"
        " AND tbl_name != 'conversation_summary' ORDER BY name"
    )
    schema = [tuple(r) for r in conn.execute(others)]

    assert migrate(conn, bundled_migrations()[:8]) == 8

    after = [dict(r) for r in conn.execute("SELECT * FROM message ORDER BY position")]
    assert after == [{**row, "spoken_ms": None} for row in before]
    assert [tuple(r) for r in conn.execute(others)] == schema  # indexes and triggers too
    columns = {r["name"] for r in conn.execute("PRAGMA table_info(conversation)")}
    assert columns >= {"summary", "summary_upto"}  # unused, for an older version
    kept = Summary("So far.", 1)
    assert ChatStore(conn).get("c1").summaries == {"meetings": kept, "whole": kept}
    assert ChatStore(conn).get("c2").summaries == {"meetings": Summary(), "whole": Summary()}
    messages = ChatStore(conn).messages("c1")
    assert [m.spoken_ms for m in messages] == [None] * 4
    assert messages[1].meeting_ids == ("m1",) and messages[3].answer == {"sources": [{"n": 1}]}
    conn.execute("DELETE FROM meeting WHERE id = 'm1'")
    assert ChatStore(conn).message("a1").state == "removed"
    conn.execute("DELETE FROM conversation WHERE id = 'c1'")
    assert conn.execute("SELECT COUNT(*) FROM message").fetchone()[0] == 0


@pytest.mark.parametrize(
    "after", ["CREATE TABLE conversation_summary", "INSERT INTO conversation_summary"]
)
def test_0008_failing_half_way_keeps_the_summaries(tmp_path: Path, after: str) -> None:
    conn = connect(tmp_path / "evra.db")
    done = bundled_migrations()
    migrate(conn, done[:7])
    conn.execute(
        "INSERT INTO conversation (id, created_at, updated_at, title, mode, summary, summary_upto)"
        " VALUES ('c1', 1, 1, 'q', 'general', 'So far.', 1)"
    )
    sql = done[7].sql
    at = sql.index(";", sql.index(after)) + 1
    broken = Migration(8, "talk", sql[:at] + "INSERT INTO no_such_table VALUES (1);" + sql[at:])
    with pytest.raises(sqlite3.OperationalError, match="no_such_table"):
        migrate(conn, [broken])
    assert current_version(conn) == 7 and "conversation_summary" not in _tables(conn)
    row = conn.execute("SELECT summary, summary_upto FROM conversation").fetchone()
    assert tuple(row) == ("So far.", 1)
    assert migrate(conn) == 10  # and the next start can still do it


def _with_a_folded_chat(path: Path) -> sqlite3.Connection:
    """A database from before 0008, brought up to it."""
    conn = connect(path)
    migrate(conn, bundled_migrations()[:7])
    conn.execute(
        "INSERT INTO conversation (id, created_at, updated_at, title, mode, summary, summary_upto)"
        " VALUES ('c1', 1, 1, 'q', 'general', 'So far.', 1)"
    )
    assert migrate(conn) == 10
    return conn


def test_the_version_before_0008_still_reads_and_writes_the_chats(tmp_path: Path) -> None:
    """The SQL is that version's own (`store/chats.py` at f60f2d7), and the columns it read."""
    from evra.store.chats import ChatStore

    conn = _with_a_folded_chat(tmp_path / "evra.db")
    ChatStore(conn).fold("c1", "whole", "Later.", 3)
    made = ChatStore(conn).create(mode="general", title="Talk").id
    assert migrate(conn, bundled_migrations()[:7]) == 10  # it finds nothing to do, and starts
    rows = conn.execute(
        "SELECT * FROM conversation ORDER BY updated_at DESC, rowid DESC"
    ).fetchall()
    read = ("id", "created_at", "updated_at", "title", "title_set", "mode")
    assert all(row[name] is not None for row in rows for name in read)
    assert [(r["id"], r["summary"], r["summary_upto"]) for r in rows] == [
        (made, "", -1),
        ("c1", "So far.", 1),
    ]
    conn.execute(
        "INSERT INTO message (id, conversation_id, position, created_at, role, mode, kind,"
        " state, text) VALUES (?, ?, (SELECT COALESCE(MAX(position) + 1, 0) FROM message"
        " WHERE conversation_id = ?), ?, ?, ?, ?, ?, ?)",
        ("q1", "c1", "c1", 1, "user", "general", None, "sent", "who?"),
    )
    conn.execute(
        "UPDATE conversation SET summary = ?, summary_upto = ? WHERE id = ?", ("New.", 2, "c1")
    )
    conn.execute("DELETE FROM conversation WHERE id = ?", ("c1",))


def test_a_database_that_lost_the_old_columns_still_starts(tmp_path: Path) -> None:
    """0008 dropped them for a day, on a development copy."""
    from evra.store.chats import ChatStore, Summary

    path = tmp_path / "evra.db"
    conn = _with_a_folded_chat(path)
    have = {r["name"] for r in conn.execute("PRAGMA table_info(conversation)")}
    for column in {"summary", "summary_upto"} & have:
        conn.execute(f"ALTER TABLE conversation DROP COLUMN {column}")
    conn.close()
    conn = connect(path)
    assert migrate(conn) == 10
    chats = ChatStore(conn)
    assert chats.list()[0].summaries["whole"] == Summary("So far.", 1)
    assert chats.fold("c1", "whole", "Later.", 3) and chats.create(mode="general", title="t")


def test_migrate_is_idempotent(tmp_path: Path) -> None:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    assert migrate(conn) == 10


def test_connection_pragmas(tmp_path: Path) -> None:
    conn = connect(tmp_path / "evra.db")
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 5000


def test_deleting_meeting_cascades_to_dependents(tmp_path: Path) -> None:
    conn = connect(tmp_path / "evra.db")
    migrate(conn)
    conn.execute(
        "INSERT INTO meeting (id, title, started_at, template, state, created_at, updated_at)"
        " VALUES ('m1', 'Sync', 0, 'one_on_one', 'ready', 0, 0)"
    )
    conn.execute(
        "INSERT INTO transcript_version (id, meeting_id, kind, model, created_at)"
        " VALUES ('v1', 'm1', 'live', 'parakeet', 0)"
    )
    conn.execute(
        "INSERT INTO utterance (id, version_id, meeting_id, seq, channel, start_ms, end_ms, text)"
        " VALUES ('u1', 'v1', 'm1', 0, 0, 0, 1000, 'hello')"
    )
    conn.execute(
        "INSERT INTO note_block (id, meeting_id, position, text, phase)"
        " VALUES ('n1', 'm1', 0, 'budget?', 'during')"
    )
    conn.execute("DELETE FROM meeting WHERE id = 'm1'")
    for table in ("transcript_version", "utterance", "note_block"):
        assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0


def test_failed_migration_rolls_back_and_keeps_version(tmp_path: Path) -> None:
    conn = connect(tmp_path / "evra.db")
    good = Migration(1, "good", "CREATE TABLE a (x INTEGER);")
    bad = Migration(2, "bad", "CREATE TABLE b (y INTEGER); THIS IS NOT SQL;")
    with pytest.raises(sqlite3.Error):
        migrate(conn, [good, bad])
    assert current_version(conn) == 1
    assert "b" not in _tables(conn)
    assert not conn.in_transaction


def test_reader_not_blocked_by_open_write_transaction(tmp_path: Path) -> None:
    db = tmp_path / "evra.db"
    writer = connect(db)
    migrate(writer)
    reader = connect(db)
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("INSERT INTO person (id, display_name) VALUES ('p1', 'Asha')")
    assert reader.execute("SELECT count(*) FROM person").fetchone()[0] == 0
    writer.execute("COMMIT")
    assert reader.execute("SELECT count(*) FROM person").fetchone()[0] == 1


def test_bundled_migrations_are_numbered_without_gaps() -> None:
    versions = [m.version for m in bundled_migrations()]
    assert versions == list(range(1, len(versions) + 1))
