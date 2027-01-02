"""One reply on the service's thread (Task 9): its events (stages, batched deltas, the stored
outcome), Stop and a recording that end it, the chat's title, the CPU notice, the fold kept with
the chat, the settings every call runs on, the session's one embedder, what the window's views
read, catch-up, a failure, and a log with no text."""

import json
import threading
import time
from collections.abc import Iterator
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from structlog.testing import capture_logs

from evra.assistant.compose import Turn, compose, general_system
from evra.assistant.plan import meetings_system
from evra.assistant.reply import Deps, Outcome
from evra.config import LlmSettings
from evra.llm.provider import LlmUnavailable
from evra.notes.ask import ask_settings
from evra.notes.brief import brief_settings
from evra.notes.context import estimate_tokens
from evra.services import assistant_reply
from evra.services.assistant import GIVE_WAY_S
from evra.services.views import meeting_list
from evra.store.chats import ChatStore, Summary
from evra.store.db import connect
from evra.store.items import ItemStore
from tests.unit.assistant.reply_harness import brief_reply, plan_reply, points_reply, rows
from tests.unit.services.assistant_harness import (
    A19,
    CHAT_KEYS,
    LLM,
    VIEW_KEYS,
    WAIT_S,
    Down,
    Fake,
    Harness,
    until,
    warm_up_over,
)
from tools.assistant_fixture import NOW

PAYMENTS = "What did we discuss about the payments API?"


@pytest.fixture
def h(tmp_path: Path) -> Iterator[Harness]:
    harness = Harness(tmp_path)
    yield harness
    harness.close()


def test_list_answer_arrives_with_its_rows(h: Harness) -> None:
    provider = Fake([plan_reply(lookups=["meetings"], dates="last week")])
    service = h.service(provider)
    reply = service.ask(None, "meetings", "What's overdue?", True, "overdue", None)
    assert set(reply) == {"ok", "chat", "question", "answer"} and reply["ok"] is True
    chat, question, answer = reply["chat"], reply["question"], reply["answer"]
    assert set(chat) == CHAT_KEYS and set(question) == set(answer) == VIEW_KEYS
    assert (chat["title"], chat["mode"], chat["saved"], chat["replying"]) == (
        "What's overdue?",
        "meetings",
        True,
        True,
    )
    assert (question["role"], question["state"], question["text"]) == (
        "user",
        "sent",
        "What's overdue?",
    )
    assert (answer["role"], answer["state"], answer["kind"], answer["text"]) == (
        "assistant",
        "asking",
        None,
        "",
    )
    h.ended()
    final = h.last(answer["id"])
    assert (final["state"], final["kind"], final["chat_id"], final["stage"]) == (
        "answered",
        "list",
        chat["id"],
        None,
    )
    stored = h.message(answer["id"]).answer
    assert stored is not None
    [listed] = final["lists"]
    assert listed == {
        "what": "promises",
        "count": 11,
        "meetings": 7,
        "side": "both",
        "overdue": True,
        "from": None,
        "to": None,
        "rows": stored["lists"][0]["ids"],  # by id: the window's one list of promises shows them
    }
    assert set(listed["rows"]) == rows("What's overdue?", h.ids)
    assert final["chips"] == [{"chip": "theirs_only"}, {"chip": "mine_only"}]
    assert (final["points"], final["ask"], final["choices"], final["offer"]) == ([], None, [], None)
    opened = service.open_chat(chat["id"])
    assert opened == {
        "chat": {**chat, "replying": False},
        "messages": [question, final],
        "meter": None,
        "note_id": None,
    }
    # the title is proposed on the chat as stored, under My meetings' own block (RULING 21)
    [named] = provider.title_calls
    assert named[0].content == meetings_system(today=NOW.date())
    assert named[1].content == "What's overdue?"
    assert named[2].content.startswith("11 overdue promises from 7 meetings:\n- ")
    # decisions and open questions come as their records, meetings as the meeting list has them
    week = service.ask(chat["id"], "meetings", "/week")
    h.ended(2)
    promises, decided, still_open = h.last(week["answer"]["id"])["lists"]
    kept = h.message(week["answer"]["id"]).answer
    assert kept is not None
    conn = connect(h.paths.db_path)
    items = ItemStore(conn)
    records = {
        r.id: r for kind in ("decision", "open_question") for r in items.current_records(kind)
    }  # fmt: skip
    listed_meetings = {m["id"]: m for m in meeting_list(conn)}
    conn.close()
    assert promises["rows"] == kept["lists"][0]["ids"]
    assert decided["rows"] == [asdict(records[i]) for i in kept["lists"][1]["ids"]] != []
    assert still_open["rows"] == [asdict(records[i]) for i in kept["lists"][2]["ids"]] != []
    met = service.ask(chat["id"], "meetings", "Which meetings did I have last week?")
    h.ended(3)
    [meetings] = h.last(met["answer"]["id"])["lists"]
    assert (meetings["what"], meetings["from"], meetings["to"]) == (
        "meetings",
        "2026-11-16",
        "2026-11-22",
    )
    assert meetings["rows"] == [listed_meetings[h.ids["m6"]], listed_meetings[h.ids["m5"]]]
    assert len(provider.title_calls) == 1


def test_general_streams_in_batches(h: Harness) -> None:
    text = "".join(f"w{n:03d} " for n in range(40))  # forty pieces of five characters
    provider = Fake(streams=[text])
    reply = h.service(provider).ask(None, "general", "Say forty words")
    h.ended()
    answer_id = reply["answer"]["id"]
    deltas = h.deltas(answer_id)
    assert 0 < len(deltas) < 40
    assert "".join(d["text"] for d in deltas) == text
    assert all((d["chat_id"], d["thinking"]) == (reply["chat"]["id"], "") for d in deltas)
    writing, final = h.views(answer_id)
    assert (writing["state"], writing["stage"], writing["text"]) == ("streaming", "writing", "")
    assert (final["state"], final["kind"], final["mode"], final["text"]) == (
        "answered",
        "answer",
        "general",
        text,
    )
    assert (final["stage"], final["stages"]) == (None, [{"stage": "writing", "count": None}])
    names = [name for name, _ in h.events]
    assert names.index("assistant.updated") < names.index("assistant.delta")  # the stage first
    assert h.message(answer_id).text == text


def test_stop_during_a_json_call_frees_the_slot(h: Harness) -> None:
    provider = Fake([plan_reply(lookups=["promises"])], hold_json=True)
    service = h.service(provider)
    reply = service.ask(None, "meetings", "What did I promise?")
    answer_id = reply["answer"]["id"]
    assert provider.held.wait(WAIT_S)  # the plan call is being read
    started = time.monotonic()
    assert service.stop(answer_id) == {"ok": True}
    shown = h.last(answer_id)  # at once: before the reply's thread has ended
    assert (shown["state"], shown["reason"], shown["text"], shown["stage"]) == (
        "stopped",
        "stopped",
        "",
        None,
    )
    assert shown["stages"] == [{"stage": "planning", "count": None}]
    h.ended()
    assert time.monotonic() - started < 1.0 and not h.slot.busy()
    final = h.last(answer_id)
    assert (final["state"], final["reason"]) == ("stopped", "stopped")
    assert (h.message(answer_id).state, h.message(answer_id).reason) == ("stopped", "stopped")
    assert provider.calls == [] and provider.title_calls == []  # the plan was never sent
    assert service.stop(answer_id) == {"ok": False, "reason": "unknown"}  # nothing runs now
    assert service.stop(5) == {"ok": False, "reason": "invalid"}
    again = service.ask(reply["chat"]["id"], "meetings", "What's overdue?", True, "overdue", None)
    h.ended(2)
    assert h.last(again["answer"]["id"])["state"] == "answered"


def test_stop_while_streaming_keeps_the_text(h: Harness) -> None:
    provider = Fake(streams=["One two three four"], hold_at=2)  # "One t", "wo th", then held
    service = h.service(provider)
    reply = service.ask(None, "general", "Count to four")
    chat_id, answer_id = reply["chat"]["id"], reply["answer"]["id"]
    assert provider.held.wait(WAIT_S)
    h.wait(lambda: h.streamed(answer_id) == "One two th", "the text so far sent")
    opened = service.open_chat(chat_id)  # the text so far, kept in memory
    assert opened is not None and opened["chat"]["replying"] is True
    live = opened["messages"][1]
    assert (live["state"], live["text"], live["stage"]) == ("streaming", "One two th", "writing")
    assert service.stop(answer_id) == {"ok": True}
    shown = h.last(answer_id)
    assert (shown["state"], shown["text"], shown["stage"]) == ("stopped", "One two th", None)
    sent = len(h.events)
    h.ended()
    assert "assistant.delta" not in [name for name, _ in h.events[sent:]]  # none after Stop
    assert "One two th".startswith(h.streamed(answer_id))
    final = h.last(answer_id)
    assert (final["state"], final["reason"], final["text"]) == ("stopped", "stopped", "One two th")
    assert h.message(answer_id).text == "One two th"
    assert provider.title_calls == []  # a stopped first answer names nothing


def test_live_events_carry_one_count(h: Harness) -> None:
    text = "".join(f"w{n:03d} " for n in range(40))
    reply = h.service(Fake(streams=[text], gpu=None)).ask(None, "general", "Say forty words")
    h.ended()
    answer_id = reply["answer"]["id"]
    *live, stored = h.counted(answer_id)
    assert [kind for kind, _ in live[:2]] == ["asking", "streaming"]  # "loading", then "writing"
    assert [kind for kind, _ in live[2:]] == ["delta"] * (len(live) - 2) != []
    assert [seq for _, seq in live] == list(range(1, len(live) + 1))  # in the order sent, no gap
    assert stored == ("answered", 0)  # a stored answer counts nothing
    assert reply["answer"]["seq"] == 0  # built before the reply started


def test_a_view_read_while_text_waits_shows_only_the_text_sent(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(assistant_reply, "BATCH_S", WAIT_S * 10)  # no batch goes out by itself
    provider = Fake(streams=["One two three four"], hold_at=2)  # "One t", "wo th", then held
    service = h.service(provider)
    reply = service.ask(None, "general", "Count to four")
    chat_id, answer_id = reply["chat"]["id"], reply["answer"]["id"]
    assert provider.held.wait(WAIT_S)  # "One two th" waits for its batch
    opened = service.open_chat(chat_id)
    assert opened is not None
    live = opened["messages"][1]
    last = h.counted(answer_id)[-1]  # the "writing" stage: no text has gone out
    assert (live["state"], live["text"], live.get("seq")) == ("streaming", "", last[1])
    provider.release()
    h.ended()
    deltas = h.deltas(answer_id)
    assert [d.get("seq") for d in deltas] == [live["seq"] + n for n in range(1, len(deltas) + 1)]
    assert live["text"] + h.streamed(answer_id) == "One two three four"  # nothing twice


def test_a_stopped_view_keeps_the_text_waiting(h: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(assistant_reply, "BATCH_S", WAIT_S * 10)  # no batch goes out by itself
    provider = Fake(streams=["One two three four"], hold_at=2)
    service = h.service(provider)
    reply = service.ask(None, "general", "Count to four")
    answer_id = reply["answer"]["id"]
    assert provider.held.wait(WAIT_S)  # "One two th" waits for its batch
    writing = h.last(answer_id)
    assert service.stop(answer_id) == {"ok": True}
    stopped = h.last(answer_id)
    assert (stopped["state"], stopped["text"]) == ("stopped", "One two th")
    assert stopped.get("seq") == writing.get("seq", -1) + 1  # Stop is the next live event
    h.ended()
    assert h.deltas(answer_id) == []  # no batch follows Stop: its view has the text


def test_recording_stops_the_reply(h: Harness) -> None:
    provider = Fake(streams=["One two three four", "Done."], hold_at=1)
    service = h.service(provider)
    reply = service.ask(None, "general", "Count to four")
    assert provider.held.wait(WAIT_S)
    h.recording = True  # the reply's watcher sees it within WATCH_S
    h.ended()
    final = h.last(reply["answer"]["id"])
    assert (final["state"], final["reason"], final["text"]) == ("stopped", "recording", "One t")
    chat_id = reply["chat"]["id"]
    assert service.ask(chat_id, "general", "And now?") == {"ok": False, "reason": "recording"}
    h.recording = False
    again = service.ask(chat_id, "general", "And now?")
    h.ended(2)
    assert h.last(again["answer"]["id"])["text"] == "Done."


def test_a_title_is_made_of_answered_turns_only(h: Harness) -> None:
    chat_id, ids = h.chat("general", "Pune", [("A lot.", "")])
    conn = connect(h.paths.db_path)
    ChatStore(conn).update(ids[-1], state="skipped", spoken_ms=0)
    conn.close()
    provider = Fake(streams=["Why?"], titles=["Moving to Pune"])
    h.service(provider).ask(chat_id, "general", "Move?")
    h.ended()
    system = general_system(today=NOW.date())
    assert provider.title_calls == [compose(system, [Turn("Move?", "Why?")], A19).messages]


def test_title_proposed_once_and_renamed_titles_kept(h: Harness) -> None:
    provider = Fake(
        streams=["A monad wraps a value.", "A functor maps."], titles=["Monads in brief"]
    )
    service = h.service(provider)
    first = service.ask(None, "general", "What is a monad?")
    chat_id = first["chat"]["id"]
    assert first["chat"]["title"] == "What is a monad?"  # its own words at once
    h.ended()
    assert service.list_chats()[0]["title"] == "Monads in brief"
    turn = Turn("What is a monad?", "A monad wraps a value.")
    assert provider.title_calls == [compose(general_system(today=NOW.date()), [turn], A19).messages]
    service.ask(chat_id, "general", "And a functor?")
    h.ended(2)
    assert len(provider.title_calls) == 1  # once, after the first answer
    assert service.list_chats()[0]["title"] == "Monads in brief"
    # a title the owner gives while the title call runs is the one kept
    held = Fake(streams=["Paris."], titles=["Capital cities"], hold_title=True)
    other = h.service(held)
    asked = other.ask(None, "general", "Capital of France?")
    assert held.held.wait(WAIT_S)
    assert other.rename(asked["chat"]["id"], "Trip planning") == {"ok": True}
    held.release()
    h.ended(3)
    assert len(held.title_calls) == 1
    assert {c["id"]: c["title"] for c in other.list_chats()}[asked["chat"]["id"]] == "Trip planning"
    # and one given before the first answer is never proposed over
    early = Fake(streams=["Berlin."], titles=["Capital cities"], hold_at=0)
    third = h.service(early)
    asked = third.ask(None, "general", "Capital of Germany?")
    assert early.held.wait(WAIT_S)
    assert third.rename(asked["chat"]["id"], "Germany") == {"ok": True}
    early.release()
    h.ended(4)
    assert early.title_calls == []


class DownAtFirst(Fake):
    """Ollama is not running until `down` is cleared, as when the owner starts it."""

    down = True

    def chat_json(self, *args: Any, **kwargs: Any) -> Any:
        if self.down:
            raise LlmUnavailable("down")
        return super().chat_json(*args, **kwargs)

    def chat_stream(self, *args: Any, **kwargs: Any) -> Any:
        if self.down:
            raise LlmUnavailable("down")
        return super().chat_stream(*args, **kwargs)


def test_a_chat_whose_first_answer_failed_is_named_after_the_first_that_holds(h: Harness) -> None:
    provider = DownAtFirst(streams=["Nothing much.", "Still nothing."], titles=["A quiet week"])
    service = h.service(provider)
    first = service.ask(None, "general", "what happened")
    chat_id = first["chat"]["id"]
    h.ended()
    assert h.last(first["answer"]["id"])["state"] == "failed"
    assert service.list_chats()[0]["title"] == "what happened"  # nothing answered to name it by
    provider.down = False
    service.ask(chat_id, "general", "what happened")
    h.ended(2)
    assert service.list_chats()[0]["title"] == "A quiet week"
    service.ask(chat_id, "general", "and since?")
    h.ended(3)
    assert len(provider.title_calls) == 1  # named once


def test_question_during_the_title_call_is_taken(h: Harness) -> None:
    provider = Fake(
        streams=["A monad wraps a value.", "A functor maps."], titles=["Monads"], hold_title=True
    )
    service = h.service(provider)
    first = service.ask(None, "general", "What is a monad?")
    assert provider.held.wait(WAIT_S)  # the answer is stored; the title call holds the slot
    assert h.last(first["answer"]["id"])["state"] == "answered"
    started = time.monotonic()
    second = service.ask(first["chat"]["id"], "general", "And a functor?")
    assert second["ok"] is True and time.monotonic() - started < GIVE_WAY_S
    h.ended(2)
    assert h.last(second["answer"]["id"])["text"] == "A functor maps."
    assert service.list_chats()[0]["title"] == "What is a monad?"  # the title stays
    assert len(provider.title_calls) == 1


class NoPs(Fake):
    """Ollama's list of loaded models can't be read."""

    def gpu_share(self, model: str) -> float | None:
        raise LlmUnavailable("down")


def test_cpu_notice(h: Harness) -> None:
    cases: list[tuple[Fake, list[str], bool]] = [
        (Fake(streams=["Slow."], gpu=0.5), ["writing"], True),
        (Fake(streams=["Fast."], gpu=0.9995), ["writing"], False),
        (Fake(streams=["Fast."], gpu=1.0), ["writing"], False),
        (Fake(streams=["Loaded."], gpu=None), ["loading", "writing"], False),
        (NoPs(streams=["Unknown."]), ["writing"], False),  # the call says what is wrong, if aught
    ]
    for n, (provider, stages, cpu) in enumerate(cases, start=1):
        reply = h.service(provider).ask(None, "general", "Hello?")
        h.ended(n)
        views = h.views(reply["answer"]["id"])
        assert [v["stage"] for v in views[:-1]] == stages  # each stage as it starts
        assert [s["stage"] for s in views[-1]["stages"]] == stages
        assert [v["cpu"] for v in views] == [cpu] * len(views)
    # a list from a starter makes no model call: nothing is loaded, nothing is slow
    reply = h.service(Fake(gpu=None)).ask(None, "meetings", "Overdue?", True, "overdue", None)
    h.ended(len(cases) + 1)
    final = h.last(reply["answer"]["id"])
    assert (final["state"], final["stages"], final["cpu"]) == ("answered", [], False)


def test_a_fold_is_kept_with_the_chat(h: Harness) -> None:
    side = "x" * 675  # 250 tokens a side: eight turns are over the recent turns' 3,000
    chat_id, _ = h.chat("general", "Long talk", [(side, side)] * 8)
    provider = Fake(streams=["We talked at length.", "Short answer."])
    reply = h.service(provider).ask(chat_id, "general", "Anything else?")
    h.ended()
    conn = connect(h.paths.db_path)
    chat = ChatStore(conn).get(chat_id)
    conn.close()
    assert chat.summaries == {  # four turns folded
        "meetings": Summary(),
        "whole": Summary("We talked at length.", 7),
    }
    stages = h.last(reply["answer"]["id"])["stages"]
    assert [s["stage"] for s in stages] == ["folding", "writing"]
    answered = provider.stream_calls[1][0]
    assert answered[0].content == general_system(today=NOW.date(), summary="We talked at length.")
    assert len(answered) == 1 + 2 * 4 + 1  # the four turns left, then the question


def test_every_call_runs_on_askings_settings_with_thinking_off(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    given: list[Deps] = []
    real = assistant_reply.run_reply

    def spy(deps: Deps, *args: Any, **kwargs: Any) -> Outcome:
        given.append(deps)
        return real(deps, *args, **kwargs)

    monkeypatch.setattr(assistant_reply, "run_reply", spy)
    llm = LlmSettings(model="fake:1b", think=True, num_ctx=16384, timeout_s=600, ask_timeout_s=180)
    provider = Fake(['{"ready": true}'], streams=["Hello."])
    service = h.service(provider, llm=lambda: llm)
    service.ask(None, "general", "Hi?")
    h.ended()
    [settings] = h.made
    assert settings == ask_settings(llm.model_copy(update={"think": False}))
    assert (settings.think, settings.keep_alive, settings.num_ctx, settings.timeout_s) == (
        False,
        "5m",
        16384,
        180,
    )
    assert settings.max_output_tokens == llm.ask_output_tokens  # asking's room, thinking off
    assert [deps.llm for deps in given] == [settings]  # catch-up's brief reads them too
    assert provider.stream_calls[0][2] is False  # and the call itself thinks not
    assert service.prepare("meetings") == {"ok": True}
    until(lambda: len(provider.calls) == 1 and warm_up_over(), "the warm-up")
    assert h.made == [settings, settings]  # the warm-up's are the same


def test_one_embedder_for_the_session(h: Harness) -> None:
    topic = plan_reply(kind="topic", standalone=PAYMENTS, lookups=["notes"])
    provider = Fake([topic, points_reply(found=False)] * 3)
    llm = [LLM]
    service = h.service(provider, llm=lambda: llm[0])
    first = service.ask(None, "meetings", PAYMENTS)
    h.ended()
    embedded = list(provider.embed_calls)  # the question and every note line, once each
    assert sum(len(batch) for batch in embedded) > 1
    service.ask(first["chat"]["id"], "meetings", PAYMENTS)
    h.ended(2)
    assert provider.embed_calls == embedded  # the same embedder: nothing embedded again
    llm[0] = LLM.model_copy(update={"embedding_model": "other-embed:1b"})
    service.ask(first["chat"]["id"], "meetings", PAYMENTS)
    h.ended(3)
    assert provider.embed_calls == embedded * 2  # a new model, a new embedder: all again


def test_catch_up_reads_the_newest_notes_with_their_open_records(h: Harness) -> None:
    """From the People page's brief: catch-up reads the person's three newest 1:1s that have a
    note, each as its points then its records still open (RC8), so older 1:1s full of open
    tasks never grow the prompt."""
    task = "Check the vendor's terms and send them on to finance before the review. "
    tasks: list[tuple[Any, str, str | None, str | None]] = [
        ("action_item", f"Task {k} of the kick-off: {task * 2}", "You" if k % 2 else "Them", None)
        for k in range(30)
    ]
    lee = "Lee Chen"
    h.one_on_one(lee, "Kick-off", datetime(2026, 11, 2, 9), points=["Lee joined."], items=tasks)
    old = [("action_item", "Read the old wiki", "Them", None)]
    h.one_on_one(lee, "Intro", datetime(2026, 10, 20, 9), points=["An intro."], items=old)
    h.one_on_one(lee, "Recording 2026-11-26 09:00", datetime(2026, 11, 26, 9), noted=False)
    conn = connect(h.paths.db_path)
    ItemStore(conn).set_status(h.ids["m7.p1"], "done")
    ItemStore(conn).set_status(h.ids["m7.p2"], "dismissed")
    conn.close()
    point = ("Lee will book a shadow shift with the on-call team.", ["m:1"])
    provider = Fake([brief_reply(point)])
    service = h.service(provider)
    reply = service.ask(None, "meetings", "Catch me up on Lee", True, "catch_up", h.ids[lee])
    h.ended()
    [[system, user]] = [[m.content for m in call] for call in provider.calls]
    assert [line.split(" · ")[0] for line in system.splitlines() if line.startswith("[m:")] == [
        "[m:1] Search indexer rollout and on-call rotation prep",
        "[m:2] Onboarding and search indexer project kickoff",
        "[m:3] Kick-off",
    ]
    assert "Them: Book a shadow shift with the on-call team" in system
    assert "Decision: The search indexer will launch behind a feature flag" in system
    assert "Them: Finish the indexer benchmarks" not in system  # done
    assert "You: Sort out staging access" not in system  # set aside
    assert "Task 0 of the kick-off:" in system and "Task 29 of the kick-off:" not in system
    assert "Read the old wiki" not in system and "Recording 2026-11-26" not in system
    settings = brief_settings(LLM)
    room = min(settings.context_budget, settings.num_ctx - settings.max_output_tokens)
    assert estimate_tokens(system + user) < room
    final = h.last(reply["answer"]["id"])
    assert (final["kind"], final["coverage"]["searched"], final["coverage"]["read"]) == (
        "catchup",
        3,
        3,
    )


def test_a_failed_reply_says_why_and_frees_the_slot(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = h.service(Down())
    for n in (1, 2):  # the slot is free again after a failure
        reply = service.ask(None, "general", "Hello?")
        h.ended(n)
        final = h.last(reply["answer"]["id"])
        assert (final["state"], final["reason"], final["kind"]) == (
            "failed",
            "ollama_down",
            "answer",
        )

    def broken(_settings: LlmSettings) -> Any:
        raise RuntimeError("no provider")

    reply = h.service(provider_factory=broken).ask(None, "meetings", "What did I promise?")
    h.ended(3)
    final = h.last(reply["answer"]["id"])
    assert (final["state"], final["reason"], final["kind"]) == ("failed", "llm_error", "topic")
    assert h.message(reply["answer"]["id"]).state == "failed"

    class NoStart(threading.Thread):
        def start(self) -> None:
            raise RuntimeError("can't start new thread")

    with monkeypatch.context() as patch:
        patch.setattr("evra.services.assistant_reply.threading.Thread", NoStart)
        assert service.ask(None, "general", "Hello?") == {"ok": False, "reason": "busy"}
    assert not h.slot.busy()
    conn = connect(h.paths.db_path)
    waiting = conn.execute(
        "SELECT count(*) FROM message WHERE state IN ('asking', 'streaming')"
    ).fetchone()[0]
    conn.close()
    assert waiting == 0  # never an answer left asking with no thread


def test_the_log_has_no_text(h: Harness) -> None:
    provider = Fake(streams=["Paris is the capital."], titles=["French capital facts"])
    service = h.service(provider)
    with capture_logs() as logs:
        service.ask(None, "general", "Capital of France?")
        h.ended()
        service.ask(None, "meetings", "What's overdue?", True, "overdue", None)
        h.ended(2)
    replies = [e for e in logs if e["event"] == "assistant_reply"]
    assert [(e["mode"], e["kind"], e["state"], e["stages"]) for e in replies] == [
        ("general", "answer", "answered", ["writing"]),
        ("meetings", "list", "answered", []),
    ]
    assert all(isinstance(e["seconds"], float) for e in replies)
    dumped = json.dumps(logs).lower()
    for word in ("paris", "france", "capital", "french", "priya", "okafor", "overdue promises"):
        assert word not in dumped, word


def test_the_service_passes_web_into_each_reply(h: Harness) -> None:
    from evra.web.gather import Gathered, Source
    from tests.unit.assistant.test_reply_web import FakeWeb, web_plan

    source = Source(
        1, "wikipedia", "Okapi", "https://en.wikipedia.org/w", "en.wikipedia.org", "", "t"
    )
    web = FakeWeb(Gathered((source,), 1, 0))
    on = [True]
    service = h.service(
        Fake([web_plan(wikipedia=["Okapi"])], streams=["Okapi [1]."]),
        web=lambda: web if on[0] else None,
    )
    reply = service.ask(None, "general", "What is an okapi?")
    h.ended()
    final = h.last(reply["answer"]["id"])
    assert final["state"] == "answered"
    assert [s["n"] for s in final["sources"]] == [1]
    assert [p.wikipedia for p in web.plans] == [("Okapi",)]
