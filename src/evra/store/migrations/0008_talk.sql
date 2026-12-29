-- 0008_talk: messages said aloud. message.spoken_ms is NULL for a typed one; for the owner's words it
-- is how long they took, for Evra's how long its sound was (0 until it sounds). Two more values of
-- message.state: cut (Evra was cut off; text holds what had started to sound) and skipped (cut off
-- before any sound; no text).
-- Source: docs/superpowers/specs/2026-12-29-talk-design.md; keep BUILD.md §8.2 in sync.
ALTER TABLE message ADD COLUMN spoken_ms INTEGER;
