import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest

from evra.llm.provider import ChatMessage, ChatResult, LlmError, LlmUnavailable
from evra.setup.verify import check_embedding, check_notes, check_speech


class FakeProvider:
    def __init__(
        self,
        *,
        reply: str = json.dumps({"ready": True}),
        share: float | None = 1.0,
        fail: LlmError | None = None,
        vectors: list[list[float]] | None = None,
    ) -> None:
        self.reply = reply
        self.share = share
        self.fail = fail
        self.vectors = vectors if vectors is not None else [[1.0, 0.0], [0.0, 1.0]]
        self.calls: list[str] = []

    def load(self, model: str) -> None:
        self.calls.append(f"load {model}")
        if self.fail:
            raise self.fail

    def gpu_share(self, model: str) -> float | None:
        return self.share

    def chat_json(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        schema: Any,
        *,
        max_output_tokens: int | None = None,
        cancel: Any = None,
    ) -> ChatResult:
        self.calls.append(f"chat {model} {max_output_tokens}")
        return ChatResult(self.reply, 30, 8, 0.5, False)

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        if self.fail:
            raise self.fail
        return self.vectors


class Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        self.now += 2.0
        return self.now


def test_a_note_model_fully_on_the_gpu() -> None:
    provider = FakeProvider()
    result = check_notes(provider, "m:1", clock=Clock())  # type: ignore[arg-type]
    assert result.ok and result.place == "gpu" and result.gpu_share == 1.0
    assert result.tokens_per_s == 16.0  # 8 tokens in 0.5 s
    assert result.load_s == 2.0
    assert provider.calls == ["load m:1", "chat m:1 64"]


@pytest.mark.parametrize(("share", "place"), [(0.6, "partial"), (0.0, "cpu"), (None, None)])
def test_where_the_note_model_runs(share: float | None, place: str | None) -> None:
    result = check_notes(FakeProvider(share=share), "m:1", clock=Clock())  # type: ignore[arg-type]
    assert result.ok and result.place == place


def test_a_note_model_that_does_not_load() -> None:
    result = check_notes(FakeProvider(fail=LlmUnavailable("gone")), "m:1", clock=Clock())  # type: ignore[arg-type]
    assert not result.ok and result.place is None


@pytest.mark.parametrize("reply", ["{}", "not json", '{"ready": false}', "[]"])
def test_a_note_model_that_answers_wrongly(reply: str) -> None:
    assert not check_notes(FakeProvider(reply=reply), "m:1", clock=Clock()).ok  # type: ignore[arg-type]


def test_the_search_model() -> None:
    assert check_embedding(FakeProvider(), "e:1")  # type: ignore[arg-type]
    assert not check_embedding(FakeProvider(fail=LlmUnavailable("gone")), "e:1")  # type: ignore[arg-type]
    assert not check_embedding(FakeProvider(vectors=[]), "e:1")  # type: ignore[arg-type]


class FakeAsr:
    def __init__(self, fail: bool) -> None:
        self.fail = fail
        self.stopped = False

    def warm_up(self, timeout_s: float = 0.0) -> None:
        if self.fail:
            raise RuntimeError("the worker did not start")

    def stop(self) -> None:
        self.stopped = True


@pytest.mark.parametrize("fail", [False, True])
def test_the_speech_check_stops_its_worker_either_way(tmp_path: Path, fail: bool) -> None:
    asr = FakeAsr(fail)
    assert check_speech(tmp_path, asr_factory=lambda _: asr) is not fail  # type: ignore[arg-type,return-value]
    assert asr.stopped
