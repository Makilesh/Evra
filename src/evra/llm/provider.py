"""LLM provider interface (BUILD.md D4). Structured calls, whose reply is JSON for a schema, and
the assistant's streamed chats, whose reply arrives as it is written. Any call the assistant
makes can be stopped from another thread (`evra.llm.cancel.Cancel`).

Errors never carry prompt or reply text, only what went wrong.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from evra.llm.cancel import Cancel


class LlmError(Exception):
    """Base class for LLM failures."""


class LlmUnavailable(LlmError):
    """The LLM server is not running or went away."""


class EngineFailed(LlmUnavailable):
    """Evra's own copy of Ollama (`evra.setup.engine`) is not installed, or did not start.
    The notes and the Assistant treat it as any Ollama that is not running; the window tells
    the owner to set up AI models instead of starting Ollama."""


class LlmModelMissing(LlmError):
    def __init__(self, model: str) -> None:
        super().__init__(f"model {model!r} is not installed")
        self.model = model


class LlmNotLocal(LlmError):
    """The model runs in Ollama's cloud, so the text would leave this computer."""

    def __init__(self, model: str) -> None:
        super().__init__(f"model {model!r} runs in Ollama's cloud")
        self.model = model


class LlmTimeout(LlmError):
    """No answer within the configured time."""


class LlmConfigError(LlmError):
    """The LLM settings are not allowed (for example a non-local server)."""


class LlmCancelled(LlmError):
    """Stopped from another thread (`Cancel.set`): `reason` says why ("stopped" by the owner,
    "recording", "title"). The message is always "stopped"."""

    def __init__(self, reason: str = "stopped") -> None:
        super().__init__("stopped")
        self.reason = reason


class LlmTooLong(LlmError):
    """The prompt is longer than the model's context. The assistant's calls send `truncate:
    false`, so Ollama refuses such a prompt instead of silently cutting it."""

    def __init__(self) -> None:
        super().__init__("the prompt is longer than the model's context")


@dataclass(frozen=True)
class Sampling:
    """How a reply's tokens are drawn. Fields left None are not sent. Per-call sampling reloads
    nothing (DECISIONS "The Assistant spike", Q4)."""

    temperature: float = 0.0
    top_p: float | None = None
    top_k: int | None = None


JSON_SAMPLING = Sampling()
GEMMA_SAMPLING = Sampling(1.0, 0.95, 64)  # Gemma 4's card (spec §5.1)


@dataclass(frozen=True)
class ChatChunk:
    """One line of a streamed reply: what it adds to the text and, apart, to the thinking. The
    last (`done`) carries the counts, Ollama's own seconds, and whether the reply was cut at its
    output-token limit."""

    text: str = ""
    thinking: str = ""
    done: bool = False
    tokens_in: int = 0
    tokens_out: int = 0
    cached_tokens: int = 0
    seconds: float = 0.0
    load_seconds: float = 0.0
    truncated: bool = False


@dataclass(frozen=True)
class ChatMessage:
    role: str  # system | user | assistant
    content: str


@dataclass(frozen=True)
class ChatResult:
    content: str
    tokens_in: int
    tokens_out: int
    seconds: float
    truncated: bool  # the reply hit the output-token limit
    cached_tokens: int = 0  # prompt tokens Ollama reused from its cache


class LlmProvider(Protocol):
    name: str

    def chat_json(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        schema: Mapping[str, Any],
        *,
        max_output_tokens: int | None = None,
        cancel: Cancel | None = None,
    ) -> ChatResult:
        """`max_output_tokens`: this reply's room instead of the settings' (the context size
        stays, so the model is not reloaded). `cancel` (the assistant's calls) lets another
        thread stop the call, with LlmCancelled."""
        ...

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
        """A plain-text reply as it is written, a chunk at a time, the last one `done`. A set
        `cancel` ends it with LlmCancelled."""
        ...

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        """One unit-length vector per text, in order."""
        ...

    def installed_models(self) -> list[str]: ...

    def load(self, model: str) -> None:
        """Load the model now, so the next call does not wait for it."""
        ...

    def gpu_share(self, model: str) -> float | None:
        """Share of a loaded model held in VRAM (1.0 = all on the GPU), or None if not loaded."""
        ...
