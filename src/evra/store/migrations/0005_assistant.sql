-- 0005_assistant: the Assistant page's conversations, their messages, the meetings each answer
-- used, the owner's standing instructions (unused until step 2), and a promise's due date read as
-- a date. Source: docs/superpowers/specs/2026-12-01-assistant-page-design.md §6; keep BUILD.md §8.2
-- in step with it. summary and summary_upto hold the folded older turns (S20).
CREATE TABLE conversation (id TEXT PRIMARY KEY, created_at INTEGER NOT NULL, updated_at INTEGER NOT NULL,
  title TEXT NOT NULL, title_set INTEGER NOT NULL DEFAULT 0, mode TEXT NOT NULL,          -- meetings | general
  think INTEGER NOT NULL DEFAULT 0, summary TEXT NOT NULL DEFAULT '', summary_upto INTEGER NOT NULL DEFAULT -1);
CREATE TABLE message (id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
  position INTEGER NOT NULL, created_at INTEGER NOT NULL, role TEXT NOT NULL,             -- user | assistant
  mode TEXT NOT NULL, kind TEXT,                                                          -- see Task 8
  state TEXT NOT NULL,      -- sent|asking|streaming|answered|not_found|unchecked|stopped|failed|removed
  text TEXT NOT NULL DEFAULT '', answer_json TEXT, coverage_json TEXT, action_json TEXT, reason TEXT,
  llm_model TEXT, prompt_version TEXT, tokens_in INTEGER, tokens_out INTEGER, cached_tokens INTEGER,
  seconds REAL, dropped_claims INTEGER NOT NULL DEFAULT 0);
CREATE INDEX message_conversation ON message(conversation_id, position);
CREATE TABLE message_meeting (message_id TEXT NOT NULL REFERENCES message(id) ON DELETE CASCADE,
  meeting_id TEXT NOT NULL, PRIMARY KEY (message_id, meeting_id));
CREATE INDEX message_meeting_meeting ON message_meeting(meeting_id);
-- Deleting a meeting removes every answer that used it (spec §4, Decision 3); the question stays.
CREATE TRIGGER meeting_answers_removed BEFORE DELETE ON meeting BEGIN
  UPDATE message SET state = 'removed', text = '', answer_json = NULL, coverage_json = NULL, action_json = NULL
    WHERE id IN (SELECT message_id FROM message_meeting WHERE meeting_id = OLD.id);
  DELETE FROM message_meeting WHERE meeting_id = OLD.id;
END;
CREATE TABLE instruction (id TEXT PRIMARY KEY, created_at INTEGER NOT NULL, text TEXT NOT NULL, position INTEGER NOT NULL);
ALTER TABLE action_item ADD COLUMN due_on TEXT;     -- ISO date read from `due` against its meeting's day, or NULL
