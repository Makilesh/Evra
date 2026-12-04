"""An answer keeps the steps it took (RULING 22, spec §5.9: "The stage line stays with the answer,
folded, as a record of the steps taken"). Its stages are kept in its answer JSON and read back by
the view after the reply and after a restart. They never reach a prompt or change a choice, and a
regenerated answer keeps only its own."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from evra.assistant.answer_json import last_rows
from evra.assistant.compose import history_turns
from evra.assistant.grounded import note_evidence
from evra.assistant.lookups import Scope, meetings_in
from evra.assistant.plan import meetings_system, plan_lists, plan_messages
from evra.store.chats import ChatStore, Message
from evra.store.db import connect
from tests.unit.assistant.reply_harness import plan_reply, points_reply
from tests.unit.services.assistant_harness import WAIT_S, Fake, Harness
from tools.assistant_fixture import NOW

PAYMENTS = "What did we discuss about the payments API?"
SAID = "Sam Okafor said the payments API handles 1,200 requests per second at peak."


@pytest.fixture
def h(tmp_path: Path) -> Iterator[Harness]:
    harness = Harness(tmp_path)
    yield harness
    harness.close()


def _steps(*steps: tuple[str, int | None]) -> list[dict[str, Any]]:
    return [{"stage": stage, "count": count} for stage, count in steps]


def _topic(h: Harness) -> list[str]:
    """The plan and the answer of a topic question on the payments API, its one point citing
    Sam's note (m2) under the alias every note is read with."""
    conn = connect(h.paths.db_path)
    try:
        evidence = note_evidence(conn, meetings_in(conn, Scope()), PAYMENTS, None)
    finally:
        conn.close()
    assert evidence is not None
    m2 = next(alias for alias, mid in evidence.aliases.items() if mid == h.ids["m2"])
    plan = plan_reply(kind="topic", standalone=PAYMENTS, lookups=["notes"])
    return [plan, points_reply((SAID, [m2]))]


def test_an_answer_keeps_the_stages_it_took(h: Harness) -> None:
    service = h.service(Fake(_topic(h)))
    reply = service.ask(None, "meetings", PAYMENTS)
    h.ended()
    chat_id, answer_id = reply["chat"]["id"], reply["answer"]["id"]
    final = h.last(answer_id)
    assert final["stages"] == _steps(("planning", None), ("reading", 8), ("checking", 1))
    opened = service.open_chat(chat_id)
    assert opened is not None and opened["messages"][1]["stages"] == final["stages"]
    stored = h.message(answer_id).answer
    assert stored is not None and stored["stages"] == final["stages"]
    restarted = h.service().open_chat(chat_id)  # a new service on the same data folder
    assert restarted is not None and restarted["messages"][1]["stages"] == final["stages"]
    # a stopped reply keeps the stages it reached
    held = Fake([plan_reply()], hold_json=True)
    other = h.service(held)
    asked = other.ask(chat_id, "meetings", "What did I promise?")
    assert held.held.wait(WAIT_S)
    assert other.stop(asked["answer"]["id"]) == {"ok": True}
    h.ended(2)
    again = h.service().open_chat(chat_id)
    assert again is not None
    stopped = again["messages"][3]
    assert (stopped["state"], stopped["stages"]) == ("stopped", _steps(("planning", None)))
    # a General answer keeps its own, beside its offer of My meetings
    general = Fake(streams=["I can't see your meetings."], gpu=None)
    asked = h.service(general).ask(None, "general", "What did Priya promise?")
    h.ended(3)
    shown = h.service().open_chat(asked["chat"]["id"])
    assert shown is not None
    loaded = _steps(("loading", None), ("writing", None))
    assert (shown["messages"][1]["offer"], shown["messages"][1]["stages"]) == ("meetings", loaded)
    assert h.message(asked["answer"]["id"]).answer == {"offer": "meetings", "stages": loaded}
    # a starter's list takes no step: its answer is kept as answer_json built it
    listed = service.ask(None, "meetings", "What's overdue?", True, "overdue", None)
    h.ended(4)
    kept = h.message(listed["answer"]["id"]).answer
    assert kept is not None and set(kept) == {"lists", "plan", "chips"}


def test_a_detail_answer_says_it_reads_lines_while_it_reads(h: Harness) -> None:
    """Task 13's C3: the page words a live stage by the answer's kind ("detail" reads lines), so
    the live view carries the kind once the plan has picked it, not only once it is stored."""
    outage = "How long did the outage last?"
    plan = plan_reply(kind="detail", standalone=outage, lookups=["lines"])
    service = h.service(Fake([plan, points_reply(found=False)]))
    answer_id = service.ask(None, "meetings", outage)["answer"]["id"]
    h.ended()
    live = {view["stage"]: view["kind"] for view in h.views(answer_id) if view["stage"]}
    assert live == {"planning": None, "reading": "detail", "checking": "detail"}


def _bare(message: Message) -> Message:
    """The message as it was stored before an answer kept its stages."""
    if message.answer is None:
        return message
    answer = {k: v for k, v in message.answer.items() if k != "stages"}
    return dataclasses.replace(message, answer=answer)


def test_stages_never_reach_a_prompt_or_change_a_choice(h: Harness) -> None:
    listed = plan_reply(lookups=["promises"])
    provider = Fake([*_topic(h), listed, plan_reply(kind="general")])
    service = h.service(provider)
    first = service.ask(None, "meetings", PAYMENTS)
    h.ended()
    chat_id = first["chat"]["id"]
    promised = service.ask(chat_id, "meetings", "What did I promise?")
    h.ended(2)
    conn = connect(h.paths.db_path)
    history = ChatStore(conn).messages(chat_id)
    answers = [m.answer for m in history if m.role == "assistant"]
    assert all(a is not None and a["stages"] for a in answers)  # each keeps its steps
    plain = [_bare(m) for m in history]
    question = "Which of those matter most?"
    turns = history_turns(plain, mode="meetings", after=-1)
    lists = plan_lists(conn, last_rows(plain))
    expected, _ = plan_messages(meetings_system(today=NOW.date()), turns, lists, question, NOW)
    conn.close()
    service.ask(chat_id, "meetings", question)
    h.ended(3)
    assert provider.calls[3] == expected  # the plan call reads the history as before
    assert not any('"stage"' in m.content for call in provider.calls for m in call)
    # a chip on an answer that keeps its stages runs as before, with no plan call
    chips = h.last(promised["answer"]["id"])["chips"]
    assert chips[0] == {"chip": "only_overdue"}
    chosen = service.choose(promised["answer"]["id"], "chip", 0, "Only overdue")
    h.ended(4)
    [overdue] = h.last(chosen["answer"]["id"])["lists"]
    assert overdue["overdue"] is True and len(provider.calls) == 4


def test_a_regenerated_answer_keeps_only_its_own_stages(h: Harness) -> None:
    provider = Fake(streams=["Paris.", "Paris, on the Seine."], gpu=None)
    service = h.service(provider)
    first = service.ask(None, "general", "Capital of France?")
    h.ended()
    answer_id = first["answer"]["id"]
    assert h.last(answer_id)["stages"] == _steps(("loading", None), ("writing", None))
    provider.gpu = 1.0  # loaded by now
    redo = service.regenerate(answer_id, "longer")
    assert redo["ok"] is True and redo["answer"]["stages"] == []  # the old steps went with it
    h.ended(2)
    own = _steps(("writing", None))
    assert h.last(answer_id)["stages"] == own
    assert h.message(answer_id).answer == {"stages": own}
    opened = h.service().open_chat(first["chat"]["id"])
    assert opened is not None and opened["messages"][1]["stages"] == own
