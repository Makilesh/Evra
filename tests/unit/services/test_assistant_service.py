"""The Assistant's service (Task 9): refusals in asking's order, one reply at a time through the
slot asking shares, chats kept or held only in memory, regenerate and choose, rename, delete and
continue, the warm-up, and the window's views of the chats."""

from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from evra.assistant.answer_json import ask_answer, coverage, date_choices, points_answer
from evra.assistant.commands import code_plan, starters
from evra.assistant.compose import general_system
from evra.assistant.grounded import Point
from evra.assistant.lookup import CHOSEN
from evra.assistant.plan import meetings_system
from evra.llm.provider import ChatMessage
from evra.services.ask import PREFILL_SCHEMA, PREFILL_USER, AskService
from evra.services.assistant import MAX_TEXT, PREPARE_EVERY_S
from evra.store.chats import ChatStore, Summary
from evra.store.db import connect
from evra.store.meetings import MeetingStore
from tests.unit.assistant.reply_harness import plan_reply, rows
from tests.unit.services.assistant_harness import (
    CHAT_KEYS,
    INVALID,
    LLM,
    WAIT_S,
    Fake,
    Harness,
    until,
    warm_up_over,
)
from tools.assistant_fixture import NOW

LAST_WEEK = "What did I promise last week?"
OVERDUE = "Which of my promises are overdue?"
PEAK = "How many requests a second does the payments API handle at peak?"


@pytest.fixture
def h(tmp_path: Path) -> Iterator[Harness]:
    harness = Harness(tmp_path)
    yield harness
    harness.close()


def test_refusals_in_order(h: Harness) -> None:
    provider = Fake()
    service = h.service(provider)
    capitals = [("Capital of France?", "Paris."), ("Capital of Germany?", "Berlin.")]
    general, (_, older, question, last) = h.chat("general", "Capitals", capitals)
    plan = code_plan("list", lookups=("promises",), date_words="the week before last")
    ask_back = ask_answer("when", date_choices(), plan)
    turn = [("And before?", "")]
    _, (_, asked) = h.chat("meetings", "Promises", turn, kind="ask_back", answer=ask_back)
    invalid = [
        lambda: service.ask(5, "general", "Hello?"),
        lambda: service.ask(None, "talk", "Hello?"),
        lambda: service.ask(None, "general", "   "),
        lambda: service.ask(None, "general", "x" * (MAX_TEXT + 1)),
        lambda: service.ask(None, "general", None),
        lambda: service.ask(None, "general", "Hello?", "yes"),
        lambda: service.ask(None, "meetings", "Catch me up", True, "everything"),
        lambda: service.ask(None, "meetings", "Catch me up", True, "catch_up", 5),
        lambda: service.regenerate(older, "again"),  # not the chat's last answer
        lambda: service.regenerate(question, "again"),
        lambda: service.regenerate(asked, "again"),  # a My meetings answer
        lambda: service.regenerate(last, "louder"),
        lambda: service.regenerate(None, "again"),
        lambda: service.choose(asked, "button", 0, "This week"),
        lambda: service.choose(asked, "choice", 3, "This week"),  # off its list of three
        lambda: service.choose(asked, "choice", -1, "This week"),
        lambda: service.choose(asked, "choice", True, "This week"),
        lambda: service.choose(asked, "chip", 0, "Only overdue"),  # it offers no chips
        lambda: service.choose(asked, "choice", 0, "  "),
        lambda: service.choose(last, "choice", 0, "This week"),  # a General answer offers none
    ]
    valid = [
        lambda: service.ask(None, "general", "x" * MAX_TEXT),
        lambda: service.ask(general, "general", "Capital of Spain?"),
        lambda: service.regenerate(last, "again"),
        lambda: service.choose(asked, "choice", 0, "This week"),
    ]
    unknown = [
        lambda: service.ask("nope", "general", "Hello?"),
        lambda: service.regenerate("nope", "again"),
        lambda: service.choose("nope", "choice", 0, "This week"),
    ]
    before = h.table("message")

    def refused(calls: list[Callable[[], dict[str, Any]]], reason: str) -> None:
        for n, call in enumerate(calls):
            assert call() == {"ok": False, "reason": reason}, (reason, n)

    h.recording = h.writing = True
    assert h.slot.take()  # a question on the Ask tab holds the slot
    refused(invalid, "invalid")  # bad input first, whatever else is going on
    refused(valid, "recording")
    h.recording = False
    refused(valid, "note")
    h.writing = False
    refused(valid, "busy")  # held by no chat: none is named
    refused(unknown, "busy")
    h.slot.release()
    refused(unknown, "unknown")
    assert not h.slot.busy()  # every refusal gave the slot back
    assert provider.calls == provider.stream_calls == [] and h.events == []
    assert h.table("message") == before


def test_a_note_job_begun_between_the_checks_and_the_take_goes_first(h: Harness) -> None:
    provider = Fake()
    writing = iter([False, True])  # no note job at the first look; one at the second
    service = h.service(provider, note_busy=lambda: next(writing))
    assert service.ask(None, "general", "Hello?") == {"ok": False, "reason": "note"}
    assert not h.slot.busy() and provider.stream_calls == [] and h.table("conversation") == 0


def test_busy_names_the_replying_chat(h: Harness) -> None:
    provider = Fake(streams=["One two three"], hold_at=1)
    service = h.service(provider)
    first = service.ask(None, "general", "Count slowly")
    replying = {"id": first["chat"]["id"], "title": "Count slowly"}
    assert provider.held.wait(WAIT_S)
    busy = {"ok": False, "reason": "busy", "busy_chat": replying}
    assert service.ask(None, "meetings", "What's overdue?", True, "overdue", None) == busy
    assert service.ask(replying["id"], "general", "Faster?") == busy
    assert [(c["id"], c["replying"]) for c in service.list_chats()] == [(replying["id"], True)]
    # the Ask tab takes the same slot: its question and its pre-read wait too
    asker = AskService(
        paths=h.paths,
        llm=lambda: LLM,
        emit=lambda _name, _payload: True,
        recording_busy=lambda: False,
        note_busy=lambda: False,
        provider_factory=lambda _s: Fake(),
        slot=h.slot,
    )
    assert asker.ask(h.ids["m2"], "What was decided?") == {"ok": False, "reason": "busy"}
    assert asker.prepare(h.ids["m2"]) == {"ok": False}
    provider.release()
    h.ended()
    answer_id = first["answer"]["id"]
    final = h.last(answer_id)
    assert (final["state"], final["text"]) == ("answered", "One two three")
    events = [p for name, p in h.events if name.startswith("assistant.")]
    assert {p["chat_id"] for p in events} == {replying["id"]}  # it lands in its own chat
    # a question on the Ask tab holds the assistant back the same way, naming no chat
    assert h.slot.take()
    assert service.ask(replying["id"], "general", "Faster?") == {"ok": False, "reason": "busy"}
    h.slot.release()
    asker.shutdown()  # the app closing (the shared slot): nothing starts
    assert service.ask(replying["id"], "general", "Faster?") == {"ok": False, "reason": "busy"}


def test_unsaved_chat_never_reaches_the_disk(h: Harness) -> None:
    secret = "What should I say about the Zephyrine merger?"
    provider = Fake(streams=["Keep it short.", "Say less."], titles=["Merger talking points"])
    service = h.service(provider)
    reply = service.ask(None, "general", secret, False)
    chat_id = reply["chat"]["id"]
    assert (reply["chat"]["saved"], reply["chat"]["title"]) == (False, secret)
    h.ended()
    [listed] = service.list_chats()
    assert set(listed) == CHAT_KEYS
    assert (listed["id"], listed["title"], listed["saved"]) == (
        chat_id,
        "Merger talking points",
        False,
    )
    opened = service.open_chat(chat_id)
    assert opened is not None
    assert [m["text"] for m in opened["messages"]] == [secret, "Keep it short."]
    service.regenerate(reply["answer"]["id"], "shorter")
    h.ended(2)
    continued = service.continue_chat(chat_id)
    assert continued["ok"] is True and continued["chat"]["saved"] is False
    assert h.table("conversation") == h.table("message") == h.table("message_meeting") == 0
    for name in ("evra.db", "evra.db-wal"):
        path = h.paths.data_dir / name
        assert not path.exists() or b"zephyrine" not in path.read_bytes().lower()
    assert service.delete(chat_id) == {"ok": True}
    assert service.delete(continued["chat"]["id"]) == {"ok": True}
    assert service.list_chats() == [] and service.open_chat(chat_id) is None


def test_chats_are_listed_opened_and_renamed(h: Harness) -> None:
    service = h.service()
    older, _ = h.chat("general", "Older chat", [("Hi?", "Hello.")])
    newer, _ = h.chat("meetings", "Newer chat", [("Anything overdue?", "Two promises.")])
    listed = service.list_chats()
    assert [c["id"] for c in listed] == [newer, older]
    assert all(set(c) == CHAT_KEYS and not c["replying"] and c["saved"] for c in listed)
    opened = service.open_chat(older)
    assert opened is not None and set(opened) == {"chat", "messages", "meter", "note_id"}
    assert (opened["chat"], opened["meter"]) == (listed[1], None)
    assert [(m["role"], m["text"]) for m in opened["messages"]] == [
        ("user", "Hi?"),
        ("assistant", "Hello."),
    ]
    assert service.open_chat("nope") is None and service.open_chat(5) is None
    assert service.rename(older, "  Greetings   and more ") == {"ok": True}
    assert service.list_chats()[1]["title"] == "Greetings and more"
    for chat_id, title, reason in [
        (older, "   ", "invalid"),
        (older, "x" * 201, "invalid"),
        (older, 5, "invalid"),
        (5, "Greetings", "invalid"),
        ("nope", "Greetings", "unknown"),
    ]:
        assert service.rename(chat_id, title) == {"ok": False, "reason": reason}
    conn = connect(h.paths.db_path)
    assert ChatStore(conn).get(older).title_set is True  # the owner's: never replaced
    conn.close()


def test_starters_follow_the_data(h: Harness) -> None:
    conn = connect(h.paths.db_path)
    expected = starters(conn, NOW)
    conn.close()
    found = h.service().starters()
    assert found == expected
    assert found["catch_up"] == {"id": h.ids["Priya Raman"], "name": "Priya Raman"}


def test_regenerate_only_the_last_general_answer(h: Harness) -> None:
    provider = Fake(streams=["Paris.", "Berlin.", "Berlin, on the Spree."])
    service = h.service(provider)
    first = service.ask(None, "general", "Capital of France?")
    h.ended()
    chat_id = first["chat"]["id"]
    second = service.ask(chat_id, "general", "Capital of Germany?")
    h.ended(2)
    assert service.regenerate(first["answer"]["id"], "again") == INVALID
    redo = service.regenerate(second["answer"]["id"], "longer")
    assert redo["ok"] is True and redo["question"] == second["question"]  # the one asked
    answer = redo["answer"]
    assert (answer["id"], answer["state"], answer["text"]) == (second["answer"]["id"], "asking", "")
    h.ended(3)
    assert h.last(answer["id"])["text"] == "Berlin, on the Spree."
    assert h.table("message") == 4  # replaced, not added
    messages = provider.stream_calls[-1][0]
    assert [m.content for m in messages[1:-1]] == ["Capital of France?", "Paris."]
    assert messages[-1].content.endswith("\nAnswer again, with more detail.\nCapital of Germany?")
    # once a My meetings answer comes after it, no General answer is the chat's last
    listed = service.ask(chat_id, "meetings", "What's overdue?", True, "overdue", None)
    h.ended(4)
    assert service.regenerate(listed["answer"]["id"], "again") == INVALID
    assert service.regenerate(answer["id"], "again") == INVALID


def test_a_spoken_answer_given_again_is_a_typed_one(h: Harness) -> None:
    """So the window no longer calls it spoken, and a restart in the middle fails it as typed."""
    _, ids = h.chat("general", "Pune", [("Should I move?", "Said half.")])
    conn = connect(h.paths.db_path)
    ChatStore(conn).update(ids[-1], state="cut", spoken_ms=700)
    conn.close()
    redo = h.service(Fake(streams=["Written."])).regenerate(ids[-1], "again")
    assert (redo["answer"]["state"], redo["answer"]["spoken"]) == ("asking", False)
    h.ended()
    assert h.last(ids[-1])["spoken"] is False


def test_continue_chat_stores_no_answer_for_a_skipped_one(h: Harness) -> None:
    chat_id, ids = h.chat("general", "Pune", [("Rent.", "How much?"), ("A lot.", "")])
    conn = connect(h.paths.db_path)
    ChatStore(conn).update(ids[-1], state="skipped", spoken_ms=0)
    conn.close()
    new = h.service(Fake()).continue_chat(chat_id)["chat"]
    conn = connect(h.paths.db_path)
    summaries = ChatStore(conn).get(new["id"]).summaries
    conn.close()
    whole = "Question: Rent.\nAnswer: How much?\n\nThe owner said: A lot."
    assert summaries == {"meetings": Summary(), "whole": Summary(whole), "private": Summary()}


def test_continue_chat_carries_each_answer_to_who_may_read_it(h: Harness) -> None:
    chat_id, _ = h.chat("general", "Mixed", [("Move?", "Why?")])
    conn = connect(h.paths.db_path)
    store = ChatStore(conn)
    store.add(chat_id, role="user", mode="meetings", state="sent", text="Promised?")
    store.add(chat_id, role="assistant", mode="meetings", state="answered", text="The deck.")
    store.fold(chat_id, "meetings", "Old meetings.", -1)
    store.fold(chat_id, "whole", "Old talk.", 1)
    new = h.service(Fake()).continue_chat(chat_id)["chat"]
    kept = store.get(new["id"]).summaries
    conn.close()
    promised = "Question: Promised?\nAnswer: The deck."
    assert kept == {
        "meetings": Summary(f"Old meetings.\n\n{promised}"),
        "whole": Summary(f"Old talk.\n\n{promised}"),
        "private": Summary("(meetings) old"),  # marked: it used the meetings
    }


def test_general_once_in_my_meetings_is_kept_as_general(h: Harness) -> None:
    """`/general …` in a My meetings chat answers in General, once: its answer is General's
    from the start, so My meetings' history leaves it out (it is not evidence)."""
    provider = Fake(streams=["Objectives and key results."])
    service = h.service(provider)
    reply = service.ask(None, "meetings", "/general what is OKR")
    assert (reply["question"]["mode"], reply["answer"]["mode"]) == ("meetings", "general")
    h.ended()
    final = h.last(reply["answer"]["id"])
    assert (final["mode"], final["kind"], final["text"]) == (
        "general",
        "answer",
        "Objectives and key results.",
    )
    assert h.message(reply["answer"]["id"]).mode == "general"
    assert service.list_chats()[0]["mode"] == "meetings"  # the switch stays where it was
    assert provider.calls == []  # no plan call


def test_choose_runs_without_a_plan_call(h: Harness) -> None:
    question = "What did I promise the week before last?"
    words = "the week before last"  # code reads no dates in them, so it asks when
    planned = plan_reply(dates=words, lookups=["promises"], side="you", standalone=question)
    provider = Fake([planned])
    service = h.service(provider)
    asked = service.ask(None, "meetings", question)
    h.ended()
    ask_back = h.last(asked["answer"]["id"])
    assert (ask_back["kind"], ask_back["ask"]) == ("ask_back", "when")
    assert ask_back["choices"] == [
        {"kind": "dates", "when": when} for when in ("this_week", "last_week", "this_month")
    ]
    chosen = service.choose(asked["answer"]["id"], "choice", 1, " Last week ")
    assert chosen["ok"] is True and chosen["question"]["text"] == "Last week"
    assert (chosen["question"]["mode"], chosen["answer"]["state"]) == ("meetings", "asking")
    h.ended(2)
    listed = h.last(chosen["answer"]["id"])
    [entry] = listed["lists"]
    assert set(entry["rows"]) == rows(LAST_WEEK, h.ids)
    assert (entry["from"], entry["to"], entry["side"]) == ("2026-11-16", "2026-11-22", "you")
    # a chip runs the plan its answer keeps, the same way
    assert listed["chips"][0] == {"chip": "only_overdue"}
    overdue = service.choose(chosen["answer"]["id"], "chip", 0, "Only overdue")
    conn = connect(h.paths.db_path)
    kinds = [ChatStore(conn).message(m["question"]["id"]).kind for m in (asked, chosen, overdue)]
    conn.close()
    assert kinds == [None, CHOSEN, CHOSEN]  # not the owner's words: see `lookup`
    h.ended(3)
    [only] = h.last(overdue["answer"]["id"])["lists"]
    assert only["overdue"] is True
    assert set(only["rows"]) == rows(LAST_WEEK, h.ids) & rows(OVERDUE, h.ids)
    assert len(provider.calls) == 1  # the first question's plan, and no call since
    # a stored answer that lost its plan, or names a choice code doesn't know, runs nothing
    conn = connect(h.paths.db_path)
    store = ChatStore(conn)
    stored = store.message(asked["answer"]["id"]).answer
    assert stored is not None
    store.update(asked["answer"]["id"], answer={**stored, "choices": [{"kind": "dates"}]})
    assert service.choose(asked["answer"]["id"], "choice", 0, "This week") == INVALID
    store.update(asked["answer"]["id"], answer={k: v for k, v in stored.items() if k != "plan"})
    conn.close()
    assert service.choose(asked["answer"]["id"], "choice", 0, "This week") == INVALID
    assert h.count("chats.changed") == 3 and len(provider.calls) == 1


def test_delete_stops_a_running_reply(h: Harness) -> None:
    provider = Fake(streams=["One two three"], hold_at=1)
    service = h.service(provider)
    reply = service.ask(None, "general", "Count slowly")
    chat_id = reply["chat"]["id"]
    assert provider.held.wait(WAIT_S)
    assert service.delete(chat_id) == {"ok": True}
    assert h.count("chats.changed") == 1  # its reply had ended before the chat went
    assert h.last(reply["answer"]["id"])["state"] == "stopped"
    assert not h.slot.busy()
    assert h.table("conversation") == h.table("message") == 0
    assert service.list_chats() == [] and service.open_chat(chat_id) is None
    assert service.delete(chat_id) == {"ok": False, "reason": "unknown"}
    assert service.delete(5) == INVALID
    service.ask(None, "meetings", "What's overdue?", True, "overdue", None)
    h.ended(2)


def test_continue_chat_carries_a_summary(h: Harness) -> None:
    side = "x" * 675
    turns = [(f"Q{n} {side}", f"A{n} {side}") for n in range(4)]
    chat_id, _ = h.chat("meetings", "Budget talk", turns)
    conn = connect(h.paths.db_path)
    ChatStore(conn).fold(
        chat_id, "meetings", "Earlier: hiring.", 1
    )  # the first turn is folded already
    conn.close()
    provider = Fake(streams=["Folded again."])
    service = h.service(provider)
    reply = service.continue_chat(chat_id)
    assert reply["ok"] is True
    new = reply["chat"]
    assert (new["title"], new["mode"], new["saved"], new["replying"]) == (
        "Budget talk (continued)",
        "meetings",
        True,
        False,
    )
    carried = "\n\n".join(
        ["Earlier: hiring.", *(f"Question: Q{n} {side}\nAnswer: A{n} {side}" for n in (1, 2, 3))]
    )
    conn = connect(h.paths.db_path)
    stored = ChatStore(conn).get(new["id"])
    conn.close()
    assert stored.summaries["meetings"] == Summary(carried)
    opened = service.open_chat(new["id"])
    assert opened is not None and (opened["messages"], opened["meter"]) == ([], 1.0)
    # its first reply folds what it carries
    asked = service.ask(new["id"], "meetings", "/promises")
    h.ended()
    assert h.last(asked["answer"]["id"])["stages"][0] == {"stage": "folding", "count": None}
    [(fold_messages, *_)] = provider.stream_calls
    assert fold_messages[0].content == meetings_system(today=NOW.date())
    assert carried in fold_messages[1].content  # there once, not in the system message too
    conn = connect(h.paths.db_path)
    folded = ChatStore(conn).get(new["id"])
    conn.close()
    assert folded.summaries["meetings"] == Summary("Folded again.")
    for bad, reason in [(5, "invalid"), ("nope", "unknown")]:
        assert service.continue_chat(bad) == {"ok": False, "reason": reason}


def test_prepare_once_per_window(h: Harness) -> None:
    provider = Fake(['{"ready": true}'] * 3)
    now = [1000.0]
    service = h.service(provider, clock=lambda: now[0])
    assert service.prepare("general") == {"ok": True}
    until(lambda: len(provider.calls) == 1 and warm_up_over(), "the General warm-up")
    assert provider.calls[0] == [
        ChatMessage("system", general_system(today=NOW.date())),
        ChatMessage("user", PREFILL_USER),
    ]
    assert provider.schemas == [PREFILL_SCHEMA]
    now[0] += PREPARE_EVERY_S - 1
    assert service.prepare("general") == {"ok": False}  # within its window
    assert service.prepare("meetings") == {"ok": True}  # each mode has its own
    until(lambda: len(provider.calls) == 2 and warm_up_over(), "the My meetings warm-up")
    assert provider.calls[1][0].content == meetings_system(today=NOW.date())
    now[0] += 2
    assert service.prepare("general") == {"ok": True}
    until(lambda: len(provider.calls) == 3 and warm_up_over(), "the next General warm-up")
    now[0] += PREPARE_EVERY_S
    # never while something records, writes a note or holds the slot; never an unknown mode
    h.recording = True
    assert service.prepare("general") == {"ok": False}
    h.recording, h.writing = False, True
    assert service.prepare("general") == {"ok": False}
    h.writing = False
    assert h.slot.take()
    assert service.prepare("general") == {"ok": False}
    h.slot.release()
    assert service.prepare("both") == {"ok": False} and service.prepare(5) == {"ok": False}
    assert len(provider.calls) == 3
    # one warm-up at a time
    held = Fake(['{"ready": true}'], hold_json=True)
    other = h.service(held, clock=lambda: now[0])
    assert other.prepare("general") == {"ok": True}
    assert held.held.wait(WAIT_S)
    assert other.prepare("meetings") == {"ok": False}
    held.release()
    until(warm_up_over, "the held warm-up")
    other.shutdown()  # the window closed: none starts
    assert other.prepare("meetings") == {"ok": False}


def test_points_show_their_meetings_and_lines(h: Harness) -> None:
    m2 = h.ids["m2"]
    conn = connect(h.paths.db_path)
    meetings = MeetingStore(conn)
    version = meetings.current_transcript_version(m2)
    assert version is not None
    said = next(u for u in meetings.utterances(version) if "1,200 requests" in u.text)
    started = int(meetings.get_meeting(m2)["started_at"])
    plan = code_plan("detail", standalone=PEAK)
    point = Point("The payments API handles 1,200 requests a second at peak.", (m2,), (said.id,))
    searched = coverage(searched=8, read=1, dates=None, source="lines")
    turns = [(PEAK, ""), ("And how long was the outage?", "")]
    chat_id, (_, found, _, nothing) = h.chat("meetings", "Payments", turns, kind="detail")
    general, _ = h.chat("general", "Promises", [("What did Priya promise?", "I can't see them.")])
    store = ChatStore(conn)
    offered = store.messages(general)[1].id
    store.update(found, answer=points_answer([point], plan, []), coverage=searched)
    store.update(nothing, state="not_found", answer=points_answer((), plan, (), offer="general"))
    store.update(offered, answer={"offer": "meetings"})
    conn.close()
    service = h.service()
    opened = service.open_chat(chat_id)
    assert opened is not None
    view, none_found = opened["messages"][1], opened["messages"][3]
    assert view["points"] == [
        {
            "text": point.text,
            "meetings": [
                {
                    "id": m2,
                    "title": "Payments API schema and rollout strategy",
                    "started_at": started,
                }
            ],
            "lines": [
                {
                    "utterance_id": said.id,
                    "meeting_id": m2,
                    "start_ms": said.start_ms,
                    "speaker": "Sam Okafor",  # the meeting's names, as its transcript shows
                    "text": said.text,
                }
            ],
            "passages": [],  # it cites no document
        }
    ]
    assert (view["coverage"], view["offer"], view["kind"]) == (searched, None, "detail")
    assert (none_found["state"], none_found["points"], none_found["offer"]) == (
        "not_found",
        [],
        "general",
    )
    other = service.open_chat(general)
    assert other is not None and other["messages"][1]["offer"] == "meetings"  # RULING 16
    # read as the view is built: the meeting's name today, and a line no longer in its
    # transcript is left out
    conn = connect(h.paths.db_path)
    MeetingStore(conn).rename_meeting(m2, "Payments, renamed")
    MeetingStore(conn).create_transcript_version(m2, kind="final", model="again")
    conn.close()
    again = service.open_chat(chat_id)
    assert again is not None
    [shown] = again["messages"][1]["points"]
    assert (shown["meetings"][0]["title"], shown["lines"]) == ("Payments, renamed", [])


def test_an_ask_tab_question_during_the_title_call_is_taken(h: Harness) -> None:
    """Spec §5.3: a question that arrives during a chat's title call waits the second or two and
    is never refused; a meeting's Ask tab shares the slot, so its question makes the call give way
    as the Assistant's own do (final review W4)."""
    provider = Fake(streams=["A monad wraps a value."], titles=["Monads"], hold_title=True)
    service = h.service(provider)
    first = service.ask(None, "general", "What is a monad?")
    assert provider.held.wait(WAIT_S)  # the answer is stored; the title call holds the slot
    asker = AskService(
        paths=h.paths,
        llm=lambda: LLM,
        emit=lambda _name, _payload: True,
        recording_busy=lambda: False,
        note_busy=lambda: False,
        provider_factory=lambda _s: Fake(replies=['{"found": false, "points": []}']),
        slot=h.slot,
        title_gives_way=service.take_from_title,
    )
    assert asker.ask(h.ids["m2"], "What was decided?")["ok"] is True
    assert h.slot.wait_free(WAIT_S) == "free"  # the question was answered and let go
    h.ended()
    assert service.list_chats()[0]["title"] == "What is a monad?"  # the title stays
    assert first["ok"] is True
