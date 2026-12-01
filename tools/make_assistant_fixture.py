"""Make the Assistant's test meetings, tests/fixtures/assistant/meetings.json, from the specs in
tools/assistant_fixture.py. For each meeting a local model writes four parts of a 10-minute 1:1
around the planted lines (make_long_fixture's helpers). Evra's own note job then writes its note
and records on a scratch database (private/scratch/assistant/fixture.db), and the title job
names it. Every planted item must come back as a record of its kind sharing its keywords, and a
promise with its owner. A meeting missing one is written again once; then the run stops and
names the key, to be reworded. Everything in it is made up, so it is safe to commit.

    uv run python tools/make_assistant_fixture.py gemma4:12b
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from collections.abc import Mapping, Sequence
from datetime import datetime, time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # `tools` when run as a script

from evra.config import LlmSettings
from evra.console import safe_console
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import LlmError
from evra.notes.errors import NoteError
from evra.notes.job import write_and_save
from evra.notes.semantic import Embedder, SemanticCheck
from evra.notes.templates import load_template
from evra.notes.title import name_meeting, placeholder_title, title_settings
from evra.store.db import connect
from evra.store.items import ItemStore, StoredItem
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.store.notes import SUMMARY, NoteStore
from evra.store.people import PersonStore
from evra.store.speakers import SpeakerStore
from tools.assistant_fixture import (
    FIXTURE,
    MEETINGS,
    MINUTES,
    NOW,
    PEOPLE,
    TEMPLATE,
    MeetingSpec,
    Planted,
    shares_keywords,
)
from tools.make_long_fixture import THEM, YOU, Fact, Part, assign_times, generate_part

ROOT = Path(__file__).resolve().parents[1]
SCRATCH = ROOT / "private" / "scratch" / "assistant" / "fixture.db"
# each finished meeting, so a reworded line is written again with --only, not all eight
DONE = ROOT / "private" / "scratch" / "assistant" / "meetings"
# Records the note job finds beyond the planted ones crowd them out of its lists.
RULES = (
    "Apart from the exact sentences given, nobody promises to do anything, nobody decides"
    " anything and nobody leaves a question open: the rest is discussion, opinions and"
    " small talk.",
)
ROLE = {
    "Priya Raman": "their manager",
    "Sam Okafor": "a fellow team lead",
    "Lee Chen": "a new engineer on their team",
    None: "an engineer on their team",
}


def parts_for(spec: MeetingSpec) -> list[Part]:
    """The opening part plants nothing; the planted lines, then the facts, are spread over the
    other three in order."""
    said: list[Fact] = [
        Fact(p.line, p.keywords, ((YOU if p.owner == "You" else THEM, p.line),), "")
        for p in spec.planted
    ]
    said += spec.facts
    groups: list[list[Fact]] = [[] for _ in spec.topics]
    for j, f in enumerate(said):
        groups[1 + j * (len(spec.topics) - 1) // len(said)].append(f)
    return [Part(topic, tuple(group)) for topic, group in zip(spec.topics, groups, strict=True)]


def match(
    spec: MeetingSpec, stored: Sequence[StoredItem]
) -> tuple[dict[str, StoredItem], list[str]]:
    """Each planted item's record: the first unused one of its kind sharing its keywords and, for
    a promise, owed by the same side."""
    found: dict[str, StoredItem] = {}
    missing: list[str] = []
    for planted in spec.planted:
        record = next(
            (
                r
                for r in stored
                if r.kind == planted.kind
                and r.id not in {f.id for f in found.values()}
                and shares_keywords(r.text, planted.keywords)
                and (planted.kind != "action_item" or r.owner == planted.owner)
            ),
            None,
        )
        if record is None:
            missing.append(planted.key)
        else:
            found[planted.key] = record
    return found, missing


def write_meeting(
    conn: sqlite3.Connection,
    provider: OllamaProvider,
    model: str,
    spec: MeetingSpec,
    settings: LlmSettings,
    *,
    words: int,
) -> tuple[str, dict[str, StoredItem], list[str]]:
    lines = []
    parts = parts_for(spec)
    for index in range(len(parts)):
        got, planted = generate_part(
            provider,
            model,
            parts,
            index,
            words=words,
            call=f"{MINUTES}-minute 1:1 call",
            them=ROLE[spec.with_name],
            minutes=MINUTES,
            rules=RULES,
        )
        print(f"  {spec.key} part {index + 1}: {len(got)} lines, {planted} planted", flush=True)
        lines += got
    utterances, _ = assign_times(lines, total_ms=MINUTES * 60_000)
    started = datetime.combine(spec.day, time(spec.hour))
    store = MeetingStore(conn)
    mid = store.create_meeting(
        title=placeholder_title(started),
        mode="one_on_one",
        situation="call_headphones",
        template=TEMPLATE,
        started_at_ms=int(started.timestamp() * 1000),
    )
    vid = store.create_transcript_version(mid, kind="final", model=f"synthetic:{model}")
    for u in utterances:
        store.add_utterance(
            version_id=vid,
            meeting_id=mid,
            channel=u["ch"],
            start_ms=u["start_ms"],
            end_ms=u["end_ms"],
            text=u["text"],
        )
    if spec.with_name:
        SpeakerStore(conn).set_person(mid, PersonStore(conn).find_or_create(spec.with_name).id)
    store.finish_meeting(mid)
    semantic = SemanticCheck(Embedder(provider, settings.embedding_model))
    saved = write_and_save(
        conn,
        meeting=store.get_meeting(mid),
        version_id=vid,
        utterances=store.utterances(vid),
        template=load_template(TEMPLATE),
        provider=provider,
        model=model,
        settings=settings,
        semantic=semantic,
    )
    name_meeting(conn, mid, provider=provider, model=model, settings=title_settings(settings))
    found, missing = match(spec, ItemStore(conn).for_generation(saved.generation_id))
    return mid, found, missing


def export_meeting(
    conn: sqlite3.Connection, spec: MeetingSpec, mid: str, found: Mapping[str, StoredItem]
) -> dict[str, Any]:
    store = MeetingStore(conn)
    vid = store.current_transcript_version(mid)
    assert vid is not None
    utterances = store.utterances(vid)
    index = {u.id: i for i, u in enumerate(utterances)}
    note = NoteStore(conn).current_note(mid)
    assert note is not None

    def lines(citations: Sequence[str]) -> list[int]:
        return [index[c] for c in citations if c in index]

    titles = {s.id: s.title for s in load_template(TEMPLATE).sections}
    summary = [
        {"text": b.text, "lines": lines(b.citations)} for b in note.blocks if b.section == SUMMARY
    ]
    sections: list[dict[str, Any]] = []
    for block in note.blocks:
        if block.section == SUMMARY:
            continue
        if not sections or sections[-1]["id"] != block.section:
            sections.append({"id": block.section, "title": titles[block.section], "points": []})
        sections[-1]["points"].append({"text": block.text, "lines": lines(block.citations)})
    key_of = {record.id: key for key, record in found.items()}
    extra = 0
    items = []
    for record in ItemStore(conn).for_generation(note.generation_id):
        key = key_of.get(record.id)
        if key is None:
            extra += 1
            key = f"{spec.key}.x{extra}"
        items.append(
            {
                "key": key,
                "kind": record.kind,
                "text": record.text,
                "owner": record.owner,
                "due": record.due,
                "lines": lines(record.citations),
                "status": record.status,
            }
        )
    started = datetime.combine(spec.day, time(spec.hour))
    return {
        "key": spec.key,
        "title": store.get_meeting(mid)["title"],
        "started_at": started.isoformat(),
        "minutes": MINUTES,
        "with": spec.with_name,
        "utterances": [
            {"ch": u.channel, "start_ms": u.start_ms, "end_ms": u.end_ms, "text": u.text}
            for u in utterances
        ],
        "note": {"template": TEMPLATE, "summary": summary, "sections": sections},
        "items": items,
    }


def to_json(fixture: Mapping[str, Any]) -> str:
    """Readable and small to diff: one utterance, one note and one record per line."""

    def dump(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False)

    out = ["{", f'  "now": {dump(fixture["now"])},', f'  "people": {dump(fixture["people"])},']
    out.append('  "meetings": [')
    for m_index, meeting in enumerate(fixture["meetings"]):
        out.append("    {")
        for key in ("key", "title", "started_at", "minutes", "with"):
            out.append(f"      {dump(key)}: {dump(meeting[key])},")
        rows = ",\n".join(f"        {dump(u)}" for u in meeting["utterances"])
        out.append(f'      "utterances": [\n{rows}\n      ],')
        out.append(f'      "note": {dump(meeting["note"])},')
        rows = ",\n".join(f"        {dump(i)}" for i in meeting["items"])
        out.append(f'      "items": [\n{rows}\n      ]')
        out.append("    }" + ("," if m_index < len(fixture["meetings"]) - 1 else ""))
    out += ["  ]", "}"]
    return "\n".join(out) + "\n"


def set_statuses(
    conn: sqlite3.Connection, spec: MeetingSpec, found: Mapping[str, StoredItem]
) -> None:
    items = ItemStore(conn)
    for planted in spec.planted:
        if planted.kind == "action_item" and planted.status != "open":
            items.set_status(found[planted.key].id, planted.status)


def describe(spec: MeetingSpec, keys: Sequence[str], conn: sqlite3.Connection, mid: str) -> None:
    note = NoteStore(conn).current_note(mid)
    records = [] if note is None else ItemStore(conn).for_generation(note.generation_id)
    wanted: list[Planted] = [p for p in spec.planted if p.key in keys]
    for planted in wanted:
        print(
            f"  missing {planted.key} ({planted.kind}, {planted.owner}): {planted.line!r}",
            file=sys.stderr,
        )
    for r in records:
        print(f"    record {r.kind} {r.owner}: {r.text!r} due={r.due!r}", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    safe_console()
    parser = argparse.ArgumentParser(description="Make the Assistant's test meetings")
    parser.add_argument("model")
    # the model writes about 70% of the words it is asked for; 500 a part gives ~140 a minute
    parser.add_argument("--words", type=int, default=500, help="spoken words asked per part")
    parser.add_argument("--only", nargs="*", default=None, help="meeting keys to write again")
    parser.add_argument("--out", type=Path, default=FIXTURE)
    args = parser.parse_args(argv)
    settings = LlmSettings(keep_alive="5m")
    provider = OllamaProvider(settings)
    SCRATCH.unlink(missing_ok=True)
    conn = connect(SCRATCH)
    migrate(conn)
    for name in PEOPLE:
        PersonStore(conn).find_or_create(name)
    DONE.mkdir(parents=True, exist_ok=True)
    for spec in MEETINGS:
        if args.only is not None and spec.key not in args.only:
            continue
        try:
            mid, found, missing = write_meeting(
                conn, provider, args.model, spec, settings, words=args.words
            )
            if missing:
                print(f"{spec.key}: no record for {missing}; writing it again", flush=True)
                describe(spec, missing, conn, mid)
                mid, found, missing = write_meeting(
                    conn, provider, args.model, spec, settings, words=args.words + 40
                )
        except (LlmError, NoteError, ValueError, KeyError) as exc:
            print(f"{spec.key} failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return 1
        if missing:
            print(f"{spec.key}: still no record for {missing}; reword these lines", file=sys.stderr)
            describe(spec, missing, conn, mid)
            return 1
        set_statuses(conn, spec, found)
        meeting = export_meeting(conn, spec, mid, found)
        (DONE / f"{spec.key}.json").write_text(
            json.dumps(meeting, ensure_ascii=False), encoding="utf-8", newline="\n"
        )
        print(f"{spec.key}: {meeting['title']!r}, {len(meeting['items'])} records", flush=True)
    not_yet = [spec.key for spec in MEETINGS if not (DONE / f"{spec.key}.json").is_file()]
    if not_yet:
        print(f"not written yet: {not_yet}", file=sys.stderr)
        return 1
    meetings = [json.loads((DONE / f"{s.key}.json").read_text(encoding="utf-8")) for s in MEETINGS]
    fixture = {"now": NOW.isoformat(), "people": list(PEOPLE), "meetings": meetings}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(to_json(fixture), encoding="utf-8", newline="\n")
    print(f"{len(meetings)} meetings -> {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
