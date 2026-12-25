"""Document search's bake-off (tools/bakeoff_documents.py): the made-up documents and questions
are well formed, the floor is chosen by the plan's targets, and the modes that need a model run
through with a fake one."""

import dataclasses
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from evra.config import LlmSettings
from evra.documents import search
from evra.documents.passages import PASSAGE_CHARS
from evra.llm.provider import ChatMessage, ChatResult
from tests.unit.assistant.reply_harness import plan_reply, points_reply
from tests.unit.notes.fakes import FakeProvider
from tools import bakeoff_documents as bakeoff
from tools.documents_specs import QUESTIONS


def test_check_passes_on_the_committed_specs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bakeoff, "RUNS", tmp_path)
    assert bakeoff.main(["--check"]) == 0
    assert "40 questions: document 25, meetings 10, absent 5" in capsys.readouterr().out


def test_check_reports_an_answer_its_document_does_not_hold(tmp_path: Path) -> None:
    wrong = dataclasses.replace(QUESTIONS[0], answer="seventeen years")
    problems = bakeoff.check(tmp_path, [wrong, *QUESTIONS[1:]])
    assert any(p.startswith(f"{wrong.key}: 'seventeen years' is in no") for p in problems)


def test_check_reports_an_absent_question_a_document_speaks_of(tmp_path: Path) -> None:
    near = next(q for q in QUESTIONS if q.group == "absent")
    spoken = dataclasses.replace(near, never=("service credits",))
    others = [q for q in QUESTIONS if q is not near]
    problems = bakeoff.check(tmp_path, [spoken, *others])
    assert problems == [f"{near.key}: a document holds 'service credits'"]


def test_best_floor_takes_the_middle_of_the_floors_that_meet_the_targets() -> None:
    at = bakeoff.FloorScore
    scores = [at(0.3, 25, 1), at(0.4, 24, 5), at(0.5, 24, 5), at(0.6, 24, 5), at(0.7, 10, 5)]
    assert bakeoff.best_floor(scores) == (at(0.5, 24, 5), True)
    assert bakeoff.best_floor([at(0.3, 20, 1), at(0.4, 18, 4)]) == (at(0.4, 18, 4), False)


class Answering(FakeProvider):
    """Plans a topic and cites the best passage, whatever is asked."""

    def chat_json(
        self, model: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any], **kw: Any
    ) -> ChatResult:
        planning = "kind" in schema["properties"]
        self.replies = [plan_reply(kind="topic") if planning else points_reply(("x", ["d:1"]))]
        return super().chat_json(model, messages, schema, **kw)


def test_retrieval_runs_at_each_size_and_leaves_the_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bakeoff, "RUNS", tmp_path)
    monkeypatch.setattr(bakeoff, "FLOORS", (0.2, 0.45, 0.6))
    before = search.PASSAGE_MIN_COSINE, bakeoff.reader_module.cut
    assert bakeoff.run_retrieval([PASSAGE_CHARS, 500], LlmSettings(), Answering([])) == 0
    out = capsys.readouterr().out
    assert "passages of 1600 characters" in out
    assert "passages of 500 characters" in out
    assert len(set(re.findall(r"characters \((\d+)\)", out))) == 2  # the size reached the reader
    assert "/25, empties" in out
    assert (search.PASSAGE_MIN_COSINE, bakeoff.reader_module.cut) == before


def test_answers_prints_each_point_with_what_it_cites(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bakeoff, "RUNS", tmp_path)
    monkeypatch.setattr(bakeoff, "QUESTIONS", QUESTIONS[:2])
    assert bakeoff.run_answers("fake:1b", LlmSettings(), Answering([])) == 0
    out = capsys.readouterr().out
    assert "without documents: d01" in out
    assert "first-word seconds with documents" in out
    assert "got: topic" in out


def test_speed_reports_pages_a_minute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bakeoff, "RUNS", tmp_path)
    assert bakeoff.run_speed(LlmSettings(), Answering([])) == 0
    out = capsys.readouterr().out
    assert "text alone: 12 pages" in out
    assert "with embedding: 12 pages" in out
