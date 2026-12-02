"""Everyone the owner has named as who a 1:1 was with (BUILD.md §6.5, D14), for the "with"
control. A person's page and their brief are gone: catching up on someone is the Assistant's
(`evra.assistant.grounded.catch_up`). Names are content: they go to the owner's window only,
never to a log."""

from __future__ import annotations

import sqlite3
from typing import Any

from evra.store.meetings import MeetingStore
from evra.store.people import PersonStore
from evra.store.speakers import SpeakerStore


def people_list(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Everyone the owner has named, by name, with when their newest 1:1 started (`last_met`,
    epoch ms; null when no 1:1 is linked to them now)."""
    people = SpeakerStore(conn).people_by_meeting()
    last: dict[str, int] = {}
    for row in MeetingStore(conn).list_meetings():  # newest first
        person = people.get(row["id"])
        if person is not None:
            last.setdefault(person.id, int(row["started_at"]))
    return [
        {"id": p.id, "name": p.name, "last_met": last.get(p.id)}
        for p in PersonStore(conn).list_people()
    ]
