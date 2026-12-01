"""Stop and the assistant's connection to Ollama (`evra.llm.cancel`, `evra.llm.stream`), over a
fake http.client connection: no socket is opened and Ollama is never called."""

from __future__ import annotations

import http.client
import io
import json
import socket
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

import pytest

from evra.config import LlmSettings
from evra.llm.cancel import Cancel
from evra.llm.ollama import OllamaProvider
from evra.llm.provider import (
    JSON_SAMPLING,
    ChatChunk,
    ChatMessage,
    LlmCancelled,
    LlmConfigError,
    LlmError,
    LlmModelMissing,
    LlmTimeout,
    LlmTooLong,
    LlmUnavailable,
)
from evra.llm.stream import OllamaConnection
from evra.notes.job import failure_reason
from tests.unit.notes.fakes import FakeProvider

URL = "http://127.0.0.1:11434"
HI = [ChatMessage("user", "hi")]
SCHEMA = {"type": "object"}
STOP_S = 1.0  # Stop's acceptance: the call ends within a second
WAIT_S = 5.0  # a hung fake read gives up after this long (its closer never ran)
# Ollama's answer to a prompt over num_ctx with `truncate: false` (the spike's Q5), with a marker
_OVER = {
    "error": {
        "code": 400,
        "message": (
            "request (33415 tokens) exceeds the available context size (32768 tokens), SECRET"
        ),
        "type": "exceed_context_size_error",
        "n_prompt_tokens": 33415,
        "n_ctx": 32768,
    }
}
TOO_LONG_BODY = json.dumps({"error": json.dumps(_OVER)}).encode()


@dataclass
class Answer:
    status: int = 200
    lines: tuple[Mapping[str, Any], ...] = ()  # NDJSON lines, then `body`
    body: bytes = b""
    error: BaseException | None = None  # raised once the data is read
    hang: bool = False  # once the data is read, wait to be woken (Ollama still writing)


# How a read blocked on a silent peer is woken (measured on this laptop, spikes/task3_stream):
# on Windows a shutdown does not wake it, closing the handle does, with WinError 10038; elsewhere
# a shutdown wakes it with an end of file. Ollama itself closes the connection on the shutdown,
# which wakes either (the spike's 1 ms); these fakes stay silent, so the closer alone must work.
WAKES = ["close", "shutdown"]


class FakeSocket:
    def __init__(self, wake: str) -> None:
        self.wake = wake
        self.woken = threading.Event()
        self.hows: list[int] = []
        self.detached = False

    def shutdown(self, how: int) -> None:
        self.hows.append(how)
        if self.wake == "shutdown":
            self.woken.set()

    def detach(self) -> int:
        self.detached = True
        if self.wake == "close":
            self.woken.set()
        return -1  # no handle: closing it fails harmlessly, never touching a real socket


class FakeResponse:
    def __init__(self, server: FakeServer, sock: FakeSocket, answer: Answer) -> None:
        self.status = answer.status
        self.server = server
        self.sock = sock
        self.answer = answer
        lines = b"".join(json.dumps(line).encode() + b"\n" for line in answer.lines)
        self.data = io.BytesIO(lines + answer.body)

    def _woken_read(self) -> bytes | None:
        """What a read gets once the socket is woken; None while it is not."""
        if not self.sock.woken.is_set():
            return None
        if self.sock.wake == "shutdown":
            return b""  # a shut socket reads as the end of the reply
        raise OSError(10038, "an operation was attempted on something that is not a socket")

    def _end(self) -> bytes:
        if self.answer.error is not None:
            raise self.answer.error
        if not self.answer.hang:
            return b""
        self.server.blocked.set()
        self.sock.woken.wait(WAIT_S)
        woken = self._woken_read()
        if woken is None:
            raise TimeoutError("timed out")  # the closer never woke it
        return woken

    def readline(self, limit: int = -1) -> bytes:
        woken = self._woken_read()
        if woken is not None:
            return woken
        return self.data.readline() or self._end()

    def read(self, amt: int | None = None) -> bytes:
        woken = self._woken_read()
        if woken is not None:
            return woken
        data = self.data.read(amt)
        if self.answer.error is not None or self.answer.hang:
            return self._end()  # a JSON reply is read whole: it waits for an end that fails
        return data


class FakeHttpConnection:
    def __init__(self, server: FakeServer) -> None:
        self.server = server
        self.sock: FakeSocket | None = None

    def connect(self) -> None:
        if self.server.refuse is not None:
            raise self.server.refuse
        self.sock = FakeSocket(self.server.wake)
        self.server.sockets.append(self.sock)
        if self.server.on_connect is not None:
            self.server.on_connect()

    def request(self, method: str, url: str, body: bytes, headers: Mapping[str, str]) -> None:
        assert self.sock is not None
        if self.sock.hows or self.sock.detached:
            raise OSError(10058, "cannot send after the socket was shut")
        self.server.sent.append((method, url, json.loads(body), dict(headers)))

    def getresponse(self) -> FakeResponse:
        assert self.sock is not None
        return FakeResponse(self.server, self.sock, self.server.answers.pop(0))

    def close(self) -> None:
        self.server.closed += 1


class FakeServer:
    """Ollama at the http.client level: OllamaConnection's `http_connection`. Each connection it
    opens answers with the next Answer and records what was sent. It never reacts to a shutdown:
    `wake` says how its sockets' blocked reads are woken (WAKES)."""

    def __init__(
        self,
        *answers: Answer,
        refuse: BaseException | None = None,
        on_connect: Callable[[], None] | None = None,
        wake: str = "close",
    ) -> None:
        self.answers = list(answers)
        self.refuse = refuse
        self.on_connect = on_connect
        self.wake = wake
        self.opened: list[tuple[str, int | None, float]] = []
        self.sent: list[tuple[str, str, Any, dict[str, str]]] = []
        self.sockets: list[FakeSocket] = []
        self.closed = 0
        self.blocked = threading.Event()  # a read is waiting for the rest of the reply

    def __call__(self, host: str, port: int | None, timeout: float) -> FakeHttpConnection:
        self.opened.append((host, port, timeout))
        return FakeHttpConnection(self)


class Tags:
    """The provider's urllib side: answers the local-model check (GET /api/tags)."""

    def __init__(self) -> None:
        self.paths: list[str] = []

    def request(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Any:
        self.paths.append(path)
        return {"models": []}


def provider_over(server: FakeServer, tags: Tags | None = None) -> OllamaProvider:
    """The real provider and connection, with the fake underneath."""
    return OllamaProvider(
        LlmSettings(),
        http=tags or Tags(),
        connection=lambda: OllamaConnection(URL, timeout_s=30.0, http_connection=server),
    )


def call(provider: OllamaProvider, how: str, cancel: Cancel) -> None:
    if how == "stream":
        sampling = JSON_SAMPLING
        list(provider.chat_stream("gemma4:12b", HI, sampling=sampling, think=False, **room(cancel)))
    else:
        provider.chat_json("gemma4:12b", HI, SCHEMA, cancel=cancel)


def room(cancel: Cancel) -> dict[str, Any]:
    return {"max_output_tokens": 2000, "cancel": cancel}


def stop_when_blocked(server: FakeServer, cancel: Cancel, reason: str) -> threading.Thread:
    """Sets `cancel` from another thread once the call is blocked in its read."""

    def stop() -> None:
        if server.blocked.wait(WAIT_S):
            cancel.set(reason)

    thread = threading.Thread(target=stop)
    thread.start()
    return thread


def delta(content: str) -> dict[str, Any]:
    return {"message": {"role": "assistant", "content": content}, "done": False}


@pytest.mark.parametrize("wake", WAKES)
def test_cancel_ends_the_stream(wake: str) -> None:
    server = FakeServer(Answer(lines=(delta("Hel"),), hang=True), wake=wake)
    cancel = Cancel()
    stream = provider_over(server).chat_stream(
        "gemma4:12b", HI, sampling=JSON_SAMPLING, think=False, **room(cancel)
    )
    assert next(stream).text == "Hel"
    started = time.perf_counter()
    stopper = stop_when_blocked(server, cancel, "stopped")
    with pytest.raises(LlmCancelled) as caught:
        next(stream)  # blocked in its read until the closer wakes it
    assert time.perf_counter() - started < STOP_S
    stopper.join()
    assert (caught.value.reason, str(caught.value)) == ("stopped", "stopped")
    sock = server.sockets[0]
    assert (sock.hows, sock.detached) == ([socket.SHUT_RDWR], True)  # shut, then its handle closed
    assert server.closed == 1


def test_cancel_before_start_sends_nothing() -> None:
    server, tags = FakeServer(), Tags()
    provider = provider_over(server, tags)
    cancel = Cancel()
    cancel.set("recording")
    for how in ("stream", "json"):
        with pytest.raises(LlmCancelled) as caught:
            call(provider, how, cancel)
        assert caught.value.reason == "recording"
    assert (server.opened, tags.paths) == ([], [])  # not even the local-model check


@pytest.mark.parametrize("wake", WAKES)
def test_chat_json_with_cancel_can_be_cut(wake: str) -> None:
    """A JSON call (the plan, a checked answer) is cut while Ollama still writes it."""
    server = FakeServer(Answer(hang=True), wake=wake)
    cancel = Cancel()
    started = time.perf_counter()
    stopper = stop_when_blocked(server, cancel, "title")
    with pytest.raises(LlmCancelled) as caught:
        provider_over(server).chat_json("gemma4:12b", HI, SCHEMA, cancel=cancel)
    assert time.perf_counter() - started < STOP_S
    stopper.join()
    assert caught.value.reason == "title"
    sock = server.sockets[0]
    assert (sock.hows, sock.detached) == ([socket.SHUT_RDWR], True)
    method, path, body, _ = server.sent[0]
    assert (method, path, body["stream"], body["truncate"]) == ("POST", "/api/chat", False, False)
    assert server.closed == 1


def test_stopped_failure_reason() -> None:
    assert failure_reason(LlmCancelled("recording")) == "stopped"
    assert failure_reason(LlmTooLong()) == "too_long"


def test_a_stop_between_connect_and_attach_still_ends_the_call() -> None:
    cancel = Cancel()
    server = FakeServer(Answer(), on_connect=lambda: cancel.set("stopped"))
    with pytest.raises(LlmCancelled):
        provider_over(server).chat_json("gemma4:12b", HI, SCHEMA, cancel=cancel)
    sock = server.sockets[0]
    assert (sock.hows, sock.detached) == ([socket.SHUT_RDWR], True)  # attach shut it at once
    assert server.sent == []


@pytest.mark.parametrize("how", ["stream", "json"])
def test_a_finished_call_lets_go_of_its_cancel(how: str) -> None:
    done = {"message": {"role": "assistant", "content": "{}"}, "done": True}
    server = FakeServer(Answer(lines=(done,)))
    cancel = Cancel()
    call(provider_over(server), how, cancel)
    cancel.set()  # after the call: nothing is left to shut
    assert (server.sockets[0].hows, server.sockets[0].detached) == ([], False)
    assert server.closed == 1


@pytest.mark.parametrize("how", ["stream", "json"])
@pytest.mark.parametrize(
    ("answer", "expected", "code"),
    [
        (Answer(404, body=b'{"error":"model SECRET not found"}'), LlmModelMissing, None),
        (Answer(400, body=TOO_LONG_BODY), LlmTooLong, None),
        (Answer(400, body=b'{"error":"SECRET"}'), LlmError, "400"),
        (Answer(500, body=b'{"error":"SECRET"}'), LlmError, "500"),
        (Answer(302, body=b"SECRET"), LlmError, "302"),  # a redirect is never followed
    ],
)
def test_error_statuses_map_as_the_notes_do_without_their_text(
    how: str, answer: Answer, expected: type[LlmError], code: str | None
) -> None:
    server = FakeServer(answer)
    with pytest.raises(expected) as caught:
        call(provider_over(server), how, Cancel())
    assert "SECRET" not in str(caught.value)
    assert code is None or code in str(caught.value)
    assert caught.value.__cause__ is None
    if expected is LlmModelMissing:
        assert caught.value.model == "gemma4:12b"  # type: ignore[attr-defined]
    assert server.closed == 1


@pytest.mark.parametrize("how", ["stream", "json"])
@pytest.mark.parametrize(
    ("refuse", "answer", "expected"),
    [
        (ConnectionRefusedError(), None, LlmUnavailable),
        (None, Answer(error=ConnectionResetError()), LlmUnavailable),
        (
            None,
            Answer(lines=(delta("Hel"),), error=http.client.IncompleteRead(b"")),
            LlmUnavailable,
        ),
        (None, Answer(lines=(delta("Hel"),), error=TimeoutError()), LlmTimeout),
    ],
    ids=["refused", "reset", "cut-off", "silent"],
)
def test_a_server_that_is_down_or_silent(
    how: str, refuse: BaseException | None, answer: Answer | None, expected: type[LlmError]
) -> None:
    server = FakeServer(*([answer] if answer else []), refuse=refuse)
    with pytest.raises(expected) as caught:
        call(provider_over(server), how, Cancel())
    assert type(caught.value) is expected
    assert caught.value.__cause__ is None


def test_each_call_its_own_connection_to_the_settings_address() -> None:
    server = FakeServer(
        Answer(lines=({"a": 1},), body=b'\n{"b": 2}\n'),  # a blank line is skipped
        Answer(body=b'{"ok": true}'),
    )
    connection = OllamaConnection("http://localhost:11434/", timeout_s=7.5, http_connection=server)
    assert list(connection.post_lines("/api/chat", {"x": 1}, cancel=None)) == [{"a": 1}, {"b": 2}]
    assert connection.post_json("/api/chat", {"x": 2}, cancel=None) == {"ok": True}
    assert server.opened == [("localhost", 11434, 7.5)] * 2
    headers = {"Content-Type": "application/json"}
    assert server.sent == [
        ("POST", "/api/chat", {"x": 1}, headers),
        ("POST", "/api/chat", {"x": 2}, headers),
    ]
    assert server.closed == 2


@pytest.mark.parametrize("body", [b"not json SECRET\n", b"[1, 2]\n"])
def test_a_line_that_is_not_a_json_object_is_an_error(body: bytes) -> None:
    connection = OllamaConnection(URL, timeout_s=1.0, http_connection=FakeServer(Answer(body=body)))
    with pytest.raises(LlmError) as caught:
        list(connection.post_lines("/api/chat", {}, cancel=None))
    assert "SECRET" not in str(caught.value)


@pytest.mark.parametrize("url", ["https://127.0.0.1:11434", "http://127.0.0.1:99999"])
def test_only_a_plain_http_address(url: str) -> None:
    with pytest.raises(LlmConfigError):
        OllamaConnection(url, timeout_s=1.0)


def test_set_runs_the_closer_once_and_keeps_the_first_reason() -> None:
    cancel = Cancel()
    closed: list[str] = []
    assert (cancel.is_set(), cancel.reason) == (False, None)
    cancel.attach(lambda: closed.append("first"))
    cancel.set("recording")
    cancel.set("stopped")
    assert closed == ["first"]
    assert (cancel.is_set(), cancel.reason) == (True, "recording")
    cancel.detach()
    cancel.attach(lambda: closed.append("next"))  # a call after the stop is closed at once
    assert closed == ["first", "next"]


def test_a_detached_closer_is_never_run() -> None:
    cancel = Cancel()
    closed: list[str] = []
    cancel.attach(lambda: closed.append("x"))
    cancel.detach()
    cancel.set()
    assert closed == []


def test_the_fake_provider_streams_and_stops_like_the_real_one() -> None:
    fake = FakeProvider([], streams=["Hello world", [ChatChunk("a"), ChatChunk("b")]], gpu=0.5)
    sampling = JSON_SAMPLING
    chunks = list(
        fake.chat_stream("fake:1b", HI, sampling=sampling, think=False, max_output_tokens=9)
    )
    assert [c.text for c in chunks] == ["Hello", " worl", "d", ""]
    assert chunks[-1].done and not any(c.done for c in chunks[:-1])
    assert fake.stream_calls == [(HI, sampling, False, 9)]
    cancel = Cancel()
    stream = fake.chat_stream("fake:1b", HI, sampling=sampling, think=False, **room(cancel))
    assert next(stream).text == "a"
    cancel.set()
    with pytest.raises(LlmCancelled):
        next(stream)
    with pytest.raises(LlmCancelled):
        fake.chat_json("fake:1b", HI, SCHEMA, cancel=cancel)
    assert fake.calls == []  # a stopped call is never sent
    assert fake.gpu_share("fake:1b") == 0.5
