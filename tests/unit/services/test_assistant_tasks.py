"""Tasks said in a typed chat, through the real service (chat tasks design §5)."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from evra.llm.provider import LlmError
from evra.store.db import connect
from evra.store.tasks import Task, TaskStore
from tests.unit.services.assistant_harness import Fake, Harness
from tests.unit.tasks.test_find import form


@pytest.fixture
def h(tmp_path: Path) -> Iterator[Harness]:
    harness = Harness(tmp_path)
    yield harness
    harness.close()


def kept(h: Harness) -> list[Task]:
    conn = connect(h.paths.db_path)
    try:
        return TaskStore(conn).open()
    finally:
        conn.close()


def ask(h: Harness, service: Any, text: str, chat: str | None = None, n: int = 1, **kw: Any) -> Any:
    reply = service.ask(chat, "general", text, **kw)
    assert reply["ok"] is True
    h.ended(n)
    return reply


def test_a_task_is_saved_after_the_answer_and_shown_under_it(h: Harness) -> None:
    provider = Fake(streams=["Good plan."])
    provider.tasks = [form(said="I'll send the quote by Friday", due="by Friday")]
    reply = ask(h, h.service(provider), "I'll send the quote by Friday.")
    [task] = kept(h)
    shown = h.last(reply["answer"]["id"])
    assert shown["text"] == "Good plan." and [t["id"] for t in shown["tasks"]] == [task.id]
    assert task.remind_at is not None and task.chat_id == reply["chat"]["id"]


def test_a_reminder_is_set_first_and_code_says_when(h: Harness) -> None:
    provider = Fake()  # no answer to stream: the model is not asked for one
    said = "Remind me to call the bank in two hours"
    provider.tasks = [form(said=said, task="Call the bank", remind="in two hours")]
    reply = ask(h, h.service(provider), said + ".")
    shown = h.last(reply["answer"]["id"])
    assert shown["kind"] == "reminded" and provider.stream_calls == []
    assert shown["text"].startswith("I'll remind you ") and "Call the bank" in shown["text"]
    assert len(provider.task_calls) == 1  # not read a second time


def test_a_reminder_with_no_time_asks_and_the_next_message_gives_it(h: Harness) -> None:
    provider = Fake(streams=["Done."])
    provider.tasks = [
        form(said="Remind me to call the bank", task="Call the bank"),
        form(said="Tomorrow at 9", action="change", number=1, due="Tomorrow at 9", task=""),
    ]
    service = h.service(provider)
    first = ask(h, service, "Remind me to call the bank.")
    assert "couldn't tell when" in h.last(first["answer"]["id"])["text"]
    assert kept(h)[0].ask
    second = ask(h, service, "Tomorrow at 9.", first["chat"]["id"], 2)
    [task] = kept(h)
    assert task.remind_at is not None and not task.ask and task.due is None
    assert h.last(first["answer"]["id"])["tasks"] == []  # its row stands under the new turn
    assert len(h.last(second["answer"]["id"])["tasks"]) == 1


def test_more_than_a_reminder_is_answered_too(h: Harness) -> None:
    provider = Fake(streams=["Basil likes sun."])
    said = "Remind me to water the basil tonight"
    provider.tasks = [form(said=said, task="Water the basil", remind="tonight")]
    reply = ask(h, h.service(provider), said + ". Does basil like sun?")
    shown = h.last(reply["answer"]["id"])
    assert shown["text"] == "Basil likes sun." and len(shown["tasks"]) == 1


def test_a_chat_that_is_not_saved_keeps_only_a_reminder(h: Harness) -> None:
    provider = Fake(streams=["Fine."])
    service = h.service(provider)
    first = ask(h, service, "I'll send the quote by Friday.", save=False)
    assert provider.task_calls == [] and kept(h) == []
    said = "Remind me tomorrow to send the quote"
    provider.tasks = [form(said=said, remind="tomorrow")]
    ask(h, service, said + ".", first["chat"]["id"], 2, save=False)
    [task] = kept(h)
    assert task.chat_id is None


def test_a_failed_reading_leaves_the_answer_alone(h: Harness) -> None:
    provider = Fake(streams=["Fine."])
    provider.tasks = [{"tasks": "nonsense"}]
    reply = ask(h, h.service(provider), "I'll send the quote.")
    shown = h.last(reply["answer"]["id"])
    assert (shown["state"], shown["text"], shown["tasks"]) == ("answered", "Fine.", [])


def test_the_chat_is_read_ahead_as_the_next_answer_begins(h: Harness) -> None:
    provider = Fake(streams=["Fine.", "Sure."])
    service = h.service(provider)
    first = ask(h, service, "I'll send the quote.")
    ask(h, service, "And then?", first["chat"]["id"], 2)
    asked = provider.stream_calls[1][0]
    assert provider.read_ahead[0][:-1] == asked[:-1] and len(asked) == 4


def test_a_question_that_came_too_soon_is_read_for_tasks_later(h: Harness) -> None:
    provider = Fake(streams=["Fine.", "Sure."])
    service = h.service(provider)
    first = ask(h, service, "Hello.")
    service._unread[first["chat"]["id"]] = [first["answer"]["id"]]
    provider.task_calls.clear()
    ask(h, service, "And then?", first["chat"]["id"], 2)
    assert ["Hello." in c[1].content for c in provider.task_calls] == [True, True]
    assert service._unread == {}


def test_a_reminder_from_a_chat_that_is_not_saved_can_be_called_off_there(h: Harness) -> None:
    provider = Fake(streams=["Fine.", "Sure."])
    service = h.service(provider)
    said = "Remind me tomorrow to send the quote"
    provider.tasks = [form(said=said, remind="tomorrow")]
    first = ask(h, service, said + ".", save=False)
    provider.tasks = [
        {
            "tasks": [
                *form(said="forget that reminder", action="remove", number=1)["tasks"],
                *form(said="I'll call Ben", task="Call Ben")["tasks"],
            ]
        }
    ]
    ask(h, service, "No, forget that reminder. I'll call Ben.", first["chat"]["id"], 2, save=False)
    assert kept(h) == []  # the reminder is gone, and nothing new is kept


@pytest.mark.parametrize("how", ["stop", "delete"])
def test_a_reminder_ended_while_it_is_read(h: Harness, how: str) -> None:
    provider = Fake()
    provider.hold_tasks = True
    service = h.service(provider)
    reply = service.ask(None, "general", "Remind me to call the bank in two hours.")
    assert provider.held.wait(5)
    if how == "stop":
        service.stop(reply["answer"]["id"])
    else:
        service.delete(reply["chat"]["id"])
    h.ended(1)
    assert kept(h) == []
    if how == "stop":
        shown = h.last(reply["answer"]["id"])
        assert (shown["state"], shown["reason"]) == ("stopped", "stopped")


def test_a_question_during_the_reading_takes_over_and_both_are_read(h: Harness) -> None:
    provider = Fake(streams=["Fine.", "Sure."])
    provider.hold_tasks = True
    service = h.service(provider)
    first = service.ask(None, "general", "I'll send the quote.")
    assert provider.held.wait(5)
    provider.tasks = [form(said="I'll send the quote")]
    ask(h, service, "And then?", first["chat"]["id"], 2)
    assert [t.text for t in kept(h)] == [form()["tasks"][0]["task"]]


def test_a_reading_that_fails_by_itself_leaves_the_model_to_answer(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: Any, **__: Any) -> None:
        raise LlmError("bad reply")

    monkeypatch.setattr("evra.services.assistant_reply.tasks_of_turn", broken)
    reply = ask(h, h.service(Fake(streams=["I can't."])), "Remind me to call the bank.")
    shown = h.last(reply["answer"]["id"])
    assert (shown["state"], shown["text"]) == ("answered", "I can't.")
