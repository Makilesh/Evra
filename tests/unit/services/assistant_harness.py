"""The assistant service under test (Task 9): the fixture's eight meetings in a fresh data folder,
a provider that answers from lists and holds a call when told, the events the service sends, and
waits that end within WAIT_S. Shared by test_assistant_service.py and test_assistant_reply.py."""

import json
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

from evra.config import LlmSettings
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import (
    ChatChunk,
    ChatMessage,
    ChatResult,
    LlmProvider,
    LlmUnavailable,
    Sampling,
)
from evra.llm.stream import stop_if_set
from evra.notes.extract import CheckedItem, ItemKind
from evra.notes.validate import CheckedBullet, CheckedNote
from evra.paths import AppPaths
from evra.services.assistant import AssistantService
from evra.services.assistant_reply import READ_AHEAD
from evra.services.slot import JobSlot
from evra.store.chats import ChatMode, ChatStore, Message
from evra.store.db import connect
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.store.notes import NoteStore
from evra.store.speakers import SpeakerStore
from tests.unit.notes.fakes import FakeProvider
from tools.assistant_fixture import FIXTURE, NOW, load_fixture

WAIT_S = 10.0
A19 = load_part("a19_chat_title").text
LLM = LlmSettings(model="fake:1b")
VIEW_KEYS = {
    "id", "chat_id", "role", "mode", "kind", "state", "text", "created_at", "reason", "stage",
    "stages", "coverage", "points", "lists", "ask", "choices", "chips", "offer", "dropped",
    "cpu", "model", "seq", "sources", "searches", "skipped", "spoken", "tasks",
}  # fmt: skip
CHAT_KEYS = {"id", "title", "updated_at", "mode", "saved", "replying"}
INVALID = {"ok": False, "reason": "invalid"}
# An item of a note: its kind, text, owner and due date
Item = tuple[ItemKind, str, str | None, str | None]


def until(check: Callable[[], bool], what: str) -> None:
    """Poll `check`, on state another thread changes, until it holds: at most WAIT_S."""
    deadline = time.monotonic() + WAIT_S
    while not check():
        assert time.monotonic() < deadline, f"never: {what}"
        time.sleep(0.005)


def warm_up_over() -> bool:
    return not any(t.name == "assistant-prepare" for t in threading.enumerate())


class Fake(FakeProvider):
    """FakeProvider that also answers the title call (A19) from `titles`; with none left that
    call fails as with Ollama down, so the chat keeps its title. It holds one call when told: the
    first JSON call (`hold_json`), the first stream before its chunk `hold_at`, or the first
    title call (`hold_title`). A held call waits, as one Ollama is still reading, until
    `release()` or its Cancel ends it (the socket shut)."""

    def __init__(
        self,
        replies: Sequence[str] = (),
        *,
        streams: Sequence[str | list[ChatChunk]] = (),
        titles: Sequence[str] = (),
        gpu: float | None = 1.0,
        hold_json: bool = False,
        hold_at: int | None = None,
        hold_title: bool = False,
    ) -> None:
        super().__init__(list(replies), streams=list(streams), gpu=gpu)
        self.titles = list(titles)
        self.tasks: list[dict[str, Any]] = []  # A30's forms, in turn
        self.hold_tasks = False
        self.task_calls: list[list[ChatMessage]] = []
        self.read_ahead: list[list[ChatMessage]] = []
        self.title_calls: list[list[ChatMessage]] = []
        self.schemas: list[dict[str, Any]] = []  # each JSON call's, as sent
        self.hold_json, self.hold_at, self.hold_title = hold_json, hold_at, hold_title
        self.held = threading.Event()  # a call is held now
        self._lock = threading.Lock()
        self._waiting: list[threading.Event] = []
        self._released = False

    def release(self) -> None:
        with self._lock:
            self._released = True
            for woken in self._waiting:
                woken.set()

    def _hold(self, cancel: Cancel | None) -> None:
        woken = threading.Event()
        with self._lock:
            self._waiting.append(woken)
            if self._released:
                woken.set()
        if cancel is not None:
            cancel.attach(woken.set)  # what a set Cancel does to a call in progress
        self.held.set()
        try:
            assert woken.wait(WAIT_S), "a held call was never released"
        finally:
            self.held.clear()
            if cancel is not None:
                cancel.detach()
        stop_if_set(cancel)

    def chat_json(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        schema: Mapping[str, Any],
        *,
        max_output_tokens: int | None = None,
        cancel: Cancel | None = None,
    ) -> ChatResult:
        stop_if_set(cancel)
        if messages[-1].content == READ_AHEAD:
            self.read_ahead.append(list(messages))
            return ChatResult("{}", 1, 1, 0.1, False)
        if "tasks" in schema["properties"]:  # A30: no task, unless told
            self.task_calls.append(list(messages))
            if self.hold_tasks:
                self.hold_tasks = False
                self._hold(cancel)
            form = self.tasks.pop(0) if self.tasks else {"tasks": []}
            return ChatResult(json.dumps(form), 1, 1, 0.1, False)
        if self.hold_json:
            self.hold_json = False
            self._hold(cancel)
        self.schemas.append(dict(schema))
        return super().chat_json(
            model, messages, schema, max_output_tokens=max_output_tokens, cancel=cancel
        )

    def chat_stream(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        *,
        sampling: Sampling,
        think: bool,
        max_output_tokens: int,
        cancel: Cancel | None = None,
    ) -> Iterator[ChatChunk]:
        if messages[-1].content == A19:
            return self._title(list(messages), cancel)
        chunks = super().chat_stream(
            model,
            messages,
            sampling=sampling,
            think=think,
            max_output_tokens=max_output_tokens,
            cancel=cancel,
        )
        if self.hold_at is None:
            return chunks
        at, self.hold_at = self.hold_at, None
        return self._held(chunks, at, cancel)

    def _held(
        self, chunks: Iterator[ChatChunk], at: int, cancel: Cancel | None
    ) -> Iterator[ChatChunk]:
        for n, chunk in enumerate(chunks):
            if n == at:
                self._hold(cancel)
            yield chunk

    def _title(self, messages: list[ChatMessage], cancel: Cancel | None) -> Iterator[ChatChunk]:
        self.title_calls.append(messages)
        stop_if_set(cancel)
        if self.hold_title:
            self.hold_title = False
            self._hold(cancel)
        if not self.titles:
            raise LlmUnavailable("Ollama is not running")
        return iter([ChatChunk(self.titles.pop(0)), ChatChunk(done=True)])


class Down(Fake):
    """Ollama is not running."""

    def chat_json(self, *args: Any, **kwargs: Any) -> ChatResult:
        raise LlmUnavailable("down")

    def chat_stream(self, *args: Any, **kwargs: Any) -> Iterator[ChatChunk]:
        raise LlmUnavailable("down")


class Harness:
    def __init__(self, tmp_path: Path) -> None:
        self.paths = AppPaths.under(tmp_path)
        self.paths.ensure()
        conn = connect(self.paths.db_path)
        migrate(conn)
        self.ids = load_fixture(conn, json.loads(FIXTURE.read_text(encoding="utf-8")))
        conn.close()
        self.slot = JobSlot()
        self.recording = False
        self.writing = False
        self.made: list[LlmSettings] = []  # the settings each provider was made with
        self.providers: list[Fake] = []
        self.events: list[tuple[str, dict[str, Any]]] = []
        self._cond = threading.Condition()

    def emit(self, name: str, payload: Mapping[str, Any]) -> bool:
        with self._cond:
            self.events.append((name, dict(payload)))
            self._cond.notify_all()
        return True

    def service(self, provider: Fake | None = None, **kw: Any) -> AssistantService:
        made = provider or Fake()
        self.providers.append(made)

        def factory(settings: LlmSettings) -> LlmProvider:
            self.made.append(settings)
            return made

        args: dict[str, Any] = {
            "paths": self.paths,
            "llm": lambda: LLM,
            "emit": self.emit,
            "recording_busy": lambda: self.recording,
            "note_busy": lambda: self.writing,
            "slot": self.slot,
            "provider_factory": factory,
            "now": lambda: NOW,
        }
        args.update(kw)
        return AssistantService(**args)

    def close(self) -> None:
        """Release every held call, then wait for the assistant's threads to end: none leaks."""
        for provider in self.providers:
            provider.release()
        deadline = time.monotonic() + WAIT_S
        while any(t.name.startswith("assistant-") for t in threading.enumerate()):
            assert time.monotonic() < deadline, "an assistant thread was left running"
            time.sleep(0.01)

    # --- the events --------------------------------------------------------------------------

    def wait(self, check: Callable[[], bool], what: str) -> None:
        with self._cond:
            assert self._cond.wait_for(check, WAIT_S), f"never: {what}"

    def count(self, name: str) -> int:
        with self._cond:
            return sum(1 for event, _ in self.events if event == name)

    def ended(self, replies: int = 1) -> None:
        """Wait until `replies` replies have ended: each ends with one `chats.changed`."""
        self.wait(lambda: self.count("chats.changed") >= replies, f"{replies} replies ended")

    def views(self, message_id: str) -> list[dict[str, Any]]:
        """Every `assistant.updated` view of the message, in order."""
        with self._cond:
            return [
                p["message"]
                for name, p in self.events
                if name == "assistant.updated" and p["message"]["id"] == message_id
            ]

    def last(self, message_id: str) -> dict[str, Any]:
        return self.views(message_id)[-1]

    def deltas(self, message_id: str) -> list[dict[str, Any]]:
        with self._cond:
            return [
                p for name, p in self.events if name == "assistant.delta"
                and p["message_id"] == message_id
            ]  # fmt: skip

    def streamed(self, message_id: str) -> str:
        return "".join(d["text"] for d in self.deltas(message_id))

    def counted(self, message_id: str) -> list[tuple[str, Any]]:
        """Each event sent for the message, in order, with the count it carries: ("delta", seq),
        or an `assistant.updated` view's (state, seq)."""
        with self._cond:
            return [
                ("delta", p.get("seq"))
                if name == "assistant.delta"
                else (p["message"]["state"], p["message"].get("seq"))
                for name, p in self.events
                if (name == "assistant.delta" and p["message_id"] == message_id)
                or (name == "assistant.updated" and p["message"]["id"] == message_id)
            ]

    # --- the data ------------------------------------------------------------------------------

    def message(self, message_id: str) -> Message:
        conn = connect(self.paths.db_path)
        try:
            return ChatStore(conn).message(message_id)
        finally:
            conn.close()

    def table(self, name: str) -> int:
        conn = connect(self.paths.db_path)
        try:
            return int(conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0])
        finally:
            conn.close()

    def chat(
        self, mode: ChatMode, title: str, turns: Sequence[tuple[str, str]] = (), **answer: Any
    ) -> tuple[str, list[str]]:
        """A saved chat with these questions and answers, each answer `answered` in the chat's
        mode (fields of `answer` given to each), and its message ids in order."""
        conn = connect(self.paths.db_path)
        try:
            store = ChatStore(conn)
            chat = store.create(mode=mode, title=title)
            ids: list[str] = []
            for question, text in turns:
                ids.append(
                    store.add(chat.id, role="user", mode=mode, state="sent", text=question).id
                )
                kind = "answer" if mode == "general" else "topic"
                said = store.add(chat.id, role="assistant", mode=mode, state="answered", kind=kind)
                ids.append(store.update(said.id, text=text, **answer).id)
            return chat.id, ids
        finally:
            conn.close()

    def one_on_one(
        self,
        person: str,
        title: str,
        started: datetime,
        *,
        points: Sequence[str] = (),
        items: Sequence[Item] = (),
        noted: bool = True,
    ) -> str:
        """A finished 1:1 with the fixture's person (by name), one line long, with a note of
        these points and records unless `noted` is False."""
        conn = connect(self.paths.db_path)
        try:
            store = MeetingStore(conn)
            mid = store.create_meeting(
                title=title,
                mode="one_on_one",
                situation="call_headphones",
                template="one_on_one",
                started_at_ms=int(started.timestamp() * 1000),
            )
            vid = store.create_transcript_version(mid, kind="final", model="fake")
            line = store.add_utterance(
                version_id=vid,
                meeting_id=mid,
                channel=1,
                start_ms=0,
                end_ms=4_000,
                text="Let's go through the list.",
            ).id
            store.finish_meeting(mid)
            SpeakerStore(conn).set_person(mid, self.ids[person])
            if noted:
                bullets = tuple(CheckedBullet(p, (line,)) for p in points)
                NoteStore(conn).save_generation(
                    meeting_id=mid,
                    transcript_version_id=vid,
                    note=CheckedNote(bullets, (), len(bullets), 0, {}),
                    provider="fake",
                    model="fake:1b",
                    prompt_version="a0-v1+a1-v4",
                    template="one_on_one",
                    tokens_in=1,
                    tokens_out=1,
                    items=[CheckedItem(k, t, (line,), o, d, 0.9) for k, t, o, d in items],
                )
            return mid
        finally:
            conn.close()
