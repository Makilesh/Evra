"""Methods React can call as window.pywebview.api.<name>(...) (M0, M3c spec §3.3).

pywebview exposes every public attribute, so keep state in underscore attributes. Each call
runs on its own thread, so each opens its own database connection. Arguments come from
JavaScript: anything of the wrong type is refused, never trusted.
"""

from __future__ import annotations

import contextlib
import os
import re
import sqlite3
import sys
import urllib.parse
from collections.abc import Callable, Iterator, Sequence
from dataclasses import asdict
from pathlib import Path
from typing import Any, Protocol, TypedDict

import structlog

from evra.bridge.events import EventBus
from evra.capture.devices import MicList, list_mics
from evra.config import LlmSettings, Settings, Theme, clean_owner_name, clock_time
from evra.llm.ollama import is_cloud_model_name
from evra.services.people import people_list
from evra.services.views import clean_title, meeting_detail, meeting_list
from evra.store.db import connect, writing
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore, now_ms
from evra.store.notepad import LineIn, NotepadStore
from evra.store.people import NameRefused, Person, PersonStore
from evra.store.speakers import SpeakerStore
from evra.store.tasks import TaskStore, as_promise
from evra.tasks.save import retimed
from evra.tasks.turn import task_view
from evra.ui.startup import start_with_windows, starts_with_windows
from evra.ui.titlebar import TitleBar

log = structlog.get_logger(__name__)

# An Ollama model name ("gemma4:12b", "hf.co/user/model:Q4_K_M"): no spaces, no control characters.
MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}")
SETUP_CHOICE = re.compile(r"[a-z][a-z0-9_-]{0,31}")  # a profile in models.yaml, or "transcripts"
MIC_NAME_MAX = 200  # a device name from list_mics, with room to spare
THEMES: dict[str, Theme] = {"light": "light", "dark": "dark", "system": "system"}


def open_folder(path: Path) -> None:
    """Show a folder in Explorer: a local program, nothing is served or sent."""
    if sys.platform != "win32":
        raise OSError("folders open only on Windows")
    os.startfile(path)


# Windows Settings' microphone page: where desktop apps are allowed the microphone.
MIC_SETTINGS = "ms-settings:privacy-microphone"


def open_windows_settings(page: str) -> None:
    """Open a page of Windows Settings (an ms-settings: link): a local program, nothing sent."""
    if sys.platform != "win32":
        raise OSError("Windows Settings opens only on Windows")
    os.startfile(page)


def open_web_link(url: str) -> None:
    """Open a link in the default browser: a local program, Evra fetches nothing itself."""
    if sys.platform != "win32":
        raise OSError("links open only on Windows")
    os.startfile(url)


def is_web_link(url: object) -> bool:
    """http(s) with a host, and no space, control character or backslash anywhere (a Windows
    browser reads a backslash as a slash, so the host shown could differ from the one opened)."""
    if not isinstance(url, str) or any(
        c.isspace() or ord(c) < 33 or ord(c) == 127 or c == chr(92) for c in url
    ):
        return False
    try:
        parts = urllib.parse.urlsplit(url)
        return parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        return False


_NAME_DISPLAY = 3  # GetUserNameExW's NameDisplay: "a friendly display name", such as Sam Rivera
_ERROR_MORE_DATA = 234


def windows_display_name() -> str:
    """The name Windows shows for the signed-in person (GetUserNameExW, NameDisplay): the full
    name of a Microsoft or work account. "" off Windows, or when Windows has none. A local
    call: nothing is sent."""
    if sys.platform != "win32":
        return ""
    import ctypes
    from ctypes import wintypes

    try:
        get = ctypes.WinDLL("secur32", use_last_error=True).GetUserNameExW
    except OSError:
        return ""
    get.argtypes = (ctypes.c_int, wintypes.LPWSTR, ctypes.POINTER(wintypes.ULONG))
    get.restype = wintypes.BOOLEAN
    size = wintypes.ULONG(0)  # first asked for the size, in characters with the closing null
    if get(_NAME_DISPLAY, None, ctypes.byref(size)) or ctypes.get_last_error() != _ERROR_MORE_DATA:
        return ""
    buffer = ctypes.create_unicode_buffer(size.value)
    if not get(_NAME_DISPLAY, buffer, ctypes.byref(size)):
        return ""
    return buffer.value


def _person(person: Person) -> dict[str, str]:
    return {"id": person.id, "name": person.name}


def _typed_lines(raw: object) -> list[LineIn] | None:
    """The window's notepad lines, or None when anything has the wrong shape or type."""
    if not isinstance(raw, list):
        return None
    lines: list[LineIn] = []
    for entry in raw:
        if not isinstance(entry, dict) or "captured_at" not in entry:
            return None
        line_id, text, at, pasted = (entry.get(k) for k in ("id", "text", "captured_at", "pasted"))
        if not (isinstance(line_id, str) and isinstance(text, str) and isinstance(pasted, bool)):
            return None
        if at is not None and (not isinstance(at, int) or isinstance(at, bool)):
            return None
        lines.append(LineIn(line_id, text, at, pasted))
    return lines


def _optional_str(value: object) -> bool:
    return value is None or isinstance(value, str)


class PingReply(TypedDict):
    reply: str


class AppInfoDict(TypedDict):
    name: str
    version: str


class Control(Protocol):
    @property
    def mic_name(self) -> str: ...

    def start(self, mic_name: str) -> dict[str, Any]: ...

    def stop(self) -> dict[str, Any]: ...

    def write_note(self, meeting_id: str) -> dict[str, Any]: ...

    def write_chat_note(self, chat_id: str) -> dict[str, Any]: ...

    def state(self) -> dict[str, Any]: ...

    @property
    def settings(self) -> Settings: ...

    def set_theme(self, theme: Theme) -> bool: ...

    def set_note_model(self, model: str) -> bool: ...

    def note_models(self) -> dict[str, Any]: ...

    def set_owner_name(self, name: str) -> bool: ...

    def set_web_answers(self, on: bool) -> bool: ...

    def change_settings(self, change: Callable[[Settings], Settings]) -> bool: ...

    def choose_mic(self, mic_name: str) -> bool: ...

    def check_mic(self, mic_name: str) -> dict[str, Any]: ...

    def stop_mic_check(self) -> dict[str, Any]: ...


class Asker(Protocol):
    def ask(self, meeting_id: object, question: object) -> dict[str, Any]: ...

    def prepare(self, meeting_id: object) -> dict[str, Any]: ...


class Assistant(Protocol):
    def list_chats(self) -> list[dict[str, Any]]: ...

    def open_chat(self, chat_id: object) -> dict[str, Any] | None: ...

    def starters(self) -> dict[str, Any]: ...

    def ask(
        self,
        chat_id: object,
        mode: object,
        text: object,
        save: object = True,
        preset: object = None,
        person_id: object = None,
    ) -> dict[str, Any]: ...

    def stop(self, message_id: object) -> dict[str, Any]: ...

    def regenerate(self, message_id: object, steer: object) -> dict[str, Any]: ...

    def choose(
        self, message_id: object, what: object, index: object, label: object
    ) -> dict[str, Any]: ...

    def rename(self, chat_id: object, title: object) -> dict[str, Any]: ...

    def delete(self, chat_id: object) -> dict[str, Any]: ...

    def continue_chat(self, chat_id: object) -> dict[str, Any]: ...

    def prepare(self, mode: object) -> dict[str, Any]: ...


class Setup(Protocol):
    """First-run setup (`evra.setup.service.SetupService`)."""

    def state(self) -> dict[str, Any]: ...

    def check(self) -> dict[str, Any]: ...

    def start(self, profile_id: str) -> dict[str, Any]: ...

    def stop(self) -> dict[str, Any]: ...

    def skip(self) -> dict[str, Any]: ...


class DocumentControl(Protocol):
    """The Documents page's service (`evra.services.documents.DocumentService`)."""

    def list(self) -> list[dict[str, Any]]: ...

    def add(self, paths: Sequence[str]) -> dict[str, Any]: ...

    def remove(self, document_id: object) -> dict[str, bool]: ...

    def open(self, document_id: object) -> dict[str, bool]: ...


class VoiceControl(Protocol):
    """Evra's voices (`evra.services.voices.VoiceService`)."""

    def state(self) -> dict[str, Any]: ...

    def download(self) -> dict[str, Any]: ...

    def stop_download(self) -> dict[str, Any]: ...

    def play(self, voice_id: str) -> dict[str, Any]: ...

    def stop_playing(self) -> dict[str, Any]: ...

    def set_voice(self, voice_id: str) -> dict[str, Any]: ...

    def set_starts_in(self, where: str) -> dict[str, Any]: ...


class TalkControl(Protocol):
    """A hands-free conversation (`evra.services.talk.TalkService`)."""

    def start(
        self, chat_id: object, save: object, mic_name: str, mode: object = None
    ) -> dict[str, Any]: ...

    def set_mode(self, mode: object) -> dict[str, Any]: ...

    def say(self, text: object) -> dict[str, Any]: ...

    def skip(self) -> dict[str, Any]: ...

    def end(self) -> dict[str, Any]: ...

    def state(self) -> dict[str, Any]: ...


class OwnerOllama(Protocol):
    """The Ollama the owner installed (`evra.setup.engine.Engine`)."""

    def can_start_owner(self, settings: LlmSettings) -> bool: ...

    def start_owner(self, settings: LlmSettings) -> str: ...


class BridgeApi:
    def __init__(
        self,
        *,
        app_name: str,
        version: str,
        bus: EventBus,
        control: Control,
        db_path: Path,
        asker: Asker | None = None,
        assistant: Assistant | None = None,
        setup: Setup | None = None,
        ollama: OwnerOllama | None = None,
        documents: DocumentControl | None = None,
        voices: VoiceControl | None = None,
        talk: TalkControl | None = None,
        pick_files: Callable[[], list[str] | None] = lambda: None,
        title_bar: TitleBar | None = None,
        mic_lister: Callable[[], MicList] = list_mics,
        folder_opener: Callable[[Path], None] = open_folder,
        settings_opener: Callable[[str], None] = open_windows_settings,
        open_url: Callable[[str], None] = open_web_link,
        name_guesser: Callable[[], str] = windows_display_name,
    ) -> None:
        self._app_name = app_name
        self._version = version
        self._bus = bus
        self._control = control
        self._asker = asker
        self._assistant = assistant
        self._setup = setup
        self._ollama = ollama
        self._documents = documents
        self._voices = voices
        self._talk = talk
        self._pick_files = pick_files
        self._title_bar = title_bar
        self._db_path = db_path
        self._mic_lister = mic_lister
        self._open_folder = folder_opener
        self._open_settings = settings_opener
        self._open_url = open_url
        self._guess_name = name_guesser

    def ping(self, message: str) -> PingReply:
        return {"reply": f"pong: {message}"}

    def app_info(self) -> AppInfoDict:
        return {"name": self._app_name, "version": self._version}

    def request_hello(self) -> None:
        """Proves the Python -> React push path."""
        self._bus.emit("app.hello", {"message": "Python is connected"})

    def list_meetings(self) -> list[dict[str, Any]]:
        with self._db() as conn:
            return meeting_list(conn)

    def get_meeting(self, meeting_id: str) -> dict[str, Any] | None:
        if not isinstance(meeting_id, str):
            return None
        with self._db() as conn:
            return meeting_detail(conn, meeting_id)

    def list_mics(self) -> dict[str, Any]:
        try:
            mics = self._mic_lister()
        except Exception as exc:  # no audio stack: the Windows default mic still works
            log.warning("mics_not_listed", error=type(exc).__name__)
            mics = MicList("", ())
        return {"default": mics.default, "mics": list(mics.mics), "chosen": self._control.mic_name}

    def choose_mic(self, mic_name: str) -> dict[str, Any]:
        """The microphone to record from, by name ("" = Windows default), kept for the rail."""
        if not isinstance(mic_name, str) or len(mic_name) > MIC_NAME_MAX:
            return {"ok": False}
        return {"ok": self._control.choose_mic(mic_name)}

    def check_mic(self, mic_name: str) -> dict[str, Any]:
        """The welcome card's mic check: the mic's loudness comes as `mic.level` events
        ({"level": 0..1}) until stop_mic_check. Nothing is recorded."""
        if not isinstance(mic_name, str) or len(mic_name) > MIC_NAME_MAX:
            return {"ok": False, "reason": "invalid"}
        return self._control.check_mic(mic_name)

    def stop_mic_check(self) -> dict[str, Any]:
        return self._control.stop_mic_check()

    def open_mic_settings(self) -> dict[str, Any]:
        """Windows' microphone privacy page, where a blocked microphone is allowed again."""
        try:
            self._open_settings(MIC_SETTINGS)
        except OSError as exc:
            log.warning("mic_settings_not_opened", error=type(exc).__name__)
            return {"ok": False}
        return {"ok": True}

    def start_recording(self, mic_name: str) -> dict[str, Any]:
        if not isinstance(mic_name, str):
            return {"ok": False, "reason": "invalid"}
        return self._control.start(mic_name)

    def stop_recording(self) -> dict[str, Any]:
        return self._control.stop()

    def write_note(self, meeting_id: str) -> dict[str, Any]:
        if not isinstance(meeting_id, str):
            return {"ok": False}
        return self._control.write_note(meeting_id)

    def write_chat_note(self, chat_id: str) -> dict[str, Any]:
        """Write the note of a saved chat with a talk in it, or write it again with what was said
        since: {"ok", "meeting_id"}. Its progress is told as any note's."""
        if not isinstance(chat_id, str):
            return {"ok": False}
        return self._control.write_chat_note(chat_id)

    def ask_meeting(self, meeting_id: str, question: str) -> dict[str, Any]:
        if self._asker is None or not isinstance(meeting_id, str) or not isinstance(question, str):
            return {"ok": False, "reason": "invalid"}
        return self._asker.ask(meeting_id, question)

    def prepare_ask(self, meeting_id: str) -> dict[str, Any]:
        if self._asker is None or not isinstance(meeting_id, str):
            return {"ok": False}
        return self._asker.prepare(meeting_id)

    def save_notes(self, meeting_id: str, lines: list[Any]) -> dict[str, Any]:
        """The meeting's notepad as it is now (BUILD.md §7.1), saved whole. Every entry must be
        {"id": str, "text": str, "captured_at": epoch ms or null, "pasted": bool}, or nothing
        is saved. The lines are content: logs get the meeting and a count."""
        typed = _typed_lines(lines) if isinstance(meeting_id, str) else None
        if typed is None:
            return {"ok": False}
        try:
            with self._db() as conn:
                NotepadStore(conn).replace(meeting_id, typed)
        except (KeyError, ValueError) as exc:  # no such meeting, or past the pad's limits
            reason = type(exc).__name__
            log.info("notes_refused", meeting_id=meeting_id, lines=len(typed), reason=reason)
            return {"ok": False}
        except sqlite3.Error as exc:  # e.g. busy: the window saves again on the next change
            log.warning("notes_not_saved", meeting_id=meeting_id, error=type(exc).__name__)
            return {"ok": False}
        return {"ok": True}

    def set_item_status(self, item_id: str, status: str) -> dict[str, Any]:
        """Tick an action item done (or open it again, or dismiss it). A saved change changes
        the open promises, so the window is told to read them again."""
        if not isinstance(item_id, str) or not isinstance(status, str):
            return {"ok": False}
        with self._db() as conn:
            saved = ItemStore(conn).set_status(item_id, status) or TaskStore(conn).set_status(
                item_id, status
            )
        if saved:
            self._bus.emit("promises.changed", {})
        return {"ok": saved}

    def list_promises(self) -> dict[str, list[dict[str, Any]]]:
        """Every open promise across the 1:1s and the chats, the newest said first: what the
        owner promised ("you") and what the other person did ("them"); then those set aside as
        not promises, the most recently set aside first ("set_aside"; each one's owner says the
        list it goes back to). Each names who the 1:1 was with ({"id", "name"}, or null) and the
        first transcript line it cites; a chat's names its chat (`chat_id`) and no meeting."""
        with self._db() as conn:
            items = ItemStore(conn)
            tasks = TaskStore(conn)
            promises = [*items.open_promises(), *map(as_promise, tasks.open())]
            aside = [*map(as_promise, tasks.set_aside()), *items.set_aside_promises()]
        promises.sort(key=lambda p: p.started_at, reverse=True)  # stable: a note keeps its order
        return {
            "you": [asdict(p) for p in promises if p.owner == "You"],
            "them": [asdict(p) for p in promises if p.owner == "Them"],
            "set_aside": [asdict(p) for p in aside],
        }

    def undo_task(self, task_id: str) -> dict[str, Any]:
        """Take back what a chat's turn did to a task: one it added goes with its reminder, one it
        changed or dropped is as it was before."""
        if not isinstance(task_id, str):
            return {"ok": False}
        with self._db() as conn:
            undone = TaskStore(conn).undo(task_id)
        if undone:
            self._bus.emit("promises.changed", {})
        return {"ok": undone}

    def remind_of_task(self, task_id: str, words: str) -> dict[str, Any]:
        """Set when to be reminded of a chat's task, in the owner's words ("tomorrow at 9").
        "unreadable" when code can't tell a time from them: nothing is changed."""
        if not isinstance(task_id, str) or not isinstance(words, str) or len(words) > 200:
            return {"ok": False, "reason": "invalid"}
        with self._db() as conn:
            store = TaskStore(conn)
            try:
                task = store.get(task_id)
            except KeyError:
                return {"ok": False, "reason": "unknown"}
            timing = retimed(
                task, "", words.strip(), now_ms(), morning=self._control.settings.reminders.morning
            )
            if timing.ask or timing.remind_at is None or not words.strip():
                return {"ok": False, "reason": "unreadable"}
            task = store.change(task.id, text=task.text, timing=timing)
        self._bus.emit("promises.changed", {})
        return {"ok": True, "task": task_view(task)}

    def rename_meeting(self, meeting_id: str, title: str) -> dict[str, Any]:
        cleaned = clean_title(title) if isinstance(title, str) else None
        if not isinstance(meeting_id, str) or cleaned is None:
            return {"ok": False}
        with self._db() as conn:
            return {"ok": MeetingStore(conn).rename_meeting(meeting_id, cleaned)}

    # --- people: who each 1:1 was with (BUILD.md §6.5, D14). Names are content: logs get ids.

    def set_meeting_person(self, meeting_id: str, name: str | None) -> dict[str, Any]:
        """Say who a 1:1 was with, by name: the person with that name, whatever its case or
        spacing, else a new one; None or "" says no one. "You" is the owner's ("reserved"); an
        empty or too long name is "invalid". The person is made and linked in one transaction,
        so a refused link leaves no one behind."""
        if not isinstance(meeting_id, str):
            return {"ok": False}
        if name is not None and not isinstance(name, str):
            return {"ok": False, "reason": "invalid"}
        try:
            with self._db() as conn, writing(conn):
                person = PersonStore(conn).find_or_create(name) if name else None
                SpeakerStore(conn).set_person(meeting_id, None if person is None else person.id)
        except NameRefused as exc:
            return {"ok": False, "reason": exc.reason}
        except KeyError:  # no such meeting
            return {"ok": False}
        log.info("meeting_person_set", meeting_id=meeting_id, named=person is not None)
        self._bus.emit("promises.changed", {})  # each promise names who its 1:1 was with
        return {"ok": True, "with": None if person is None else _person(person)}

    def list_people(self) -> list[dict[str, Any]]:
        """Everyone the owner has named, by name, each with when their last 1:1 started
        (`last_met`, epoch ms, or null)."""
        with self._db() as conn:
            return people_list(conn)

    def rename_person(self, person_id: str, name: str) -> dict[str, Any]:
        """A person's new name, everywhere they show; "taken" when someone else has it."""
        if not isinstance(person_id, str):
            return {"ok": False, "reason": "unknown"}
        if not isinstance(name, str):
            return {"ok": False, "reason": "invalid"}
        with self._db() as conn:
            result = PersonStore(conn).rename(person_id, name)
        return {"ok": True} if result == "ok" else {"ok": False, "reason": result}

    def remove_person(self, person_id: str) -> dict[str, Any]:
        """Remove from all meetings: the person is forgotten, and their meetings say "Them"
        again."""
        if not isinstance(person_id, str):
            return {"ok": False}
        with self._db() as conn:
            return {"ok": PersonStore(conn).remove(person_id)}

    def recording_state(self) -> dict[str, Any]:
        return self._control.state()

    # --- the Assistant (spec §5.11): each call returns at once, and an answer is written as
    # `assistant.delta` and `assistant.updated` events, then `chats.changed`. Content: no logs.

    def list_chats(self) -> list[dict[str, Any]]:
        """Every chat, kept or not, the one changed last first."""
        return [] if self._assistant is None else self._assistant.list_chats()

    def open_chat(self, chat_id: str) -> dict[str, Any] | None:
        """A chat with its messages and its summary's meter, or null for no such chat."""
        if self._assistant is None or not isinstance(chat_id, str):
            return None
        return self._assistant.open_chat(chat_id)

    def assistant_starters(self) -> dict[str, Any]:
        """Which starter questions have rows to show, and whom the two about a person name."""
        return {} if self._assistant is None else self._assistant.starters()

    def ask_assistant(
        self,
        chat_id: str | None,
        mode: str,
        text: str,
        save: bool = True,
        preset: str | None = None,
        person_id: str | None = None,
    ) -> dict[str, Any]:
        """Ask in a chat, or in a new one (`chat_id` null): the chat, the question and the answer
        at once, or a refusal (`invalid`, `recording`, `note`, `busy` naming the chat whose
        answer is being written, `unknown`)."""
        typed = (
            _optional_str(chat_id)
            and isinstance(mode, str)
            and isinstance(text, str)
            and isinstance(save, bool)
            and _optional_str(preset)
            and _optional_str(person_id)
        )
        if self._assistant is None or not typed:
            return {"ok": False, "reason": "invalid"}
        return self._assistant.ask(chat_id, mode, text, save, preset, person_id)

    def stop_reply(self, message_id: str) -> dict[str, Any]:
        """Stop the answer being written: it shows "Stopped" at once, with its text so far."""
        if self._assistant is None or not isinstance(message_id, str):
            return {"ok": False, "reason": "invalid"}
        return self._assistant.stop(message_id)

    def regenerate(self, message_id: str, steer: str) -> dict[str, Any]:
        """Answer the chat's last General answer again: "again", "shorter" or "longer"."""
        if self._assistant is None or not isinstance(message_id, str):
            return {"ok": False, "reason": "invalid"}
        if not isinstance(steer, str):
            return {"ok": False, "reason": "invalid"}
        return self._assistant.regenerate(message_id, steer)

    def choose(self, message_id: str, what: str, index: int, label: str) -> dict[str, Any]:
        """Pick an answer's choice or chip (`what`: "choice" or "chip"), by its place there."""
        typed = (
            isinstance(message_id, str)
            and isinstance(what, str)
            and type(index) is int
            and isinstance(label, str)
        )
        if self._assistant is None or not typed:
            return {"ok": False, "reason": "invalid"}
        return self._assistant.choose(message_id, what, index, label)

    def rename_chat(self, chat_id: str, title: str) -> dict[str, Any]:
        """The owner's title for a chat: no proposed title replaces it."""
        if self._assistant is None or not isinstance(chat_id, str) or not isinstance(title, str):
            return {"ok": False, "reason": "invalid"}
        return self._assistant.rename(chat_id, title)

    def delete_chat(self, chat_id: str) -> dict[str, Any]:
        """Delete a chat for good, a reply in it stopped first."""
        if self._assistant is None or not isinstance(chat_id, str):
            return {"ok": False, "reason": "invalid"}
        return self._assistant.delete(chat_id)

    def continue_chat(self, chat_id: str) -> dict[str, Any]:
        """A new chat that carries this one's summary: {"ok": true, "chat"}."""
        if self._assistant is None or not isinstance(chat_id, str):
            return {"ok": False, "reason": "invalid"}
        return self._assistant.continue_chat(chat_id)

    def prepare_assistant(self, mode: str) -> dict[str, Any]:
        """Warm the model for the mode as the page opens, when nothing else needs it."""
        if self._assistant is None or not isinstance(mode, str):
            return {"ok": False}
        return self._assistant.prepare(mode)

    # --- settings --------------------------------------------------------------------------

    def get_settings(self) -> dict[str, Any]:
        settings = self._control.settings
        return {
            "theme": settings.theme,
            "note_model": settings.llm.model,
            "default_note_model": LlmSettings().model,
            "embedding_model": settings.llm.embedding_model,
            "engine": settings.llm.engine,
            "setup_profile": settings.setup.profile,
            "owner_name": settings.owner_name,
            "web_answers": settings.web_answers,
            "remind_at": f"{settings.reminders.morning:%H:%M}",
            "in_tray": settings.reminders.in_tray,
            "with_windows": starts_with_windows(),
            "data_dir": str(self._db_path.parent),
            "version": self._version,
            # the owner's own Ollama is installed, so Evra can start it when it isn't running
            "ollama_app": self._ollama is not None and self._ollama.can_start_owner(settings.llm),
        }

    def start_ollama(self) -> dict[str, Any]:
        """Start the Ollama the owner installed, when it isn't answering, and wait until it does:
        {"ok", "result"}, the result "running", "started", or why not ("not_installed",
        "no_answer", "failed", "not_theirs")."""
        if self._ollama is None:
            return {"ok": False, "result": "not_installed"}
        result = self._ollama.start_owner(self._control.settings.llm)
        return {"ok": result in ("running", "started"), "result": result}

    def set_theme(self, theme: str) -> dict[str, Any]:
        chosen = THEMES.get(theme) if isinstance(theme, str) else None
        if chosen is None:
            return {"ok": False}
        return {"ok": self._control.set_theme(chosen)}

    def set_web_answers(self, on: bool) -> dict[str, Any]:
        """Let General look things up on the allowed web sources, or not: {"ok"}."""
        if not isinstance(on, bool):
            return {"ok": False}
        saved = self._control.set_web_answers(on)
        log.info("web_answers_set", on=on, saved=saved)
        return {"ok": saved}

    def set_reminder_time(self, clock: str) -> dict[str, Any]:
        """When a reminder comes on a day said with no time: "HH:MM". Those already set stay."""
        morning = clock_time(clock)
        if morning is None:
            return {"ok": False}
        return {"ok": self._change_reminders(morning=morning)}

    def set_in_tray(self, on: bool) -> dict[str, Any]:
        """Closing the window keeps Evra by the clock while a reminder waits, or not."""
        if not isinstance(on, bool):
            return {"ok": False}
        return {"ok": self._change_reminders(in_tray=on)}

    def set_with_windows(self, on: bool) -> dict[str, Any]:
        """Start Evra by the clock when the owner signs in to Windows, or not."""
        if not isinstance(on, bool):
            return {"ok": False}
        return {"ok": start_with_windows(on)}

    def _change_reminders(self, **changes: object) -> bool:
        return self._control.change_settings(
            lambda s: s.model_copy(update={"reminders": s.reminders.model_copy(update=changes)})
        )

    def set_title_bar(self, dark: bool) -> dict[str, Any]:
        """The page turned dark (or light): the window's title bar takes its colours."""
        if not isinstance(dark, bool) or self._title_bar is None:
            return {"ok": False}
        return {"ok": self._title_bar.show(dark=dark)}

    def set_owner_name(self, name: str) -> dict[str, Any]:
        """What Evra calls the owner ("" for no name), tidied as it is kept: {"ok", "name"}.
        A name that can't be kept (too long, control characters) is refused. The name is
        content: the log gets whether there is one."""
        cleaned = clean_owner_name(name) if isinstance(name, str) else None
        if cleaned is None:
            return {"ok": False}
        saved = self._control.set_owner_name(cleaned)
        log.info("owner_name_set", named=bool(cleaned), saved=saved)
        return {"ok": saved, "name": cleaned}

    def guess_owner_name(self) -> dict[str, str]:
        """The name Windows has for the owner, tidied, for the welcome's name box to start with:
        {"name"}, "" when Windows has none Evra would keep. An account's email or a login with
        its domain is not a name. Nothing is saved. A name is content: never logged."""
        try:
            raw = self._guess_name()
        except Exception as exc:
            log.warning("owner_name_not_guessed", error=type(exc).__name__)
            return {"name": ""}
        if not isinstance(raw, str) or "@" in raw or "\\" in raw:
            return {"name": ""}
        return {"name": clean_owner_name(raw) or ""}

    def set_note_model(self, model: str) -> dict[str, Any]:
        if not isinstance(model, str) or not MODEL_NAME.fullmatch(model):
            return {"ok": False}
        if is_cloud_model_name(model):
            return {"ok": False}
        return {"ok": self._control.set_note_model(model)}

    def list_note_models(self) -> dict[str, Any]:
        return self._control.note_models()

    # --- first-run setup (evra.setup): the window's setup page -----------------------------

    def setup_state(self) -> dict[str, Any]:
        """Whether setup is behind the owner, the run in progress (or the last one), and the
        last look at the PC. Without a setup service the app counts as set up."""
        if self._setup is None:
            return {"done": True, "profile": "", "run": None, "check": None}
        return self._setup.state()

    def check_setup(self) -> dict[str, Any]:
        """Look at the PC and suggest a setup. Downloads nothing."""
        if self._setup is None:
            return {"ok": False}
        return {"ok": True, **self._setup.check()}

    def start_setup(self, profile: str) -> dict[str, Any]:
        """Download and check what `profile` needs: the owner chose it and pressed the
        button. Progress comes as `setup.state` and `setup.progress` events."""
        if (
            self._setup is None
            or not isinstance(profile, str)
            or not SETUP_CHOICE.fullmatch(profile)
        ):
            return {"ok": False, "reason": "invalid"}
        return self._setup.start(profile)

    def stop_setup(self) -> dict[str, Any]:
        if self._setup is None:
            return {"ok": False}
        return self._setup.stop()

    def skip_setup(self) -> dict[str, Any]:
        """Set up later: the app opens; notes wait until the owner sets them up."""
        if self._setup is None:
            return {"ok": False}
        return self._setup.skip()

    # --- Evra's voices (Settings, Talk): changes come as `voice.state` events, a sample that
    # could not be heard as `voice.failed`. The service knows which voices and places exist.

    def voice_state(self) -> dict[str, Any] | None:
        return None if self._voices is None else self._voices.state()

    def download_voices(self) -> dict[str, Any]:
        """Download what is missing of the voices: the owner pressed the button."""
        if self._voices is None:
            return {"ok": False, "reason": "invalid"}
        return self._voices.download()

    def stop_voice_download(self) -> dict[str, Any]:
        if self._voices is None:
            return {"ok": False, "reason": "invalid"}
        return self._voices.stop_download()

    def play_voice(self, voice_id: str) -> dict[str, Any]:
        """Play a voice's sample, instead of the one playing. Choosing it is `set_voice`."""
        if self._voices is None or not isinstance(voice_id, str):
            return {"ok": False, "reason": "invalid"}
        return self._voices.play(voice_id)

    def stop_voice(self) -> dict[str, Any]:
        if self._voices is None:
            return {"ok": False, "reason": "invalid"}
        return self._voices.stop_playing()

    def set_voice(self, voice_id: str) -> dict[str, Any]:
        if self._voices is None or not isinstance(voice_id, str):
            return {"ok": False, "reason": "invalid"}
        return self._voices.set_voice(voice_id)

    def set_talk_starts_in(self, where: str) -> dict[str, Any]:
        """Where a talk starts: "general" or "meetings"."""
        if self._voices is None or not isinstance(where, str):
            return {"ok": False, "reason": "invalid"}
        return self._voices.set_starts_in(where)

    # --- Talk, a hands-free conversation in a chat: how it goes comes as `talk.state`,
    # `talk.level` and `talk.turn` events, its answers as `assistant.updated`. Content: no logs.

    def talk_start(
        self, chat_id: str | None, save: bool = True, mode: str | None = None
    ) -> dict[str, Any]:
        """Turn the microphone on: the owner pressed Talk, in a chat or for a new one (`chat_id`
        null), on the side they picked by hand (`mode`) or the one in Settings.
        Returns {"ok": true, "chat"} once it listens, or a refusal: `invalid`, `recording`, `note`,
        `busy` (naming the chat that is being answered), `unknown`, `no_model`, `no_voice`,
        `no_speech_model`, `mic` (with its `error` and `hint`), or `ended` when the owner ended it
        before it had opened."""
        if self._talk is None or not _optional_str(chat_id) or not isinstance(save, bool):
            return {"ok": False, "reason": "invalid"}
        return self._talk.start(chat_id, save, self._control.mic_name, mode)

    def talk_say(self, text: str) -> dict[str, Any]:
        """Type instead of speaking: one more turn, answered aloud."""
        if self._talk is None or not isinstance(text, str):
            return {"ok": False, "reason": "invalid"}
        return self._talk.say(text)

    def talk_mode(self, mode: str) -> dict[str, Any]:
        """Move a running talk's switch: "general" or "meetings"."""
        if self._talk is None:
            return {"ok": False, "reason": "invalid"}
        return self._talk.set_mode(mode)

    def talk_skip(self) -> dict[str, Any]:
        """Cut the answer off while it is thought of or spoken; nothing while listening."""
        if self._talk is None:
            return {"ok": False, "reason": "invalid"}
        return self._talk.skip()

    def talk_end(self) -> dict[str, Any]:
        if self._talk is None:
            return {"ok": False, "reason": "invalid"}
        return self._talk.end()

    def talk_state(self) -> dict[str, Any] | None:
        """The last `talk.state`, for a window that opens or reloads."""
        return None if self._talk is None else self._talk.state()

    # --- documents -------------------------------------------------------------------------

    def list_documents(self) -> list[dict[str, Any]]:
        return [] if self._documents is None else self._documents.list()

    def add_documents(self) -> dict[str, Any]:
        """Asks Windows for files (the picker is the only source of paths) and adds them."""
        if self._documents is None:
            return {"added": [], "refused": []}
        paths = self._pick_files()
        if not paths:  # cancelled
            return {"added": [], "refused": []}
        return self._documents.add(paths)

    def remove_document(self, document_id: str) -> dict[str, Any]:
        if self._documents is None or not isinstance(document_id, str):
            return {"ok": False}
        return self._documents.remove(document_id)

    def open_document(self, document_id: str) -> dict[str, Any]:
        """The stored copy, in the program Windows uses for its type."""
        if self._documents is None or not isinstance(document_id, str):
            return {"ok": False}
        return self._documents.open(document_id)

    def open_data_folder(self) -> dict[str, Any]:
        try:
            self._open_folder(self._db_path.parent)
        except OSError as exc:
            log.warning("data_folder_not_opened", error=type(exc).__name__)
            return {"ok": False}
        return {"ok": True}

    def open_link(self, url: str) -> dict[str, Any]:
        """A source's link, in the default browser: only http:// and https:// with a host."""
        if not is_web_link(url):
            return {"ok": False}
        try:
            self._open_url(url)
        except OSError as exc:
            log.warning("link_not_opened", error=type(exc).__name__)
            return {"ok": False}
        return {"ok": True}

    @contextlib.contextmanager
    def _db(self) -> Iterator[sqlite3.Connection]:
        conn = connect(self._db_path)
        try:
            yield conn
        finally:
            conn.close()
