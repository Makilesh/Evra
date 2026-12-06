"""Ollama provider (BUILD.md D4). Evra is a client of a loopback Ollama server; the listener is
Ollama's own.

Ollama's REST API is spoken with the standard library (the `ollama` package's HTTP stack pulls
in an MPL-2.0 dependency). Proxies are never used and redirects are refused, so a transcript
cannot leave the machine. Endpoints and fields were checked against Ollama 0.34.4 and the
official client's source: POST /api/chat, GET /api/tags, GET /api/ps, POST /api/generate.

The assistant's calls (every stream, and a JSON call given a `cancel`) go over
`evra.llm.stream`, which another thread can cut; the rest keep `OllamaHttp`.
"""

from __future__ import annotations

import contextlib
import http.client as http_client
import ipaddress
import json
import math
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any
from urllib.parse import urlsplit

from evra.config import LlmSettings
from evra.constants import APP_NAME
from evra.llm.cancel import Cancel
from evra.llm.provider import (
    ChatChunk,
    ChatMessage,
    ChatResult,
    LlmConfigError,
    LlmError,
    LlmModelMissing,
    LlmNotLocal,
    LlmTimeout,
    LlmUnavailable,
    Sampling,
)
from evra.llm.stream import OllamaConnection, OllamaStatus, stop_if_set


def is_loopback_url(url: str) -> bool:
    try:
        host = urlsplit(url).hostname or ""
    except ValueError:
        return False
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def is_cloud_model_name(name: str) -> bool:
    """Ollama's cloud models carry a `cloud` tag: `gemma4:cloud`, `gemma4:31b-cloud`."""
    _, sep, tag = name.rpartition(":")
    tag = tag.lower()
    return bool(sep) and (tag == "cloud" or tag.endswith("-cloud"))


def is_remote_entry(entry: Mapping[str, Any]) -> bool:
    """An /api/tags entry that runs in Ollama's cloud."""
    return bool(entry.get("remote_host") or entry.get("remote_model"))


def listed_names(model: str) -> set[str]:
    """The names /api/tags may list a model under: one named without a tag is `:latest`."""
    return {model} if ":" in model else {model, model + ":latest"}


# The embedding model's context, sent with every /api/embed so Ollama loads it once at this
# size (a different size reloads it). 2.21 GiB of VRAM at Ollama's default 4096, 1.63 GiB here,
# with the same vectors; at least 4x Evra's longest input (a 600-character point as a query,
# 321 tokens). A longer input is cut at its end (`truncate`). DECISIONS.md, 2026-11-26.
EMBED_NUM_CTX = 1536


def _unit(vector: list[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    return [x / norm for x in vector] if norm else vector


def _sampled(sampling: Sampling) -> dict[str, float]:
    """The sampling's options, only those it sets. They reload nothing (the spike's Q4)."""
    options = {"temperature": sampling.temperature}
    if sampling.top_p is not None:
        options["top_p"] = sampling.top_p
    if sampling.top_k is not None:
        options["top_k"] = sampling.top_k
    return options


def _seconds(nanoseconds: Any) -> float:
    return float(nanoseconds or 0) / 1e9


def _chunk(line: Mapping[str, Any]) -> ChatChunk:
    """One NDJSON line of /api/chat: its deltas, and the counts on the last line. With `think:
    false` the text holds no thought marker (the spike's Q1), so nothing is stripped."""
    message = line.get("message")
    if not isinstance(message, dict):
        message = {}
    text = str(message.get("content") or "")
    thinking = str(message.get("thinking") or "")
    if not line.get("done"):
        return ChatChunk(text=text, thinking=thinking)
    return ChatChunk(
        text=text,
        thinking=thinking,
        done=True,
        tokens_in=int(line.get("prompt_eval_count") or 0),
        tokens_out=int(line.get("eval_count") or 0),
        cached_tokens=int(line.get("prompt_eval_cached_count") or 0),
        seconds=_seconds(line.get("total_duration")),
        load_seconds=_seconds(line.get("load_duration")),
        truncated=line.get("done_reason") == "length",
    )


@contextlib.contextmanager
def _model_named(model: str) -> Iterator[None]:
    """A 404 on the assistant's connection names the missing model, as `_call` does."""
    try:
        yield
    except OllamaStatus as exc:
        if exc.code == 404:
            raise LlmModelMissing(model) from None
        raise


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None  # urllib then raises HTTPError for the 3xx


class OllamaHttp:
    """JSON over HTTP to one Ollama server: no proxies, no redirects."""

    def __init__(self, base_url: str, *, timeout_s: float) -> None:
        self._base = base_url.rstrip("/")
        self._timeout = timeout_s
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirects())

    def request(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Any:
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = urllib.request.Request(
            self._base + path,
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        with self.opener.open(request, timeout=self._timeout) as response:
            return json.loads(response.read())


class OllamaProvider:
    name = "ollama"

    def __init__(
        self,
        settings: LlmSettings,
        *,
        http: Any = None,
        clock: Callable[[], float] = time.perf_counter,
        connection: Callable[[], OllamaConnection] | None = None,
    ) -> None:
        if not is_loopback_url(settings.ollama_url):
            raise LlmConfigError(
                f"{APP_NAME} only uses an LLM on this computer: ollama_url must be 127.0.0.1 or"
                " localhost"
            )
        self._settings = settings
        self._clock = clock
        self._http: Any = http or OllamaHttp(settings.ollama_url, timeout_s=settings.timeout_s)
        self._tags: list[Mapping[str, Any]] | None = None
        # the assistant's calls: a connection each, which a Cancel can cut (`evra.llm.stream`)
        self._connection = connection or self._new_connection

    def _new_connection(self) -> OllamaConnection:
        return OllamaConnection(self._settings.ollama_url, timeout_s=self._settings.timeout_s)

    def chat_json(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        schema: Mapping[str, Any],
        *,
        max_output_tokens: int | None = None,
        cancel: Cancel | None = None,
    ) -> ChatResult:
        """With `cancel` (the assistant's calls), the same body goes over a connection another
        thread can cut, with `truncate: false`: a prompt over the context raises LlmTooLong
        instead of being cut. Without it, the call is the note's, as it always was."""
        stop_if_set(cancel)  # before the local-model check too: a stopped call sends nothing
        self._ensure_local(model)
        s = self._settings
        started = self._clock()
        body = {
            "model": model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "stream": False,
            "format": dict(schema),
            "options": {
                "num_ctx": s.num_ctx,
                "temperature": 0,
                "num_predict": max_output_tokens or s.max_output_tokens,
            },
            "keep_alive": s.keep_alive,
            "think": s.think,
        }
        if cancel is None:
            response = self._call("POST", "/api/chat", body, model=model)
        else:
            with _model_named(model):
                response = self._connection().post_json(
                    "/api/chat", {**body, "truncate": False}, cancel=cancel
                )
        message = response.get("message") or {}
        return ChatResult(
            content=str(message.get("content") or ""),
            tokens_in=int(response.get("prompt_eval_count") or 0),
            tokens_out=int(response.get("eval_count") or 0),
            seconds=self._clock() - started,
            truncated=response.get("done_reason") == "length",
            cached_tokens=int(response.get("prompt_eval_cached_count") or 0),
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
        """The assistant's streamed reply: a chunk per line of Ollama's, its text and thinking
        deltas apart, then a `done` chunk with the counts. The runner options are the settings'
        on every call (any other num_ctx would reload the model); the sampling sends only what it
        sets. `truncate: false` refuses a prompt over the context (LlmTooLong) instead of cutting
        it. An error line raises LlmError without its text; a set `cancel` raises LlmCancelled."""
        stop_if_set(cancel)  # before the local-model check too: a stopped call sends nothing
        self._ensure_local(model)
        s = self._settings
        lines = self._connection().post_lines(
            "/api/chat",
            {
                "model": model,
                "messages": [{"role": m.role, "content": m.content} for m in messages],
                "stream": True,
                "options": {
                    "num_ctx": s.num_ctx,
                    "num_predict": max_output_tokens,
                    **_sampled(sampling),
                },
                "keep_alive": s.keep_alive,
                "think": think,
                "truncate": False,
            },
            cancel=cancel,
        )
        try:
            with _model_named(model):
                for line in lines:
                    if "error" in line:
                        raise LlmError("Ollama sent an error")
                    chunk = _chunk(line)
                    yield chunk
                    if chunk.done:
                        return
        finally:
            lines.close()  # ends the call at once, whether done, failed or dropped
        raise LlmError("Ollama ended the reply before it was done")

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        """One POST /api/embed for all texts. Ollama does not document normalised output, so
        every vector is scaled to unit length here."""
        self._ensure_local(model)
        if not texts:
            return []
        response = self._call(
            "POST",
            "/api/embed",
            {
                "model": model,
                "input": list(texts),
                "truncate": True,
                "keep_alive": self._settings.keep_alive,
                "options": {"num_ctx": EMBED_NUM_CTX},
            },
            model=model,
        )
        raw = response.get("embeddings")
        if not isinstance(raw, list) or len(raw) != len(texts):
            raise LlmError("Ollama sent a reply without embeddings")
        try:
            vectors = [_unit([float(x) for x in vector]) for vector in raw]
        except (TypeError, ValueError):
            raise LlmError("Ollama sent a reply without embeddings") from None
        # a cosine needs two whole vectors of one size: anything else is Ollama's error here,
        # so the meaning check falls back to the word check instead of crashing
        if not vectors[0] or any(len(v) != len(vectors[0]) for v in vectors):
            raise LlmError("Ollama sent embeddings that are empty or of different sizes")
        return vectors

    def installed_models(self) -> list[str]:
        return sorted(
            str(m["model"])
            for m in self._listing(refresh=True)
            if m.get("model")
            and not is_cloud_model_name(str(m["model"]))
            and not is_remote_entry(m)
        )

    def _listing(self, *, refresh: bool = False) -> list[Mapping[str, Any]]:
        if self._tags is None or refresh:
            listing = self._call("GET", "/api/tags").get("models", [])
            self._tags = [m for m in listing if isinstance(m, dict)]
        return self._tags

    def _ensure_local(self, model: str) -> None:
        """Refuse a cloud model before any text is sent. The name tells for `:cloud` tags; the
        /api/tags entry (`remote_host`, `remote_model`) tells for the rest. A model that is not
        listed is left to the call, which answers 404."""
        if is_cloud_model_name(model):
            raise LlmNotLocal(model)
        wanted = listed_names(model)
        for entry in self._listing():
            if (str(entry.get("model")) in wanted or str(entry.get("name")) in wanted) and (
                is_remote_entry(entry)
            ):
                raise LlmNotLocal(model)

    def gpu_share(self, model: str) -> float | None:
        """Share of a loaded model held in VRAM (1.0 = fully on the GPU), or None if not loaded."""
        for loaded in self._call("GET", "/api/ps").get("models", []):
            if loaded.get("model") == model and loaded.get("size"):
                return float(loaded.get("size_vram") or 0) / float(loaded["size"])
        return None

    def load(self, model: str) -> None:
        """A generate request with no prompt only loads the model. It asks for the context
        size every chat uses: loaded at any other size, the next chat would load it again."""
        self._ensure_local(model)
        s = self._settings
        self._call(
            "POST",
            "/api/generate",
            {"model": model, "keep_alive": s.keep_alive, "options": {"num_ctx": s.num_ctx}},
            model=model,
        )

    def unload(self, model: str) -> None:
        self._ensure_local(model)
        self._call("POST", "/api/generate", {"model": model, "keep_alive": 0}, model=model)

    def _call(
        self,
        method: str,
        path: str,
        body: Mapping[str, Any] | None = None,
        *,
        model: str | None = None,
    ) -> Any:
        return call_ollama(
            self._http, method, path, body, model=model, timeout_s=self._settings.timeout_s
        )


def call_ollama(
    http: Any,
    method: str,
    path: str,
    body: Mapping[str, Any] | None = None,
    *,
    model: str | None = None,
    timeout_s: float,
) -> dict[str, Any]:
    """One JSON call over `OllamaHttp` (or a fake), its failures as Evra's errors, never with
    Ollama's text: a 404 for a named model is LlmModelMissing, refused or cut off LlmUnavailable,
    no answer in `timeout_s` LlmTimeout."""
    try:
        reply = http.request(method, path, body)
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 404 and model is not None:
            raise LlmModelMissing(model) from None
        raise LlmError(f"Ollama answered HTTP {exc.code}") from None
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, TimeoutError):
            raise LlmTimeout(f"no answer within {timeout_s:.0f} s") from None
        raise LlmUnavailable("Ollama is not running") from None
    except TimeoutError:
        raise LlmTimeout(f"no answer within {timeout_s:.0f} s") from None
    except (OSError, http_client.HTTPException):  # refused, reset, cut-off reply
        raise LlmUnavailable("Ollama is not running") from None
    except ValueError:
        raise LlmError("Ollama sent a reply that is not JSON") from None
    if not isinstance(reply, dict):
        raise LlmError("Ollama sent a reply that is not a JSON object")
    return reply
