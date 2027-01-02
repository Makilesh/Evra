"""What a talk asks the model, with a made-up provider."""

from collections.abc import Iterator, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
import structlog

from evra.assistant.compose import due_fold
from evra.config import LlmSettings
from evra.llm.cancel import Cancel
from evra.llm.provider import ChatChunk, ChatMessage, LlmCancelled, LlmUnavailable
from evra.logging_setup import CONTENT_KEYS
from evra.store.chats import ChatStore
from evra.store.db import connect
from evra.store.migrate import migrate
from evra.talk.messages import Background
from evra.talk.mind import NOT_FOUND, PartnerMind
from evra.talk.partner import LOOKING, TALK_TOKENS, partner_system
from tests.unit.assistant.test_reply_web import FakeWeb, web_plan
from tests.unit.notes.fakes import FakeProvider
from tests.unit.services.assistant_harness import A19, NOW

LONG = "This is a long line about the garden and the house. " * 120  # some 1,500 tokens


class Model:
    """Answers each kind of call its own way, and keeps the messages."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, list[ChatMessage]]] = []
        self.error: Exception | None = None
        self.summary = "They talked about the garden."

    def chat_stream(
        self,
        model: str,
        messages: Sequence[ChatMessage],
        *,
        max_output_tokens: int,
        cancel: Cancel,
        **_: Any,
    ) -> Iterator[ChatChunk]:
        last = messages[-1].content
        kind = (
            "title" if last == A19
            else "read" if max_output_tokens == 1
            else "reply" if max_output_tokens == TALK_TOKENS
            else "fold"
        )  # fmt: skip
        self.calls.append((kind, list(messages)))
        if self.error is not None:
            raise self.error
        text = {"title": "The garden plan", "fold": self.summary}.get(kind, "Yes.")
        return iter([ChatChunk(text), ChatChunk(done=True, tokens_in=5, tokens_out=2)])

    def kinds(self) -> list[str]:
        return [kind for kind, _ in self.calls]


class Rig:
    def __init__(self, folder: Path) -> None:
        self.db = folder / "talk.db"
        with closing(connect(self.db)) as conn:
            migrate(conn)
            self.chat = ChatStore(conn).create(mode="general", title="Talk").id
        self.model = Model()
        self.renamed = 0
        self.mind = PartnerMind(
            connect=lambda: connect(self.db),
            memory=None,
            llm=lambda: LlmSettings(model="fake:1b"),
            provider_factory=lambda settings: self.model,  # type: ignore[arg-type, return-value]
            now=lambda: NOW,
            renamed=self.told,
        )

    def told(self) -> None:
        self.renamed += 1

    def add(self, question: str, answer: str | None = "Yes.") -> None:
        """A turn; with `answer` None it is still to come."""
        with closing(connect(self.db)) as conn:
            chats = ChatStore(conn)
            chats.add(self.chat, role="user", mode="general", state="sent", text=question)
            state = "asking" if answer is None else "answered"
            made = chats.add(
                self.chat, role="assistant", mode="general", state=state, kind="answer"
            )
            if answer is not None:
                chats.update(made.id, text=answer)

    def help(self, *, name: bool = False, question: str = "Now?") -> bool:
        return self.mind.help(self.chat, Background(1, name, question, "Yes."), Cancel())


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def test_two_replies_in_a_row_begin_the_same(rig: Rig) -> None:
    rig.add("First?")
    for question in ("Second?", "Third?"):
        rig.add(question, None)
        result = rig.mind.answer(rig.chat, question, lambda text: None, lambda: None, Cancel())
        assert (result.text, result.tokens_in) == ("Yes.", 5)
        with closing(connect(rig.db)) as conn:
            chats = ChatStore(conn)
            chats.update(chats.messages(rig.chat)[-1].id, state="answered", text="Yes.")
    first, second = (messages for _, messages in rig.model.calls)
    assert second[: len(first) - 1] == first[:-1]
    assert "Second?" in first[-1].content and "Third?" in second[-1].content


def test_reading_ahead_begins_as_the_next_reply_does_and_asks_one_word(rig: Rig) -> None:
    rig.add("First?")
    assert rig.help(question="") is False
    rig.add("Second?", None)
    rig.mind.answer(rig.chat, "Second?", lambda text: None, lambda: None, Cancel())
    (kind, ahead), (_, asked) = rig.model.calls
    assert kind == "read" and ahead[:-1] == asked[:-1]


def test_the_chat_is_named_after_its_first_answer(rig: Rig) -> None:
    rig.add("What now?", None)
    assert rig.help(name=True) is True
    with closing(connect(rig.db)) as conn:
        assert ChatStore(conn).get(rig.chat).title == "The garden plan"
    assert (rig.renamed, rig.model.kinds()) == (1, ["title"])


def test_a_name_the_owner_gave_is_kept(rig: Rig) -> None:
    with closing(connect(rig.db)) as conn:
        ChatStore(conn).rename(rig.chat, "Mine", by_owner=True)
    assert rig.help(name=True) is True
    assert (rig.renamed, rig.model.calls) == (0, [])


def test_a_naming_that_was_cancelled_is_tried_again_and_one_that_failed_is_not(rig: Rig) -> None:
    rig.model.error = LlmCancelled("talk")
    cancel = Cancel()
    cancel.set("talk")
    assert rig.mind.help(rig.chat, Background(1, True, "Now?", "Yes."), cancel) is False
    rig.model.error = LlmUnavailable("down")
    assert rig.help(name=True) is True


def test_one_fold_a_time_then_the_chat_is_read_again(rig: Rig) -> None:
    for n in range(4):
        rig.add(f"Question {n}?", LONG)
    rig.add("Now?", None)
    rig.help()
    assert rig.model.kinds() == ["fold", "read"]
    assert rig.model.calls[0][1][0].content == partner_system("")
    assert "They talked about the garden." in rig.model.calls[1][1][0].content
    rig.model.calls.clear()
    rig.help()
    assert rig.model.kinds() == []  # it fits now: nothing to do


def test_the_newest_turn_is_never_folded(rig: Rig) -> None:
    """Its answer can be given again from the page; the summary would keep the old one."""
    rig.add("An old one?", LONG)
    rig.add("The newest?", LONG * 2)
    with closing(connect(rig.db)) as conn:
        chats = ChatStore(conn)
        messages = chats.messages(rig.chat)
        newest = messages[-2].position
        everything = due_fold(messages, "whole", chats.get(rig.chat).summaries["whole"])
        assert everything is not None and everything.upto > newest  # what must not happen
    for _ in range(3):
        rig.help()
    with closing(connect(rig.db)) as conn:
        assert ChatStore(conn).get(rig.chat).summaries["whole"].upto < newest
    assert all("The newest?" not in messages[-1].content
               for kind, messages in rig.model.calls if kind == "fold")  # fmt: skip


def test_an_empty_summary_is_not_stored(rig: Rig) -> None:
    rig.model.summary = ""
    for n in range(4):
        rig.add(f"Question {n}?", LONG)
    rig.add("Now?", None)
    rig.help()
    with closing(connect(rig.db)) as conn:
        kept = ChatStore(conn).get(rig.chat).summaries["whole"]
    assert (kept.text, kept.upto, rig.model.kinds()) == ("", -1, ["fold"])


def test_a_chat_that_is_gone_ends_the_background_call(rig: Rig) -> None:
    with closing(connect(rig.db)) as conn:
        ChatStore(conn).delete(rig.chat)
    assert rig.help(name=True) is True


def test_the_load_is_as_a_reply_is_and_begins_as_one_does(rig: Rig) -> None:
    rig.mind.load(Cancel())
    rig.add("First?", None)
    rig.mind.answer(rig.chat, "First?", lambda text: None, lambda: None, Cancel())
    (kind, loaded), (_, asked) = rig.model.calls
    assert kind == "read" and loaded[:-1] == asked[:-1]


def test_a_long_chat_is_named_from_its_newest_turns(rig: Rig) -> None:
    for n in range(8):
        rig.add(f"Question {n}?", LONG)
    rig.help(name=True, question="The newest?")
    [(kind, messages)] = rig.model.calls
    asked = " ".join(message.content for message in messages)
    assert kind == "title" and "The newest?" in asked and "Question 0?" not in asked


def test_the_log_says_which_call_ended(rig: Rig) -> None:
    rig.model.error = LlmUnavailable("down")
    with structlog.testing.capture_logs() as logs:
        rig.help(name=True)
    [ended] = [entry for entry in logs if entry["event"] == "talk_help_ended"]
    assert ended["naming"] is True and not CONTENT_KEYS & ended.keys()


def on_the_web(rig: Rig, replies: list[Any], plans: list[str]) -> tuple[FakeProvider, FakeWeb]:
    provider, web = FakeProvider(plans, streams=replies), FakeWeb()
    rig.mind._web = lambda: web  # type: ignore[assignment, return-value]
    rig.mind._provider_factory = lambda settings: provider
    return provider, web


def test_a_fact_is_looked_up_said_first_and_kept_with_its_sources(rig: Rig) -> None:
    provider, web = on_the_web(
        rig, ["[web]", "[web]", "A forest giraffe."],
        [web_plan(wikipedia=["Okapi"]), web_plan(wikipedia=["Okapi animal"])],
    )  # fmt: skip
    rig.add("What is an okapi?", None)
    told: list[str] = []
    result = rig.mind.answer(
        rig.chat, "What is an okapi?", told.append, lambda: told.append("(searching)"), Cancel()
    )
    assert told[:2] == [LOOKING, "(searching)"]
    assert result.text == LOOKING + "A forest giraffe." and not result.asked
    assert result.web is not None and len(result.web["searches"]) == 2
    first, second, third = (call[0] for call in provider.stream_calls)
    assert first[:-1] == second[:-1] == third[:-1]  # Ollama has read it already
    assert '<source n="1" title="Okapi"' in second[-1].content
    assert len(web.plans) == 2


def test_with_web_answers_off_nothing_is_looked_up(rig: Rig) -> None:
    rig.add("What is the weather?", None)
    rig.mind.answer(rig.chat, "What is the weather?", lambda t: None, lambda: None, Cancel())
    sent = str(rig.model.calls[0][1])
    assert "You cannot search the web" in sent and "[web]" not in sent


def test_a_search_asked_for_after_some_words_is_made_and_they_are_not_said_twice(rig: Rig) -> None:
    _, web = on_the_web(
        rig, ["Let me look that up. [web]", "A giraffe."], [web_plan(wikipedia=["Okapi"])]
    )
    rig.add("What is an okapi?", None)
    told: list[str] = []
    result = rig.mind.answer(rig.chat, "What is an okapi?", told.append, lambda: None, Cancel())
    assert len(web.plans) == 1
    assert "".join(told) == result.text == "Let me look that up. A giraffe."


def test_an_empty_answer_after_a_search_says_that_nothing_was_found(rig: Rig) -> None:
    on_the_web(rig, ["[web]", ""], [web_plan(wikipedia=["Okapi"])])
    rig.add("What is an okapi?", None)
    told: list[str] = []
    result = rig.mind.answer(rig.chat, "What is an okapi?", told.append, lambda: None, Cancel())
    assert "".join(told) == result.text == LOOKING + NOT_FOUND


def test_the_partner_does_not_read_that_it_looked_something_up(rig: Rig) -> None:
    provider, _ = on_the_web(rig, ["Sure."], [])
    rig.add("What is an okapi?", LOOKING + "A giraffe.")
    rig.add("Thanks.", None)
    rig.mind.answer(rig.chat, "Thanks.", lambda text: None, lambda: None, Cancel())
    assert [m.content for m in provider.stream_calls[0][0]][2] == "A giraffe."


def test_a_blank_reply_to_a_plain_question_is_searched_for(rig: Rig) -> None:
    _, web = on_the_web(
        rig,
        [[ChatChunk("<channel|>"), ChatChunk("", done=True)], "A giraffe."],
        [web_plan(wikipedia=["Okapi"])],
    )
    rig.add("What is an okapi?", None)
    result = rig.mind.answer(rig.chat, "What is an okapi?", lambda t: None, lambda: None, Cancel())
    assert len(web.plans) == 1 and result.text == LOOKING + "A giraffe."
