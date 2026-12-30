-- 0008_talk: messages said aloud, and a summary for each way of reading a chat. message.spoken_ms is
-- NULL for a typed message; for the owner's words it is how long they took, for Evra's how long its
-- sound was (0 until it sounds). Two more values of message.state: cut (Evra was cut off; text holds
-- what had started to sound) and skipped (cut off before any sound; no text).
-- Source: docs/superpowers/specs/2026-12-29-talk-design.md; keep BUILD.md §8.2 in sync.
ALTER TABLE message ADD COLUMN spoken_ms INTEGER;

-- A chat's folded older turns, once per way of reading it: meetings (My meetings' own answers) and
-- whole (the whole conversation: typed General and the talk). upto is the position the text runs to;
-- no row = nothing folded. conversation.summary and summary_upto are copied to both, and stay as they
-- were but unused: an older version still finds them, so it can open the database and read the chats.
CREATE TABLE conversation_summary (conversation_id TEXT NOT NULL REFERENCES conversation(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,       -- meetings | whole
  text TEXT NOT NULL, upto INTEGER NOT NULL, PRIMARY KEY (conversation_id, kind));
INSERT INTO conversation_summary (conversation_id, kind, text, upto)
  SELECT c.id, k.column1, c.summary, c.summary_upto FROM conversation c, (VALUES ('meetings'), ('whole')) k
  WHERE c.summary != '' OR c.summary_upto != -1;
