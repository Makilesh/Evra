"""Generated notes (BUILD.md §7.7, §8.2): a `generation` row per note (the newest is current),
one `output_block` per bullet of the note's own sections, summary first, and the action items,
decisions and open questions found with it (`ItemStore`), all saved in one transaction. M5 adds
editing and restoring."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Sequence
from dataclasses import dataclass

from evra.notes.extract import CheckedItem
from evra.notes.validate import CheckedBullet, CheckedNote
from evra.store.items import ItemStore
from evra.store.meetings import new_id, now_ms

SUMMARY = "summary"
SUGGESTIONS = "evra_suggestions"  # of a talk's note: Evra's ideas the owner did not agree to


@dataclass(frozen=True)
class Missing:
    """What a note left out because it couldn't be made: the record kinds whose list failed
    (A4-A6) and the long call's parts that couldn't be read, as (start_ms, end_ms). The window
    says so on the note and offers to write it again."""

    kinds: tuple[str, ...] = ()
    parts: tuple[tuple[int, int], ...] = ()

    def __bool__(self) -> bool:
        return bool(self.kinds or self.parts)


NOTHING_MISSING = Missing()


@dataclass(frozen=True)
class OutputBlock:
    id: str
    section: str
    position: int
    text: str
    citations: tuple[str, ...]
    provenance: str  # generated | edited | user


@dataclass(frozen=True)
class StoredNote:
    generation_id: str
    model: str
    template: str
    prompt_version: str
    created_at: int
    dropped_claims: int
    blocks: tuple[OutputBlock, ...]
    missing: Missing = NOTHING_MISSING


def _missing_json(missing: Missing) -> str | None:
    if not missing:
        return None
    return json.dumps({"kinds": list(missing.kinds), "parts": [list(p) for p in missing.parts]})


def _read_missing(raw: str | None) -> Missing:
    """The stored gaps; none for a note saved before they were kept, or one they can't be read
    from (it shows as complete, as it did before)."""
    if not raw:
        return Missing()
    try:
        value = json.loads(raw)
        kinds = tuple(str(k) for k in value["kinds"])
        parts = tuple((int(start), int(end)) for start, end in value["parts"])
    except (ValueError, TypeError, KeyError):
        return Missing()
    return Missing(kinds, parts)


class NoteStore:
    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    def save_generation(
        self,
        *,
        meeting_id: str,
        transcript_version_id: str,
        note: CheckedNote,
        provider: str,
        model: str,
        prompt_version: str,
        template: str,
        tokens_in: int,
        tokens_out: int,
        items: Sequence[CheckedItem] = (),
        items_dropped: int = 0,
        missing: Missing = NOTHING_MISSING,
    ) -> str:
        """`dropped_claims` counts every point the check dropped: the note's own and, given
        `items_dropped`, its items' (a repeat merged into the item it repeats is not one).
        `missing` is what couldn't be made at all."""
        generation_id = new_id()
        groups: list[tuple[str, tuple[CheckedBullet, ...]]] = [(SUMMARY, note.summary)]
        groups += [(s.section_id, s.bullets) for s in note.sections]
        self._conn.execute("BEGIN")
        try:
            self._conn.execute(
                "UPDATE generation SET is_current = 0 WHERE meeting_id = ?", (meeting_id,)
            )
            self._conn.execute(
                "INSERT INTO generation (id, meeting_id, created_at, llm_provider, llm_model,"
                " prompt_version, template, transcript_version_id, tokens_in, tokens_out,"
                " dropped_claims, missing_json, is_current)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1)",
                (
                    generation_id,
                    meeting_id,
                    now_ms(),
                    provider,
                    model,
                    prompt_version,
                    template,
                    transcript_version_id,
                    tokens_in,
                    tokens_out,
                    note.dropped + items_dropped,
                    _missing_json(missing),
                ),
            )
            position = 0
            for section, bullets in groups:
                for bullet in bullets:
                    self._conn.execute(
                        "INSERT INTO output_block (id, generation_id, meeting_id, section,"
                        " position, text, citations_json, provenance)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, 'generated')",
                        (
                            new_id(),
                            generation_id,
                            meeting_id,
                            section,
                            position,
                            bullet.text,
                            json.dumps(list(bullet.citations)),
                        ),
                    )
                    position += 1
            ItemStore(self._conn).save(
                meeting_id=meeting_id, generation_id=generation_id, items=items
            )
            self._conn.execute("COMMIT")
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        return generation_id

    def current_note(self, meeting_id: str) -> StoredNote | None:
        row = self._conn.execute(
            "SELECT * FROM generation WHERE meeting_id = ? AND is_current = 1", (meeting_id,)
        ).fetchone()
        if row is None:
            return None
        blocks = self._conn.execute(
            "SELECT * FROM output_block WHERE generation_id = ? ORDER BY position", (row["id"],)
        ).fetchall()
        return StoredNote(
            generation_id=row["id"],
            model=row["llm_model"],
            template=row["template"],
            prompt_version=row["prompt_version"],
            created_at=row["created_at"],
            dropped_claims=row["dropped_claims"] or 0,
            missing=_read_missing(row["missing_json"]),
            blocks=tuple(
                OutputBlock(
                    b["id"],
                    b["section"],
                    b["position"],
                    b["text"],
                    tuple(json.loads(b["citations_json"])),
                    b["provenance"],
                )
                for b in blocks
            ),
        )
