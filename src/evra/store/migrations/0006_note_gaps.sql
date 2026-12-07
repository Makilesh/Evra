-- 0006_note_gaps: what a note left out because it could not be made, so the window can say so and
-- offer to try again: missing_json = {"kinds": [record kinds whose list failed], "parts": [[start_ms,
-- end_ms] of each long-call part that could not be read]}; NULL when nothing is missing.
-- Source: BUILD.md §8.2 (keep in sync).
ALTER TABLE generation ADD COLUMN missing_json TEXT;
