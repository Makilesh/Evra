"""Document search's bake-off (tools/bakeoff_documents.py): the made-up documents and questions
are well formed, the floor is chosen by the plan's targets, and the modes that need a model run
through with a fake one."""

import dataclasses
import json
import re
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import pytest

from evra.assistant import grounded, reply
from evra.config import LlmSettings
from evra.documents import search
from evra.documents.passages import PASSAGE_CHARS
from evra.llm.provider import ChatMessage, ChatResult
from tests.unit.assistant.reply_harness import plan_reply, points_reply
from tests.unit.assistant.test_grounded_parts import outage_provider
from tests.unit.notes.fakes import FakeProvider
from tools import bakeoff_documents as bakeoff
from tools.documents_specs import CONTRACT, QUESTIONS, Question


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


class Dropping(FakeProvider):
    """Plans a topic, then answers in the first passage's words: one point as they are, one with
    a number the passage lacks, one the passage does not support and one citing nothing real."""

    def chat_json(
        self, model: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any], **kw: Any
    ) -> ChatResult:
        if "kind" in schema["properties"]:
            self.replies = [plan_reply(kind="topic", standalone=ASKED)]
            return super().chat_json(model, messages, schema, **kw)
        passage = messages[-1].content.partition("[d:1] ")[2].split("\n")
        words = " ".join(passage[1:3]).strip().rstrip(".") or ASKED
        self.replies = [
            points_reply(
                (f"{words}.", ["d:1", "m:1"]),
                (f"{words} 987654.", ["d:1", "m:1"]),
                ("Zebras juggle quietly.", ["d:1", "m:1"]),
                ("Somebody mentioned it.", ["d:99"]),
            )
        ]
        return super().chat_json(model, messages, schema, **kw)


# m2's note says it and the specification is about it, so there is a meeting and a passage
ASKED = "The payments API handles 1,200 requests per second at peak"
MIXED = Question("c99", "meetings", ASKED, meetings=("m2",), keywords=("payments",))


def _patched() -> list[Any]:
    return [
        vars(reply)["make_plan"],
        vars(reply)["answer_grounded"],
        vars(grounded)["chat_structured"],
        vars(grounded)["Grounder"],
        vars(grounded)["_note_scores"],
        vars(grounded)["_part_read"],
    ]


def test_answers_shows_and_saves_each_dropped_point_and_why(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bakeoff, "RUNS", tmp_path)
    monkeypatch.setattr(bakeoff, "QUESTIONS", (MIXED,))
    before = _patched()
    saved = tmp_path / "new folder" / "answers.json"
    assert bakeoff.run_answers("fake:1b", LlmSettings(), Dropping([]), save=saved) == 0
    assert _patched() == before  # the app's own functions are back

    out = capsys.readouterr().out
    assert "dropped 3" in out
    assert re.search(r"dropped, number_not_cited: .* 987654\.  <d:1 .+ \| m:1 m\d>", out)
    assert re.search(r"dropped, unsupported: Zebras juggle quietly\.  <d:1 ", out)
    assert "dropped, no_valid_citation: Somebody mentioned it.  <d:99>" in out

    assert b"\r" not in saved.read_bytes()
    record = json.loads(saved.read_text(encoding="utf-8"))
    assert record["model"] == "fake:1b"
    (asked,) = record["questions"]
    assert (asked["key"], asked["text"]) == ("c99", ASKED)
    got = asked["with_documents"]
    assert [(p["reason"], p["citations"]) for p in got["dropped"]] == [
        ("number_not_cited", ["d:1", "m:1"]),
        ("unsupported", ["d:1", "m:1"]),
        ("no_valid_citation", ["d:99"]),
    ]
    assert len(got["kept"]) == 1
    assert got["reply"]["found"] is True
    assert got["repaired"] is False
    assert len(got["reply"]["points"]) == 4  # as the model wrote them, before the check
    assert got["plan"]["kind"] == "topic"
    assert got["plan"]["standalone"] == ASKED
    assert {"lookups", "dates", "date_words", "labels", "meetings"} <= set(got["plan"])
    assert "m2" in got["evidence"]["meetings"]
    assert got["evidence"]["passages"][0]["alias"] == "d:1"
    assert got["evidence"]["passages"][0]["name"]
    assert "<notes>" in got["evidence"]["text"]
    assert got["notes"]["scores"]["m2"] >= got["notes"]["bar"]
    assert asked["without_documents"]["evidence"]["passages"] == []


def test_answers_saves_a_plan_that_read_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A question taken as General has a plan, and no evidence, reply or points."""

    class General(FakeProvider):
        def chat_json(self, *args: Any, **kw: Any) -> ChatResult:
            self.replies = [plan_reply(kind="general")]
            return super().chat_json(*args, **kw)

    monkeypatch.setattr(bakeoff, "RUNS", tmp_path)
    monkeypatch.setattr(bakeoff, "QUESTIONS", QUESTIONS[:1])
    saved = tmp_path / "answers.json"
    assert bakeoff.run_answers("fake:1b", LlmSettings(), General([]), save=saved) == 0
    got = json.loads(saved.read_text(encoding="utf-8"))["questions"][0]["with_documents"]
    assert got["plan"]["kind"] == "general"
    assert (got["evidence"], got["reply"], got["notes"]) == (None, None, None)
    assert (got["kept"], got["dropped"]) == ([], [])


def test_only_asks_the_chosen_questions(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bakeoff, "RUNS", tmp_path)
    monkeypatch.setattr(bakeoff, "PRIVATE", tmp_path)
    monkeypatch.setattr(bakeoff, "OllamaProvider", lambda llm: Answering([]))
    saved = tmp_path / "answers.json"
    argv = ["--answers", "fake:1b", "--only", "c04", "d02", "--save", str(saved)]
    assert bakeoff.main(argv) == 0
    questions = json.loads(saved.read_text(encoding="utf-8"))["questions"]
    assert [(q["key"], q["document"]) for q in questions] == [("d02", CONTRACT), ("c04", CONTRACT)]
    assert "without documents: d01" not in capsys.readouterr().out


@pytest.mark.parametrize(
    "argv",
    [
        ["--answers", "fake:1b", "--only", "c02", "z99"],
        ["--check", "--only", "c02"],
        ["--check", "--save", "x.json"],
    ],
)
def test_only_and_save_refuse_what_they_cannot_do(
    argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit):
        bakeoff.main(argv)
    assert "unrecognized" not in capsys.readouterr().err


@pytest.mark.parametrize("path", ["answers.json", "private/../answers.json", "private2/a.json"])
def test_save_refuses_a_path_outside_private(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], path: str
) -> None:
    def never(*_: Any, **__: Any) -> Any:
        raise AssertionError("ran")

    monkeypatch.setattr(bakeoff, "run_answers", never)
    monkeypatch.setattr(bakeoff, "PRIVATE", tmp_path / "private")
    with pytest.raises(SystemExit) as refused:
        bakeoff.main(["--answers", "fake:1b", "--save", str(tmp_path / path)])
    assert refused.value.code == 2
    assert "--save: the file must be under" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def test_a_save_stopped_half_way_keeps_the_last_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = tmp_path / "answers.json"
    bakeoff._save(saved, "fake:1b", [{"key": "d01"}])
    whole = saved.read_bytes()
    real = Path.write_text

    def killed(self: Path, text: str, **kw: Any) -> int:
        real(self, text[: len(text) // 2], **kw)
        raise KeyboardInterrupt

    monkeypatch.setattr(Path, "write_text", killed)
    with pytest.raises(KeyboardInterrupt):
        bakeoff._save(saved, "fake:1b", [{"key": "d01"}, {"key": "d02"}])
    assert saved.read_bytes() == whole
    monkeypatch.undo()
    bakeoff._save(saved, "fake:1b", [{"key": "d01"}, {"key": "d02"}])
    assert len(json.loads(saved.read_text(encoding="utf-8"))["questions"]) == 2
    assert list(tmp_path.iterdir()) == [saved]  # nothing left beside it


class Halves(FakeProvider):
    """Plans c04 as a topic and embeds as measured: the whole question under the bar, its half
    about the outage over it, and one passage near the whole."""

    def __init__(self) -> None:
        super().__init__([])
        self.near = outage_provider()

    def embed(self, model: str, texts: Sequence[str]) -> list[list[float]]:
        return [
            self.near.embed(model, [f"{t} outage" if "Service credits" in t else t])[0]
            for t in texts
        ]

    def chat_json(
        self, model: str, messages: Sequence[ChatMessage], schema: Mapping[str, Any], **kw: Any
    ) -> ChatResult:
        planning = "kind" in schema["properties"]
        plan = plan_reply(kind="topic", standalone=C04)
        self.replies = [plan if planning else points_reply(found=False)]
        return super().chat_json(model, messages, schema, **kw)


C04 = next(q.text for q in QUESTIONS if q.key == "c04")


def test_answers_saves_the_part_that_gave_the_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The note scores saved are the whole question's, under the bar; the part's stand beside."""
    monkeypatch.setattr(bakeoff, "RUNS", tmp_path)
    monkeypatch.setattr(bakeoff, "QUESTIONS", [q for q in QUESTIONS if q.key == "c04"])
    before = _patched()
    saved = tmp_path / "answers.json"
    assert bakeoff.run_answers("fake:1b", LlmSettings(), Halves(), save=saved) == 0
    assert _patched() == before
    asked = json.loads(saved.read_text(encoding="utf-8"))["questions"][0]
    notes = asked["with_documents"]["notes"]
    assert max(notes["scores"].values()) < notes["bar"]
    assert notes["part"]["text"] == "How long did the outage last"
    assert notes["part"]["scores"]["m5"] == max(notes["part"]["scores"].values()) >= notes["bar"]
    assert asked["without_documents"]["notes"]["part"] is None


def test_speed_reports_pages_a_minute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(bakeoff, "RUNS", tmp_path)
    assert bakeoff.run_speed(LlmSettings(), Answering([])) == 0
    out = capsys.readouterr().out
    assert "text alone: 12 pages" in out
    assert "with embedding: 12 pages" in out
