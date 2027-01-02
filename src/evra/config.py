"""User settings persisted as TOML (BUILD.md §5.5, §6.2, §8.1)."""

from __future__ import annotations

import os
import tomllib
import unicodedata
from collections.abc import Mapping
from datetime import datetime, time
from pathlib import Path
from typing import Literal

import structlog
import tomli_w
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    ValidationInfo,
    field_validator,
)

log = structlog.get_logger(__name__)

Mode = Literal["one_on_one", "meeting"]
Situation = Literal["call_headphones", "call_speakers", "in_person", "hybrid"]
Retention = Literal["7d", "30d", "90d", "forever"]
# Light by default; Dark or Match Windows ("system") in Settings (DECISIONS 2026-11-10)
Theme = Literal["light", "dark", "system"]
OWNER_NAME_MAX = 40  # what Evra calls the owner: a first name or a full one, in display type


def clean_owner_name(raw: str) -> str | None:
    """The owner's name as Evra keeps it: spaces collapsed, at most OWNER_NAME_MAX characters,
    no control characters. "" says no name. None when it can't be kept as typed. A name is
    content: it goes to the owner's window, never to a log."""
    cleaned = " ".join(raw.split())
    if len(cleaned) > OWNER_NAME_MAX or any(unicodedata.category(c) == "Cc" for c in cleaned):
        return None
    return cleaned


class LlmSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    provider: Literal["ollama"] = "ollama"
    # "external": the owner's own Ollama, at `ollama_url`. "managed": the copy Evra runs itself
    # on a port of its own (`evra.setup.engine`); `ollama_url` is then not used.
    engine: Literal["external", "managed"] = "external"
    model: str = "gemma4:12b"  # M3 bake-off, DECISIONS.md 2026-09-28
    ollama_url: str = "http://127.0.0.1:11434"
    num_ctx: int = Field(default=32768, ge=2048)  # never Ollama's 4k default: it truncates
    # estimated prompt tokens per pass, just under num_ctx - max_output_tokens (28,672); a pass
    # whose prompt Ollama still cuts is read in parts (DECISIONS.md "Budget 28,400 with parts
    # when Ollama cuts the prompt")
    context_budget: int = Field(default=28400, ge=1000)
    max_output_tokens: int = Field(default=4096, ge=256)
    # a longer call is read in ~10-minute parts, then combined (A2/A3); so is one whose prompt
    # does not fit (DECISIONS.md "Long calls: single pass up to 60 minutes, then parts")
    single_pass_minutes: int = Field(default=60, ge=0)
    keep_alive: str = "30s"  # short: the GPU is shared (BUILD.md §8.3)
    timeout_s: float = Field(default=600.0, gt=0)
    think: bool = False
    ask_keep_alive: str = "5m"  # a conversation about a meeting keeps the model warm
    ask_output_tokens: int = Field(default=1024, ge=256)
    embedding_model: str = "qwen3-embedding:0.6b"  # DECISIONS.md D17 changed, 2026-11-26
    ask_timeout_s: float = Field(default=180.0, gt=0)  # a hung Ollama blocks asking this long


# The setups with no AI model: "Set up later" and "Transcripts only" (evra.setup's LATER and
# TRANSCRIPTS). Recordings then keep their transcript and get no note.
NO_MODEL_SETUPS = frozenset({"later", "transcripts"})


class SetupSettings(BaseModel):
    """First-run setup (`evra.setup`): whether it is behind the owner, and what they chose."""

    model_config = ConfigDict(extra="ignore")

    done: bool = False  # finished, or put off, or an install from before first-run setup
    # the setup chosen: a profile in models.yaml ("best", "light"), "transcripts" (no AI
    # model), "later" (put off: no AI model yet), or "" (set up by hand, before first-run setup)
    profile: str = ""

    @property
    def notes_off(self) -> bool:
        """No AI model is set up, so a recording keeps its transcript and gets no note."""
        return self.profile in NO_MODEL_SETUPS


class TalkSettings(BaseModel):
    """Talking with Evra: its voice, and where a talk starts."""

    model_config = ConfigDict(extra="ignore")

    voice: str = "voice-1"  # an id in models.yaml; one that is gone reads as the first voice
    starts_in: Literal["general", "meetings"] = "general"

    @field_validator("voice", mode="before")
    @classmethod
    def _voice_id(cls, value: object) -> object:
        return value if isinstance(value, str) else "voice-1"

    @field_validator("starts_in", mode="before")
    @classmethod
    def _known_start(cls, value: object) -> object:
        return value if value in ("general", "meetings") else "general"


class ReminderSettings(BaseModel):
    """Reminders of tasks said in a chat."""

    model_config = ConfigDict(extra="ignore")

    morning: time = time(9)  # a reminder with a day and no time comes then
    in_tray: bool = True  # closing the window keeps Evra by the clock while one waits
    told: bool = False  # that Evra stays there has been said once

    @field_validator("morning", mode="before")
    @classmethod
    def _known_time(cls, value: object) -> object:
        return clock_time(value) or time(9)

    @field_validator("in_tray", "told", mode="before")
    @classmethod
    def _real_bool(cls, value: object, info: ValidationInfo) -> object:
        return value if isinstance(value, bool) else info.field_name == "in_tray"


def clock_time(value: object) -> time | None:
    """A time of day, or its "HH:MM"; None for anything else."""
    if isinstance(value, time):
        return value.replace(second=0, microsecond=0, tzinfo=None)
    try:
        return datetime.strptime(value, "%H:%M").time() if isinstance(value, str) else None
    except ValueError:
        return None


class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    default_mode: Mode = "one_on_one"
    default_situation: Situation = "call_headphones"
    mic_name: str = ""  # chosen in the window, by name ("" = Windows default; M3c)
    live_transcript: bool = True
    audio_retention: Retention = "30d"
    theme: Theme = "light"
    # what Evra calls the owner: asked on the welcome card, changed in Settings ("" = no name)
    owner_name: str = ""
    # General may look things up on the allowed web sources (off until the owner turns it on)
    web_answers: bool = False
    llm: LlmSettings = Field(default_factory=LlmSettings)
    setup: SetupSettings = Field(default_factory=SetupSettings)
    talk: TalkSettings = Field(default_factory=TalkSettings)
    reminders: ReminderSettings = Field(default_factory=ReminderSettings)

    @field_validator("theme", mode="before")
    @classmethod
    def _known_theme(cls, value: object) -> object:
        """An unknown value means light: one stale value never resets the whole file."""
        return value if value in ("light", "dark", "system") else "light"

    @field_validator("web_answers", mode="before")
    @classmethod
    def _real_bool(cls, value: object) -> object:
        """Only a real true turns it on; anything else in the file means off."""
        return value if isinstance(value, bool) else False

    @field_validator("talk", mode="before")
    @classmethod
    def _talk_table(cls, value: object) -> object:
        """Something else under that name means the defaults, and the rest of the file stays."""
        return value if isinstance(value, dict | TalkSettings) else {}

    @field_validator("reminders", mode="before")
    @classmethod
    def _reminders_table(cls, value: object) -> object:
        return value if isinstance(value, dict | ReminderSettings) else {}

    @field_validator("owner_name", mode="before")
    @classmethod
    def _kept_name(cls, value: object) -> object:
        """A name that can't be kept means no name, and the rest of the file stays."""
        return (clean_owner_name(value) if isinstance(value, str) else None) or ""


def load_settings(path: Path) -> Settings:
    """Load settings; a corrupt or invalid file is moved aside and defaults are used."""
    if not path.exists():
        return Settings()
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8-sig"))  # tolerate a Windows BOM
        return Settings.model_validate(data)
    except (tomllib.TOMLDecodeError, ValidationError, UnicodeDecodeError):
        backup = path.with_suffix(".toml.bad")
        path.replace(backup)
        log.warning("settings_invalid_reset", backup=str(backup))
        return Settings()


def save_settings(path: Path, settings: Settings) -> None:
    """Write atomically: temp file, then replace. Only values that differ from the defaults are
    written, so a later change to a default still reaches settings the user never touched."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".toml.tmp")
    tmp.write_text(tomli_w.dumps(settings.model_dump(exclude_defaults=True)), encoding="utf-8")
    tmp.replace(path)


def debug_enabled(environ: Mapping[str, str] | None = None) -> bool:
    """EVRA_DEBUG=1 is the only environment variable Evra reads."""
    env = os.environ if environ is None else environ
    return env.get("EVRA_DEBUG", "") == "1"
