"""Ollama's housekeeping, for first-run setup and Settings: its version, the models it holds and
their size, pulling a model with progress, and removing one.

The server is the same loopback Ollama the notes use (the owner's, or the copy Evra runs:
`evra.setup.engine`). A pull goes over `evra.llm.stream.OllamaConnection`, so a `Cancel` stops
it at once; Ollama keeps what it fetched and the next pull of the model carries on from there
(`spikes/ollama_managed.py`: stopped at 40%, the second pull started at 255 of 639 MB). Ollama
checks each layer's SHA-256 itself before it writes the manifest.

Errors never carry Ollama's text: a failed pull says only its kind (`PullFailure`).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.ollama import (
    OllamaHttp,
    call_ollama,
    is_cloud_model_name,
    is_loopback_url,
    is_remote_entry,
)
from evra.llm.provider import LlmConfigError, LlmError, LlmModelMissing
from evra.llm.stream import OllamaConnection

# Quick calls (version, list, delete) answer at once from a running server.
QUICK_TIMEOUT_S = 10.0
# A pull sends a progress line whenever bytes arrive. Ollama checks a layer's SHA-256 before it
# says "success", which on a slow disk takes a while for an 8 GB model, so a silence this long
# means the download has stalled.
PULL_SILENCE_S = 600.0

PullFailure = Literal["not_found", "network", "disk", "error"]
Progress = Callable[[int, int], None]  # bytes fetched, bytes in all layers seen so far


class PullFailed(LlmError):
    """A pull Ollama could not finish. `reason`: "not_found" (no such model in Ollama's
    library), "network", "disk" (no space left), or "error"."""

    def __init__(self, model: str, reason: PullFailure) -> None:
        super().__init__(f"could not download {model!r} ({reason})")
        self.model = model
        self.reason = reason


@dataclass(frozen=True)
class InstalledModel:
    name: str
    size: int  # bytes on disk


_NETWORK_WORDS = (
    "dial tcp",
    "lookup ",
    "timeout",
    "tls",
    "eof",
    "connection",
    "network",
    "unreachable",
)


def pull_failure(text: str) -> PullFailure:
    """The kind of an error line from /api/pull (its text is never kept)."""
    lowered = text.lower()
    if "file does not exist" in lowered or "not found" in lowered:
        return "not_found"
    if "not enough space" in lowered or "no space left" in lowered:
        return "disk"
    if any(word in lowered for word in _NETWORK_WORDS):
        return "network"
    return "error"


_VERSION = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def version_at_least(found: str, minimum: str) -> bool:
    """Whether Ollama's version (`0.34.4`, `0.34.4-rc1`) is `minimum` or later. A version that
    cannot be read is not."""
    have, need = _VERSION.match(found), _VERSION.match(minimum)
    if have is None or need is None:
        return False
    return tuple(map(int, have.groups())) >= tuple(map(int, need.groups()))


class OllamaAdmin:
    def __init__(
        self,
        base_url: str,
        *,
        http: Any = None,
        connection: Callable[[], OllamaConnection] | None = None,
    ) -> None:
        if not is_loopback_url(base_url):
            raise LlmConfigError(f"{APP_NAME} only uses an LLM on this computer")
        self._base_url = base_url
        self._http: Any = http or OllamaHttp(base_url, timeout_s=QUICK_TIMEOUT_S)
        self._connection = connection or self._new_connection

    def _new_connection(self) -> OllamaConnection:
        return OllamaConnection(self._base_url, timeout_s=PULL_SILENCE_S)

    def version(self) -> str:
        """Ollama's version. LlmUnavailable when nothing answers."""
        reply = call_ollama(self._http, "GET", "/api/version", timeout_s=QUICK_TIMEOUT_S)
        return str(reply.get("version") or "")

    def installed(self) -> list[InstalledModel]:
        """The models on this computer, by name, with their size. Cloud models are left out."""
        reply = call_ollama(self._http, "GET", "/api/tags", timeout_s=QUICK_TIMEOUT_S)
        models = [
            InstalledModel(str(entry["model"]), int(entry.get("size") or 0))
            for entry in reply.get("models") or []
            if isinstance(entry, dict)
            and entry.get("model")
            and not is_cloud_model_name(str(entry["model"]))
            and not is_remote_entry(entry)
        ]
        return sorted(models, key=lambda m: m.name)

    def pull(
        self, model: str, on_progress: Progress | None = None, *, cancel: Cancel | None = None
    ) -> None:
        """Download `model` into Ollama's store. `on_progress` hears the bytes fetched and the
        bytes of every layer seen so far whenever they change. PullFailed when Ollama reports an
        error or the reply ends before "success"; LlmCancelled when `cancel` is set (what was
        fetched stays for the next pull); LlmUnavailable when Ollama goes away."""
        layers: dict[str, tuple[int, int]] = {}
        last = (-1, -1)
        lines = self._connection().post_lines(
            "/api/pull", {"model": model, "stream": True}, cancel=cancel
        )
        try:
            for line in lines:
                if "error" in line:
                    raise PullFailed(model, pull_failure(str(line["error"])))
                digest, total = line.get("digest"), line.get("total")
                if isinstance(digest, str) and isinstance(total, int):
                    layers[digest] = (int(line.get("completed") or 0), total)
                    now = (sum(d for d, _ in layers.values()), sum(t for _, t in layers.values()))
                    if now != last and on_progress is not None:
                        on_progress(*now)
                    last = now
                if line.get("status") == "success":
                    return
        finally:
            lines.close()
        raise PullFailed(model, "error")

    def delete(self, model: str) -> bool:
        """Remove `model` from Ollama's store. False when it was not there."""
        try:
            call_ollama(
                self._http,
                "DELETE",
                "/api/delete",
                {"model": model},
                model=model,
                timeout_s=QUICK_TIMEOUT_S,
            )
        except LlmModelMissing:
            return False
        return True
