import io
import urllib.error
from collections.abc import Generator, Mapping
from typing import Any

import pytest

from evra.llm.admin import (
    InstalledModel,
    OllamaAdmin,
    PullFailed,
    pull_failure,
    version_at_least,
)
from evra.llm.cancel import Cancel
from evra.llm.provider import LlmConfigError, LlmUnavailable

DIGEST_A = "sha256:06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439"
DIGEST_B = "sha256:9202febed9e2dadac14bca089be90864571336fa9f4375b690a26ed548957fde"


class FakeHttp:
    def __init__(
        self, answers: Mapping[str, Any] | None = None, error: BaseException | None = None
    ):
        self.answers = dict(answers or {})
        self.error = error
        self.calls: list[tuple[str, str, Any]] = []

    def request(self, method: str, path: str, body: Mapping[str, Any] | None = None) -> Any:
        self.calls.append((method, path, body))
        if self.error is not None:
            raise self.error
        return self.answers[path]


class FakeConnection:
    """Stands in for OllamaConnection: the pull's NDJSON lines, as Ollama 0.34.4 sent them."""

    def __init__(self, lines: list[dict[str, Any]]):
        self.lines = lines
        self.posts: list[tuple[str, Mapping[str, Any], Cancel | None]] = []

    def post_lines(
        self, path: str, body: Mapping[str, Any], *, cancel: Cancel | None
    ) -> Generator[dict[str, Any], None, None]:
        self.posts.append((path, body, cancel))
        yield from self.lines


def admin(http: FakeHttp | None = None, lines: list[dict[str, Any]] | None = None) -> OllamaAdmin:
    connection = FakeConnection(lines or [])
    return OllamaAdmin(
        "http://127.0.0.1:11500", http=http or FakeHttp(), connection=lambda: connection
    )


def test_version() -> None:
    assert admin(FakeHttp({"/api/version": {"version": "0.34.4"}})).version() == "0.34.4"


def test_version_when_ollama_is_not_running() -> None:
    down = urllib.error.URLError(ConnectionRefusedError())
    with pytest.raises(LlmUnavailable):
        admin(FakeHttp(error=down)).version()


@pytest.mark.parametrize(
    ("found", "minimum", "ok"),
    [
        ("0.34.4", "0.34.0", True),
        ("0.34.0", "0.34.0", True),
        ("0.33.9", "0.34.0", False),
        ("0.9.0", "0.34.0", False),
        ("1.0.0", "0.34.0", True),
        ("0.34.4-rc1", "0.34.4", True),
        ("", "0.34.0", False),
        ("weird", "0.34.0", False),
    ],
)
def test_version_at_least(found: str, minimum: str, ok: bool) -> None:
    assert version_at_least(found, minimum) is ok


def test_installed_lists_local_models_with_their_size() -> None:
    tags = {
        "models": [
            {"model": "qwen3-embedding:0.6b", "size": 639150858},
            {"model": "gemma4:12b", "size": 7560000000},
            {"model": "gemma4:cloud", "size": 0},
            {"model": "big:latest", "remote_host": "https://ollama.com", "size": 1},
            {"name": "no-model-field"},
        ]
    }
    assert admin(FakeHttp({"/api/tags": tags})).installed() == [
        InstalledModel("gemma4:12b", 7560000000),
        InstalledModel("qwen3-embedding:0.6b", 639150858),
    ]


def pulling(digest: str, total: int, completed: int | None = None) -> dict[str, Any]:
    line: dict[str, Any] = {"status": f"pulling {digest[7:19]}", "digest": digest, "total": total}
    if completed is not None:
        line["completed"] = completed
    return line


def test_pull_reports_bytes_over_all_layers() -> None:
    lines = [
        {"status": "pulling manifest"},
        pulling(DIGEST_A, 639150592),
        pulling(DIGEST_A, 639150592, 255734272),
        pulling(DIGEST_B, 266, 266),
        pulling(DIGEST_A, 639150592, 639150592),
        {"status": "verifying sha256 digest"},
        {"status": "writing manifest"},
        {"status": "success"},
    ]
    seen: list[tuple[int, int]] = []
    pulled = admin(lines=lines)
    pulled.pull("qwen3-embedding:0.6b", lambda done, total: seen.append((done, total)))
    assert seen == [
        (0, 639150592),
        (255734272, 639150592),
        (255734538, 639150858),
        (639150858, 639150858),
    ]


def test_pull_sends_the_model_streamed_with_the_cancel() -> None:
    connection = FakeConnection([{"status": "success"}])
    cancel = Cancel()
    OllamaAdmin("http://127.0.0.1:11500", http=FakeHttp(), connection=lambda: connection).pull(
        "gemma4:12b", cancel=cancel
    )
    assert connection.posts == [("/api/pull", {"model": "gemma4:12b", "stream": True}, cancel)]


def test_a_pull_error_line_is_a_failure_of_its_kind_without_the_text() -> None:
    lines = [
        {"status": "pulling manifest"},
        {"error": "pull model manifest: file does not exist"},
    ]
    with pytest.raises(PullFailed) as failed:
        admin(lines=lines).pull("evra-no-such-model:1b")
    assert failed.value.reason == "not_found"
    assert failed.value.model == "evra-no-such-model:1b"
    assert "file does not exist" not in str(failed.value)


def test_a_pull_that_ends_without_success_failed() -> None:
    with pytest.raises(PullFailed) as failed:
        admin(lines=[{"status": "pulling manifest"}]).pull("gemma4:12b")
    assert failed.value.reason == "error"


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("pull model manifest: file does not exist", "not_found"),
        ("write D:\\models\\blobs\\x-partial: There is not enough space on the disk.", "disk"),
        ("write /models/x: no space left on device", "disk"),
        (
            'Get "https://registry.ollama.ai/v2/": dial tcp: lookup registry.ollama.ai: no host',
            "network",
        ),
        ("read tcp 127.0.0.1:1->1.2.3.4:443: i/o timeout", "network"),
        ("unexpected EOF", "network"),
        ("something else went wrong", "error"),
    ],
)
def test_pull_failure_kinds(text: str, reason: str) -> None:
    assert pull_failure(text) == reason


def test_delete_says_whether_the_model_was_there() -> None:
    http = FakeHttp({"/api/delete": {}})
    assert admin(http).delete("gemma4:12b") is True
    assert http.calls == [("DELETE", "/api/delete", {"model": "gemma4:12b"})]
    missing = urllib.error.HTTPError("http://127.0.0.1", 404, "x", {}, io.BytesIO(b"{}"))  # type: ignore[arg-type]
    assert admin(FakeHttp(error=missing)).delete("gemma4:12b") is False


@pytest.mark.parametrize("url", ["http://10.0.0.5:11434", "https://example.com"])
def test_only_this_computer(url: str) -> None:
    with pytest.raises(LlmConfigError):
        OllamaAdmin(url)
