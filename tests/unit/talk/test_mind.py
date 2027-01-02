"""What a talk asks the model, with a made-up provider."""

import json
from collections.abc import Iterator, Sequence
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
import structlog

from evra.assistant.compose import due_fold
from evra.assistant.reply import Outcome
from evra.config import LlmSettings
from evra.llm.cancel import Cancel
from evra.llm.provider import ChatChunk, ChatMessage, LlmCancelled, LlmUnavailable
from evra.logging_setup import CONTENT_KEYS
from evra.store.chats import ChatStore
from evra.store.db import connect
from evra.store.migrate import migrate
from evra.store.people import PersonStore
from evra.store.tasks import TaskStore
from evra.talk.messages import Background
from evra.talk.mind import NOT_FOUND, PartnerMind
from evra.talk.partner import LOOKING, TALK_TOKENS, PartnerResult, partner_system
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
    rig.mind._web_answers = lambda: web  # type: ignore[assignment, return-value]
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


def in_meetings(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, streams: list[Any], **outcome: Any
) -> tuple[FakeProvider, list[str]]:
    """The rig's talk in My meetings, whose lookup gives `outcome`; the questions looked up."""
    provider, asked = FakeProvider([], streams=streams), list[str]()

    def run(deps: Any, chat: Any, history: Any, request: Any, **_: Any) -> Outcome:
        assert deps.web is None and request.mode == "meetings"
        asked.append(request.text)
        fields: dict[str, Any] = {
            "state": "answered", "kind": "topic", "text": "", "answer": None, "coverage": None,
            "action": None, "reason": None, "meeting_ids": ("m1",), "model": "m",
            "prompt_version": "", "tokens_in": 1, "tokens_out": 1, "cached_tokens": 0,
            "seconds": 0.1, "dropped": 0, **outcome,
        }  # fmt: skip
        return Outcome(**fields)

    monkeypatch.setattr("evra.talk.mind.run_reply", run)
    rig.mind._provider_factory = lambda settings: provider  # type: ignore[assignment, return-value]
    rig.mind._mode = lambda: "meetings"
    with closing(connect(rig.db)) as conn:
        PersonStore(conn).find_or_create("Priya")
    return provider, asked


POINTS = {
    "points": [
        {"text": "Priya agreed to move the launch to 14 October."},
        {"text": "The press hears first."},
    ]
}


def said(rig: Rig, words: str) -> tuple[PartnerResult, list[str], int]:
    rig.add(words, None)
    told: list[str] = []
    looks: list[bool] = []
    result = rig.mind.answer(rig.chat, words, told.append, lambda: looks.append(True), Cancel())
    assert "".join(told) == result.text
    return result, told, len(looks)


def test_a_lookup_says_that_it_looks_then_only_what_was_found(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    provider, asked = in_meetings(
        rig,
        monkeypatch,
        ["[look] What did Priya agree about the launch?", "Priya moved the launch to 14 October."],
        answer=POINTS,
    )
    result, told, looks = said(rig, "And what about her?")
    assert asked == ["What did Priya agree about the launch?"] and looks == 1
    assert told == ["Let me look. ", "Priya moved the launch to 14 October."]
    assert result.looked is not None and result.looked.meeting_ids == ("m1",)
    assert "14 October" in provider.stream_calls[1][0][1].content  # the points, and no chat


@pytest.mark.parametrize("wrong", ["Arjun moved it to 14 October.", "It moved to 15 October.", ""])
def test_words_that_name_what_was_not_found_are_not_said(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, wrong: str
) -> None:
    with closing(connect(rig.db)) as conn:
        PersonStore(conn).find_or_create("Arjun")
    in_meetings(rig, monkeypatch, ["[look] When is it?", wrong], answer=POINTS)
    result, _, _ = said(rig, "When is the launch?")
    assert result.text == (
        "Let me look. Priya agreed to move the launch to 14 October. The press hears first."
    )


def test_a_question_about_someone_known_is_looked_up_whatever_the_model_says(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, asked = in_meetings(rig, monkeypatch, ["She said yes."], state="not_found")
    result, _, _ = said(rig, "What did Priya say?")
    assert asked == ["What did Priya say?"]
    assert result.text == "Let me look. I couldn't find that in your meetings."


def test_thinking_aloud_is_answered_with_no_lookup(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, asked = in_meetings(rig, monkeypatch, ["Why now?"])
    result, _, looks = said(rig, "I might change jobs.")
    assert (result.text, result.looked, asked, looks) == ("Why now?", None, [], 0)


def test_what_is_not_for_the_meetings_is_answered_by_the_partner(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_meetings(rig, monkeypatch, ["[look] What is an okapi?", "A giraffe."], kind="general")
    result, _, _ = said(rig, "What is an okapi?")
    assert result.text == "Let me look. A giraffe." and result.looked is None


def test_a_lookup_that_was_stopped_says_nothing_more(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_meetings(rig, monkeypatch, ["[look] Who?"], state="stopped", reason="talk")
    rig.add("Who?", None)
    cancel = Cancel()
    with pytest.raises(LlmCancelled):
        rig.mind.answer(rig.chat, "Who?", lambda t: None, lambda: cancel.set("talk"), cancel)


def test_the_web_stays_shut_in_my_meetings(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    _, web = on_the_web(rig, [], [])
    provider, _ = in_meetings(rig, monkeypatch, ["[web]"])
    result, _, _ = said(rig, "I wonder about the weather.")
    assert web.plans == [] and "[look]" in provider.stream_calls[0][0][0].content
    assert result.web is None


def test_not_knowing_is_never_said_before_looking(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    unsure = ["I don't ", "know how long it lasted, as I have no records of the outage."]
    _, asked = in_meetings(
        rig,
        monkeypatch,
        [
            [*(ChatChunk(text) for text in unsure), ChatChunk("", done=True)],
            "[look] How long did the outage last?",
        ],
        answer={"points": [{"text": "The outage lasted 47 minutes."}]},
    )
    result, told, _ = said(rig, "Remind me how long it lasted.")
    assert asked == ["How long did the outage last?"]
    assert told == ["Let me look. ", "The outage lasted 47 minutes."]  # one short point: no A28
    assert result.looked is not None


@pytest.mark.parametrize("reply", ["Thirty.", "It is a switch in the code that turns a part on."])
def test_a_plain_answer_with_no_lookup_is_said_whole(
    rig: Rig, monkeypatch: pytest.MonkeyPatch, reply: str
) -> None:
    in_meetings(rig, monkeypatch, [reply])
    assert said(rig, "Explain what a feature flag is.")[0].text == reply


def test_points_are_said_as_they_are_when_the_words_for_them_fail(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down() -> Any:
        yield ChatChunk("The launch")
        raise LlmUnavailable("down")

    in_meetings(rig, monkeypatch, ["[look] When is it?", down()], answer=POINTS)
    result, _, _ = said(rig, "When is the launch?")
    assert result.text.endswith("14 October. The press hears first.") and result.looked


def test_what_happened_is_never_told_from_what_the_model_knows(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_meetings(rig, monkeypatch, ["[look]", "Priya promised 90,000."], kind="general")
    result, _, _ = said(rig, "What did Priya promise?")
    assert result.text == "Let me look. I couldn't find that in your meetings."


def test_a_blank_reply_to_a_plain_question_is_looked_up(
    rig: Rig, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, asked = in_meetings(rig, monkeypatch, ["", "[look: When is it?]", "Later."], answer=POINTS)
    said(rig, "When is the launch?")
    assert asked == ["When is it?"]


# --- tasks said aloud ----------------------------------------------------------------------------


def form(said: str, task: str, *, due: str = "", remind: str = "") -> str:
    row = {
        "said": said, "action": "add", "number": 0, "who": "you", "for_whom": "",
        "task": task, "due": due, "remind": remind,
    }  # fmt: skip
    return json.dumps({"tasks": [row]})


def with_tasks(rig: Rig, replies: list[Any], forms: list[str]) -> list[tuple[str, Any]]:
    """The model's streamed replies, its forms (A30), and what the window is told."""
    told: list[tuple[str, Any]] = []
    fake = FakeProvider(forms, streams=[list(reply) for reply in replies])
    rig.mind._provider_factory = lambda settings: fake
    rig.mind._emit = lambda event, payload: told.append((event, payload))
    return told


def tasks(rig: Rig) -> list[Any]:
    with closing(connect(rig.db)) as conn:
        return TaskStore(conn).open()


def chunks(text: str) -> list[ChatChunk]:
    return [ChatChunk(text), ChatChunk(done=True)]


def test_a_reminder_is_set_first_and_said_by_code(rig: Rig) -> None:
    words = "Remind me in two hours to call the bank."
    with_tasks(rig, [], [form(words, "Call the bank", remind="in two hours")])
    result, told, _ = said(rig, words)
    assert told == [result.text] and result.text.startswith("Okay, to")  # today, or tomorrow
    assert [t.text for t in tasks(rig)] == ["Call the bank"]


def test_the_partner_answers_what_else_was_asked(rig: Rig) -> None:
    words = "Remind me in two hours to call the bank. What is a mortgage?"
    asked = "Remind me in two hours to call the bank"
    with_tasks(
        rig, [chunks("A loan on a house.")], [form(asked, "Call the bank", remind="in two hours")]
    )
    result, told, _ = said(rig, words)
    assert result.text.startswith("Okay, to") and result.text.endswith("A loan on a house.")
    assert "".join(told) == result.text


def test_the_time_evra_asked_for_is_read_before_it_answers(rig: Rig) -> None:
    words = "Remind me to call the bank."
    with_tasks(rig, [], [form(words, "Call the bank")])
    assert said(rig, words)[0].text == "Okay. When should I remind you?"
    with closing(connect(rig.db)) as conn:  # as the keeper stores it
        chats = ChatStore(conn)
        chats.update(chats.messages(rig.chat)[-1].id, text="Okay. When should I remind you?")
    change = json.loads(form("In two hours", "", remind="in two hours"))
    change["tasks"][0] |= {"action": "change", "number": 1}
    with_tasks(rig, [], [json.dumps(change)])
    assert said(rig, "In two hours.")[0].text.startswith("Okay, to")
    [task] = tasks(rig)
    assert task.remind_at is not None


def test_a_task_is_found_while_evra_speaks_and_then_the_chat_is_read_again(rig: Rig) -> None:
    words = "I'll send Priya the quote."
    told = with_tasks(rig, [chunks("Fine."), chunks("x")], [form(words, "Send Priya the quote")])
    assert said(rig, words)[0].text == "Fine."
    assert tasks(rig) == []
    rig.help(question=words)
    assert [t.text for t in tasks(rig)] == ["Send Priya the quote"]
    assert told == [("promises.changed", {})]  # its answer is still being said: told with that


def test_a_call_the_owner_cut_is_made_after_the_next_reply(rig: Rig) -> None:
    first, second = "I'll send Priya the quote.", "And I'll call Ben."
    with_tasks(
        rig,
        [chunks("Fine."), chunks("Good."), chunks("x")],
        [form(first, "Send Priya the quote"), form(second, "Call Ben")],
    )
    said(rig, first)
    cut = Cancel()
    cut.set("talk")
    assert rig.mind.help(rig.chat, Background(1, False, first, "Fine."), cut) is False
    said(rig, second)
    rig.help(question=second)
    assert [t.text for t in tasks(rig)] == ["Call Ben", "Send Priya the quote"]


def test_remind_me_how_is_a_question(rig: Rig) -> None:
    with_tasks(rig, [chunks("You whisk it.")], [])
    assert said(rig, "Remind me how to make a roux.")[0].text == "You whisk it."


def test_a_worry_said_beside_a_task_is_answered(rig: Rig) -> None:
    first = "I'll send Priya the quote once legal is done."
    second = "I'm worried the price is too high. I'll call Arjun on Friday."
    with_tasks(
        rig,
        [chunks("Fine."), chunks("x"), chunks("Too high for whom?")],
        [form(first, "Send Priya the quote", due="once legal is done")],
    )
    said(rig, first)
    rig.help(question=first)
    assert said(rig, second)[0].text == "Too high for whom?"  # Evra had not asked for a time


def test_a_reminder_with_a_worry_gets_both(rig: Rig) -> None:
    asked = "Remind me in two hours to call the bank."
    with_tasks(
        rig, [chunks("Why the bank?")], [form(asked, "Call the bank", remind="in two hours")]
    )
    text = said(rig, f"{asked} I'm really worried about the loan.")[0].text
    assert text.startswith("Okay, to") and text.endswith("Why the bank?")


def test_words_that_grow_leave_one_task(rig: Rig) -> None:
    words = "Remind me to call the bank."
    with_tasks(rig, [], [form(words, "Call the bank")])
    said(rig, words)
    more = f"{words} About the loan, in two hours."
    with closing(connect(rig.db)) as conn:
        chats = ChatStore(conn)
        question = [m for m in chats.messages(rig.chat) if m.role == "user"][-1]
        conn.execute("UPDATE message SET text = ? WHERE id = ?", (more, question.id))
    grown = form(more, "Call the bank about the loan", remind="in two hours")
    with_tasks(rig, [], [grown])
    rig.mind.answer(rig.chat, more, lambda text: None, lambda: None, Cancel())
    assert [t.text for t in tasks(rig)] == ["Call the bank about the loan"]


def test_what_was_said_last_is_read_as_the_talk_ends(rig: Rig) -> None:
    first, last = "I'll call Ben.", "Remind me in two hours to call the bank."
    with_tasks(
        rig,
        [chunks("Fine.")],
        [form(first, "Call Ben"), form(last, "Call the bank", remind="in two hours")],
    )
    said(rig, first)  # ended before its tasks were looked for
    rig.add(last, None)  # and never answered
    rig.mind.catch_up(rig.chat)
    assert sorted(t.text for t in tasks(rig)) == ["Call Ben", "Call the bank"]
    rig.mind.catch_up(rig.chat)  # nothing is left to read
