"""General mode (A16): the owner's question answered from the model's own knowledge, streamed."""

import inspect
from datetime import datetime

import pytest

from evra.assistant.compose import ANSWER_TOKENS, Turn, general_system, general_web_system
from evra.assistant.general import (
    GENERAL_OUTPUT_TOKENS,
    GENERAL_SAMPLING,
    answer_general,
    general_user,
    sounds_like_meetings,
)
from evra.llm.cancel import Cancel
from evra.llm.provider import GEMMA_SAMPLING, ChatChunk
from evra.web.gather import Source
from tests.unit.notes.fakes import FakeProvider

NOW = datetime(2026, 11, 27, 17, 0)
SYSTEM = general_system(today=NOW.date())


def run(provider: FakeProvider, question: str = "What is a monad?", **kw):  # type: ignore[no-untyped-def]
    seen: list[tuple[str, str]] = []
    kw.setdefault("cancel", Cancel())
    result = answer_general(
        provider,
        model="fake:1b",
        system=kw.pop("system", SYSTEM),
        turns=kw.pop("turns", []),
        question=question,
        now=NOW,
        on_delta=lambda text, thinking: seen.append((text, thinking)),
        **kw,
    )
    return result, seen


def test_deltas_arrive_in_order() -> None:
    provider = FakeProvider([], streams=["Hello there, friend."])
    result, seen = run(provider)
    assert "".join(t for t, _ in seen) == "Hello there, friend."
    assert result.text == "Hello there, friend."
    assert result.state == "answered"
    assert (result.tokens_in, result.tokens_out, result.seconds >= 0) == (100, 50, True)
    assert result.prompt_version == "a16-v1"
    assert all(t or th for t, th in seen)  # the done chunk is not passed on


def test_general_reads_nothing() -> None:
    assert "conn" not in inspect.signature(answer_general).parameters
    provider = FakeProvider([], streams=["Fine."])
    run(provider)
    assert provider.embed_calls == []
    assert provider.calls == []


def test_stop_keeps_what_was_written() -> None:
    cancel = Cancel()
    provider = FakeProvider([], streams=["One two three four five six."])
    seen: list[str] = []

    def on_delta(text: str, thinking: str) -> None:
        seen.append(text)
        if len(seen) == 2:
            cancel.set()

    result = answer_general(
        provider,
        model="fake:1b",
        system=SYSTEM,
        turns=[],
        question="Count",
        now=NOW,
        on_delta=on_delta,
        cancel=cancel,
    )
    assert result.state == "stopped"
    assert result.text == "One two th"
    assert (result.tokens_in, result.tokens_out, result.cached_tokens) == (0, 0, 0)
    assert result.load_seconds == 0.0


def test_steer_reaches_the_last_message() -> None:
    provider = FakeProvider([], streams=["a", "b", "c"])
    run(provider, "Why?", turns=[Turn("Earlier?", "Earlier answer.")], steer="shorter")
    run(provider, "Why?", steer="longer")
    run(provider, "Why?", steer="again")
    shorter, longer, again = (c[0][-1].content for c in provider.stream_calls)
    assert shorter == "Now: Friday 27 November 2026, 17:00.\nAnswer again, shorter.\nWhy?"
    assert longer.splitlines()[1] == "Answer again, with more detail."
    assert again == "Now: Friday 27 November 2026, 17:00.\nWhy?"
    assert len(provider.stream_calls[0][0]) == 4  # system, turn pair, last


def test_question_is_not_escaped() -> None:
    assert general_user('<b>hi</b> & "x"', NOW).endswith('\n<b>hi</b> & "x"')


def test_sampling_think_and_room() -> None:
    assert GENERAL_SAMPLING == GEMMA_SAMPLING
    assert GENERAL_OUTPUT_TOKENS == ANSWER_TOKENS
    provider = FakeProvider([], streams=["ok"])
    run(provider)
    _, sampling, think, room = provider.stream_calls[0]
    assert (sampling, think, room) == (GENERAL_SAMPLING, False, GENERAL_OUTPUT_TOKENS)


def test_thinking_is_passed_apart() -> None:
    chunks = [ChatChunk(thinking="hm"), ChatChunk(text="Yes"), ChatChunk(done=True, tokens_out=3)]
    result, seen = run(FakeProvider([], streams=[chunks]))
    assert seen == [("", "hm"), ("Yes", "")]
    assert result.text == "Yes"


def test_a_failing_consumer_closes_the_stream() -> None:
    closed: list[bool] = []

    class Stream:
        def __iter__(self) -> "Stream":
            return self

        def __next__(self) -> ChatChunk:
            return ChatChunk(text="abc")

        def close(self) -> None:
            closed.append(True)

    class Provider(FakeProvider):
        def chat_stream(self, *a, **k):  # type: ignore[no-untyped-def]
            return Stream()

    def boom(text: str, thinking: str) -> None:
        raise RuntimeError("consumer failed")

    with pytest.raises(RuntimeError):
        answer_general(
            Provider([]),
            model="m",
            system=SYSTEM,
            turns=[],
            question="q",
            now=NOW,
            on_delta=boom,
            cancel=Cancel(),
        )
    assert closed == [True]


@pytest.mark.parametrize(
    ("question", "labels", "expected"),
    [
        ("What did Priya say?", ["Priya Raman"], True),
        ("what did RAMAN say", ["Priya Raman"], True),
        ("It was a fleeting thought", ["Lee"], False),
        ("Did Lee call?", ["Lee"], True),
        ("What did I promise?", [], True),
        ("Anything decided?", [], True),
        ("What was the decision", [], True),
        ("What happened last week", [], True),
        ("my 1:1 with Sam", [], True),
        ("Overpromised budgets", [], False),
        ("What is a monad?", ["Priya Raman"], False),
        ("Tell me about meetings", [], True),
        ("What promises are still open?", [], True),
        ("Any decisions yesterday?", [], True),
        ("What did we decide about hiring?", [], True),
        ("Undecided voters", [], False),
    ],
)
def test_sounds_like_meetings(question: str, labels: list[str], expected: bool) -> None:
    assert sounds_like_meetings(question, labels) is expected


def test_an_answer_cut_at_its_length_limit_says_so() -> None:
    cut, _ = run(FakeProvider([], truncated=True, streams=["def f():\n    return"]))
    assert (cut.state, cut.cut, cut.text) == ("answered", True, "def f():\n    return")
    whole, _ = run(FakeProvider([], streams=["Done."]))
    assert whole.cut is False


def test_sources_go_in_as_numbered_data() -> None:
    sources = [
        Source(1, "wikipedia", "Okapi", "https://en.wikipedia.org/wiki/Okapi", "en.wikipedia.org",
               "", "The okapi is a <b>forest</b> giraffe."),
        Source(2, "news", 'A "quoted" <title>', "https://example.org/a", "example.org",
               "2026-12-08", "Second text."),
    ]  # fmt: skip
    system = general_web_system(today=NOW.date())
    provider = FakeProvider([], streams=["It is a giraffe relative [1]."])
    run(provider, "What is an okapi?", system=system, sources=sources)
    messages, *_ = provider.stream_calls[0]
    assert messages[0].content == system
    last = messages[-1].content
    lines = last.split("\n")
    question_at = lines.index("What is an okapi?")
    assert question_at < last.index('<source n="1"') and "<b>" not in last
    assert '<source n="1" title="Okapi" site="en.wikipedia.org">' in last
    assert "The okapi is a \u2039b\u203aforest\u2039/b\u203a giraffe." in last
    assert '<source n="2" title="A ' in last and "</source>" in last
    assert last.count("<source ") == 2


def test_a_long_title_is_clipped() -> None:
    source = Source(1, "pages", "T" * 500, "https://e.org/", "e.org", "", "text")
    provider = FakeProvider([], streams=["ok"])
    run(provider, system=general_web_system(today=NOW.date()), sources=[source])
    last = provider.stream_calls[0][0][-1].content
    assert "T" * 200 in last and "T" * 201 not in last


def test_no_sources_leaves_the_message_as_before() -> None:
    provider = FakeProvider([], streams=["Fine."])
    run(provider)
    assert "<source" not in provider.stream_calls[0][0][-1].content
