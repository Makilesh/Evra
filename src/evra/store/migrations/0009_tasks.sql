-- 0009_tasks: tasks said in a chat, and one reminder each. They are records of their own, since an
-- action item must belong to a meeting's note. conversation_id is NULL for a chat that is not saved
-- and once the chat is deleted: its tasks stay. who and for_whom are names as said (who NULL = the
-- owner); person_id links whichever of them is someone the owner named. due is the owner's words,
-- due_on and due_at what code read them as; ask = 1 while a time was given that it could not read.
-- Moments are epoch ms. Source: docs/superpowers/specs/2026-12-29-chat-tasks-design.md; keep
-- BUILD.md §8.2 in sync.
CREATE TABLE task (id TEXT PRIMARY KEY, created_at INTEGER NOT NULL,
  conversation_id TEXT REFERENCES conversation(id) ON DELETE SET NULL,
  message_id TEXT,          -- the answer it is shown under
  text TEXT NOT NULL, who TEXT, for_whom TEXT, person_id TEXT REFERENCES person(id) ON DELETE SET NULL,
  due TEXT, due_on TEXT, due_at INTEGER, ask INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'open',      -- open | done | dismissed
  status_changed_at INTEGER,
  before_json TEXT);        -- as it was before a chat changed or dropped it, for Undo
CREATE INDEX task_message ON task(message_id);
CREATE INDEX task_conversation ON task(conversation_id);
CREATE TABLE reminder (task_id TEXT PRIMARY KEY REFERENCES task(id) ON DELETE CASCADE,
  at INTEGER NOT NULL, sent_at INTEGER);
CREATE INDEX reminder_waiting ON reminder(sent_at, at);
