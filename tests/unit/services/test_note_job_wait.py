"""A note job waits for a question or a brief that holds the slot (BUILD.md §8.3; DECISIONS "A
note job waits for a question or a brief"): it calls no model until the slot is free, waits no
longer than asking's longest wait, and writes nothing once the app is closing."""

import time
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Any

from evra.config import LlmSettings, Settings
from evra.llm.provider import ChatMessage, ChatResult, LlmProvider
from evra.notes.title import TITLE_TIMEOUT_S
from evra.services.slot import JobSlot
from tests.unit.notes.fakes import FakeProvider, title_reply
from tests.unit.services.test_meeting_service import NOTE, make, wait_for_note_jobs


def counting(chats: list[float]) -> Callable[[LlmSettings], LlmProvider]:
    """The note's and the title's providers; each chat call notes when it was made."""

    class Counted(FakeProvider):
        def chat_json(
            self,
            model: str,
            messages: Sequence[ChatMessage],
            schema: Mapping[str, Any],
            *,
            max_output_tokens: int | None = None,
        ) -> ChatResult:
            chats.append(time.monotonic())
            return super().chat_json(model, messages, schema, max_output_tokens=max_output_tokens)

    def provider(settings: LlmSettings) -> LlmProvider:
        if settings.timeout_s == TITLE_TIMEOUT_S:
            return Counted([title_reply("Weekly sync")])
        return Counted(NOTE)

    return provider


def quick(ask_timeout_s: float) -> Settings:
    settings = Settings()
    llm = settings.llm.model_copy(update={"ask_timeout_s": ask_timeout_s})
    return settings.model_copy(update={"llm": llm})


def wait_for_notes(events: Any, count: int, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while events.names().count("note.ready") < count:
        assert time.monotonic() < deadline, f"no note.ready number {count}"
        time.sleep(0.01)


def test_write_note_waits_for_a_question_or_a_brief_to_finish(tmp_path: Path) -> None:
    """Write note while a question or a brief holds the slot: the job starts, with its stage
    shown, but calls no model until the slot is given back."""
    chats: list[float] = []
    slot = JobSlot()
    service, events, _, _ = make(tmp_path, provider=counting(chats), slot=slot)
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready", meeting_id=mid)
    wait_for_note_jobs()  # the note, then its title
    chats.clear()
    assert slot.take()  # a question is being answered
    assert service.write_note(mid) == {"ok": True}
    assert service.state()["state"] == "processing"
    time.sleep(0.3)
    assert chats == []  # the note job waits
    assert events.names().count("note.ready") == 1
    slot.release()
    wait_for_notes(events, 2)
    wait_for_note_jobs()


def test_the_note_after_stop_waits_no_longer_than_a_question_can_run(tmp_path: Path) -> None:
    """After Stop the job waits the same way; a slot held past asking's longest wait (here 0.6 s)
    is waited for no longer, and the note goes ahead."""
    chats: list[float] = []
    slot = JobSlot()
    service, events, _, _ = make(tmp_path, provider=counting(chats), slot=slot, settings=quick(0.6))
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    assert slot.take()  # held, as by a question that never ends
    stopped = time.monotonic()
    service.stop()
    events.wait_for("note.ready", meeting_id=mid)
    assert chats and chats[0] - stopped >= 0.6  # no model call while it waited
    assert slot.busy()  # the note job took nothing
    wait_for_note_jobs()


def test_a_waiting_note_is_not_written_once_the_app_closes(tmp_path: Path) -> None:
    """The window closes while a question holds the slot: the waiting job calls no model, as
    Stop writes no note while the app closes, and Record is back for the next start."""
    chats: list[float] = []
    slot = JobSlot()
    service, events, _, _ = make(tmp_path, provider=counting(chats), slot=slot)
    mid = service.start("")["meeting_id"]
    events.wait_for("transcript.utterance")
    service.stop()
    events.wait_for("note.ready", meeting_id=mid)
    wait_for_note_jobs()
    chats.clear()
    assert slot.take()
    assert service.write_note(mid) == {"ok": True}
    time.sleep(0.1)
    slot.close()  # the app closes: asking's shutdown closes the slot first
    wait_for_note_jobs()
    assert chats == []
    assert events.names().count("note.ready") == 1 and "note.failed" not in events.names()
    assert service.state()["state"] == "idle"
