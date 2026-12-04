"""The assistant's connection to Ollama. One `http.client` connection a call, to the host and port
of `ollama_url` (the provider has checked it is this computer), so that a `Cancel` can end the
call from another thread by shutting its socket and closing it: the blocked read then fails at
once (DECISIONS "The Assistant spike", Q3). http.client reads no proxy setting and follows no
redirect: a 3xx is an error status like any other. Note writing keeps its own path
(`evra.llm.ollama.OllamaHttp`).

Errors never carry the server's text, and nothing here logs."""

from __future__ import annotations

import contextlib
import http.client
import json
import socket
from collections.abc import Callable, Generator, Iterator, Mapping
from typing import Any
from urllib.parse import urlsplit

from evra.llm.cancel import Cancel
from evra.llm.provider import (
    LlmCancelled,
    LlmConfigError,
    LlmError,
    LlmTimeout,
    LlmTooLong,
    LlmUnavailable,
)

# An error status's body is read this far, only to tell its kind. With `truncate: false`, a prompt
# over the context is answered 400 with this error type (DECISIONS "The Assistant spike", Q5).
ERROR_BODY_BYTES = 64 * 1024
TOO_LONG_ERROR = b"exceed_context_size_error"

HttpConnectionFactory = Callable[[str, int | None, float], http.client.HTTPConnection]


class OllamaStatus(LlmError):
    """Ollama answered with an error status. Only its code is kept, never its body."""

    def __init__(self, code: int) -> None:
        super().__init__(f"Ollama answered HTTP {code}")
        self.code = code


def stop_if_set(cancel: Cancel | None) -> None:
    """LlmCancelled when `cancel` is set, so a call stopped before it starts sends nothing."""
    reason = None if cancel is None else cancel.reason
    if reason is not None:
        raise LlmCancelled(reason)


def _http_connection(host: str, port: int | None, timeout: float) -> http.client.HTTPConnection:
    return http.client.HTTPConnection(host, port, timeout=timeout)


def _shutter(sock: socket.socket) -> Callable[[], None]:
    """Ends the call from any thread: its blocked read fails at once. Shutting the socket tells
    Ollama to drop the request, and Ollama closes the connection, which wakes the read (the
    spike's 1 ms). On Windows a shutdown alone does not wake a read whose peer stays silent (a
    hung Ollama: measured 4.7 s, until it wrote), so the socket's handle is closed too, which
    does. `sock.close()` would not: the reply's file keeps the handle open. Detached, the socket
    object holds no handle, so the reader's next call on it fails at once. A reader already inside
    recv or send when the handle closes holds the old handle value for that call only (a window
    under a microsecond): were Windows to reuse the value just then, that one call could reach
    another socket (DECISIONS "The Assistant, step 1 measured")."""

    def shut() -> None:
        with contextlib.suppress(OSError):  # already shut or closed: the call is over anyway
            sock.shutdown(socket.SHUT_RDWR)
        with contextlib.suppress(OSError):
            socket.close(sock.detach())

    return shut


def _object(raw: bytes) -> dict[str, Any]:
    try:
        value = json.loads(raw)
    except ValueError:
        raise LlmError("Ollama sent a reply that is not JSON") from None
    if not isinstance(value, dict):
        raise LlmError("Ollama sent a reply that is not a JSON object")
    return value


class OllamaConnection:
    """POSTs JSON to Ollama on this computer, on a connection of its own for each call, which a
    `Cancel` can cut. Errors map as `OllamaProvider._call` maps them: refused or cut off is
    LlmUnavailable, no answer in `timeout_s` LlmTimeout, an error status OllamaStatus (LlmTooLong
    for a prompt over the context), and anything that fails after a stop LlmCancelled."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout_s: float,
        http_connection: HttpConnectionFactory = _http_connection,
    ) -> None:
        parts = urlsplit(base_url)
        try:
            port = parts.port
        except ValueError:
            raise LlmConfigError("ollama_url has a port that is not 0 to 65535") from None
        if parts.scheme != "http" or not parts.hostname:
            raise LlmConfigError("ollama_url must be an http:// address")
        self._host = parts.hostname
        self._port = port
        self._prefix = parts.path.rstrip("/")
        self._timeout = timeout_s
        self._open = http_connection

    def post_lines(
        self, path: str, body: Mapping[str, Any], *, cancel: Cancel | None
    ) -> Generator[dict[str, Any], None, None]:
        """Each line of a streamed (NDJSON) reply as it arrives; blank lines are skipped. A set
        `cancel` ends it with LlmCancelled; closing the generator ends the call."""
        with self._exchange(path, body, cancel) as response:
            while raw := self._read(response.readline, cancel):
                if raw.strip():
                    yield _object(raw)

    def post_json(
        self, path: str, body: Mapping[str, Any], *, cancel: Cancel | None
    ) -> dict[str, Any]:
        """The whole reply as one JSON object. A set `cancel` cuts it with LlmCancelled."""
        with self._exchange(path, body, cancel) as response:
            raw = self._read(response.read, cancel)
        return _object(raw)

    @contextlib.contextmanager
    def _exchange(
        self, path: str, body: Mapping[str, Any], cancel: Cancel | None
    ) -> Iterator[http.client.HTTPResponse]:
        """One POST on its own connection, attached to `cancel` until it is closed. An error status
        raises before any of the reply is read."""
        stop_if_set(cancel)
        data = json.dumps(body).encode("utf-8")
        conn = self._open(self._host, self._port, self._timeout)
        try:
            with self._mapped(cancel):
                conn.connect()
                if cancel is not None:
                    cancel.attach(_shutter(conn.sock))  # shuts it at once if already set
                conn.request(
                    "POST",
                    self._prefix + path,
                    body=data,
                    headers={"Content-Type": "application/json"},
                )
                response = conn.getresponse()
            if not 200 <= response.status < 300:
                raise self._status_error(response, cancel)
            yield response
        finally:
            if cancel is not None:
                cancel.detach()  # before the socket closes, so a late set() never touches it
            conn.close()

    def _status_error(self, response: http.client.HTTPResponse, cancel: Cancel | None) -> LlmError:
        detail = self._read(lambda: response.read(ERROR_BODY_BYTES), cancel)
        if response.status == 400 and TOO_LONG_ERROR in detail:
            return LlmTooLong()
        return OllamaStatus(response.status)

    def _read(self, read: Callable[[], bytes], cancel: Cancel | None) -> bytes:
        """One read of the reply. What arrives after a stop is not used."""
        with self._mapped(cancel):
            data = read()
        stop_if_set(cancel)
        return data

    @contextlib.contextmanager
    def _mapped(self, cancel: Cancel | None) -> Iterator[None]:
        """Transport failures as Evra's errors. Whatever fails after a stop is the stop: the
        closer is what made it fail (on Windows ConnectionAbortedError, or WinError 10038 for the
        closed handle; elsewhere a cut-off reply)."""
        try:
            yield
        except Exception as exc:
            reason = None if cancel is None else cancel.reason
            if reason is not None:
                raise LlmCancelled(reason) from None
            if isinstance(exc, TimeoutError):
                raise LlmTimeout(f"no answer within {self._timeout:.0f} s") from None
            if isinstance(exc, OSError | http.client.HTTPException):  # refused, reset, cut off
                raise LlmUnavailable("Ollama is not running") from None
            raise
