"""The searches of one answer: what may be searched for, and the second try."""

import dataclasses
import time
from datetime import datetime
from typing import Any

import pytest

from evra.assistant.lookup import (
    AFTER_MEETINGS,
    CHOSEN,
    FROM_MEETINGS,
    Lookup,
    carried_private,
    conversation,
    names_and_numbers,
)
from evra.llm.cancel import Cancel
from evra.store.chats import MemoryChats, Message, Summary
from evra.web.found import Found
from evra.web.gather import Failure, Gathered, Source, WebSources
from tests.unit.assistant.test_reply_web import SOURCE, FakeWeb, web_plan
from tests.unit.notes.fakes import FakeProvider

NOW = datetime(2027, 1, 2, 9, 0)


def chat(*turns: tuple[str, str, str]) -> list[Message]:
    """(mode, the owner's question, Evra's answer) turns."""
    chats = MemoryChats()
    made = chats.create(mode="general", title="t")
    for mode, question, answer in turns:
        assert mode in ("general", "meetings")
        chats.add(made.id, role="user", mode=mode, state="sent", text=question)  # type: ignore[arg-type]
        kept: dict[str, Any] = (
            {"answer": {"points": [{"text": answer}]}} if mode == "meetings" else {"text": answer}
        )
        row = chats.add(made.id, role="assistant", mode=mode, state="asking", kind="topic")  # type: ignore[arg-type]
        chats.update(row.id, state="answered", **kept)
    return chats.messages(made.id)


MEETING = ("meetings", "What did we agree?", "Zorblatt Ltd pays 41,500 by March. The rent is up.")

NEW = MemoryChats().create(mode="general", title="t")


def look(
    plans: list[str], messages: list[Message], question: str, *, web: Any = None, **summaries: str
) -> tuple[Lookup, FakeProvider, Any]:
    provider, web = FakeProvider(plans), web or FakeWeb()
    chat_ = MemoryChats().create(mode="general", title="t")
    kept = {kind: Summary(text) for kind, text in summaries.items()}
    chat_ = dataclasses.replace(chat_, summaries={**chat_.summaries, **kept})  # type: ignore[dict-item]
    looking = Lookup(
        provider,
        web,
        model="m",
        chat=chat_,
        messages=messages,
        question=question,
        now=NOW,
        cancel=Cancel(),
        on_stage=lambda stage, count: None,
    )
    looking.search()
    return looking, provider, web


def test_a_my_meetings_answer_is_never_read_by_the_writer_of_the_search() -> None:
    _, provider, _ = look([web_plan()], chat(MEETING), "Who are they?")
    assert "Zorblatt" not in str(provider.calls) and FROM_MEETINGS in str(provider.calls)
    assert [turn.answer for turn in conversation(chat(MEETING), NEW)] == [FROM_MEETINGS]


def test_a_name_or_number_only_from_the_meetings_is_never_searched_for() -> None:
    """Even when a General answer repeated it, in any case, and in every kind of search."""
    told = chat(MEETING, ("general", "Say that again.", "Zorblatt pays 41500."))
    for plan in (
        {"wikipedia": ["zorblatt company"]},
        {"wikipedia": ["rent 41500 a year"]},
        {"news": "Zorblatt's rent"},
        {"weather": {"place": "Zorblatt", "days": 1}},
    ):
        looking, _, web = look([web_plan(**plan)], told, "What is known about them?")
        assert web.plans == [] and looking.held_back and not looking.searches
    looking, _, web = look(
        [web_plan(wikipedia=["Zorblatt"])], [], "Them?", meetings="Zorblatt pays"
    )
    assert web.plans == [] and looking.held_back


def test_the_rest_of_the_plan_goes_ahead() -> None:
    plan = web_plan(wikipedia=["Zorblatt", "rent law 2027"])
    _, _, web = look([plan], chat(MEETING), "What does the law say?")
    assert [p.wikipedia for p in web.plans] == [("rent law 2027",)]


def test_what_the_owner_typed_or_a_source_named_may_be_searched_for() -> None:
    _, _, web = look([web_plan(wikipedia=["Zorblatt"])], chat(MEETING), "Look up zorblatt.")
    assert len(web.plans) == 1
    sourced = chat(MEETING, ("general", "Anything?", "Yes."))
    sourced[-1] = dataclasses.replace(sourced[-1], answer={"sources": [{"title": "Zorblatt"}]})
    _, _, web = look([web_plan(wikipedia=["Zorblatt"])], sourced, "Who are they?")
    assert len(web.plans) == 1


def test_names_and_numbers() -> None:
    assert names_and_numbers("The rent, at Acme, is 41,500 for Q3. \u6771\u4eac") == {
        "acme", "41", "500", "41500", "q", "3", "\u6771\u4eac",
    }  # fmt: skip


class Webs(FakeWeb):
    """Gives each of `several` in turn."""

    def __init__(self, *several: Gathered) -> None:
        super().__init__()
        self.several = list(several)

    def gather(self, plan: Any, cancel: Cancel, *, spent_s: float = 0.0) -> Gathered:
        super().gather(plan, cancel)
        return self.several.pop(0)


def test_nothing_found_is_tried_once_more_at_once_and_told_what_was_tried() -> None:
    web = Webs(Gathered((), 1, 0), Gathered((SOURCE,), 1, 0))
    plans = [web_plan(wikipedia=["Okapy"]), web_plan(wikipedia=["Okapi"])]
    looking, provider, _ = look(plans, [], "An okapy?", web=web)
    assert "Searched for: Okapy" in str(provider.calls[1])
    assert [s["text"] for s in looking.searches] == ["Okapy", "Okapi"]
    assert looking.sources == (SOURCE,) and not looking.may_search


def test_a_web_that_is_down_is_not_tried_again() -> None:
    web = Webs(Gathered((), 1, 1, (Failure("wikipedia", None, "offline"),)))
    looking, provider, _ = look([web_plan(wikipedia=["Okapi"])], [], "Okapi?", web=web)
    assert looking.web_failed and len(provider.calls) == 1


def test_new_sources_go_after_the_first_ones_and_a_search_is_never_repeated() -> None:
    other = Source(1, "wikipedia", "Giraffe", "https://x.org/g", "x.org", "", "Tall.")
    web = Webs(Gathered((SOURCE,), 1, 0), Gathered((SOURCE, other), 1, 0))
    plans = [web_plan(wikipedia=["Okapi"]), web_plan(wikipedia=["okapi", "Giraffe"])]
    looking, _, _ = look(plans, [], "Okapi?", web=web)
    assert looking.may_search
    looking.search()
    assert web.plans[1].wikipedia == ("Giraffe",)
    assert [(s.n, s.title) for s in looking.sources] == [(1, "Okapi"), (2, "Giraffe")]
    assert not looking.may_search


@pytest.mark.parametrize(
    ("answer", "query"),
    [
        ("Budget 2026 4,15,000 agreed.", "rent 415000"),
        ("Rs41,500 a month.", "rent 41500"),
        ("It is 41,500INR.", "rent 41500"),
        ("Call +91 98400 12345.", "9840012345"),
        ("Call (044) 555-0199.", "5550199"),
        ("Order AB-1234.", "AB1234"),
        ("O'Brien pays.", "OBrien"),
        ("Zorblatt pays 41,500 by March.", "rent 41500 2027"),
        ("Zorblatt pays 41,500 by March.", "rent 2027 41,500"),
        ("Budget 2026 41,500 agreed.", "rent 41500"),
        ("Call 555 0199.", "555-0199"),
        ("Call 555 0199.", "5550199 caller"),
        ("It was with Jos\u00e9 Garc\u00eda.", "Jose Garcia"),
    ],
)
def test_a_number_or_name_written_another_way_is_still_held_back(answer: str, query: str) -> None:
    told = chat(("meetings", "What was it?", answer))
    _, _, web = look([web_plan(wikipedia=[query])], told, "What is known about it?")
    assert web.plans == []


def test_a_question_code_worded_is_not_the_owner_s_words() -> None:
    told = chat(("meetings", "Catch me up on Priya Nair", "Priya Nair sends the quote."))
    told[0] = dataclasses.replace(told[0], kind=CHOSEN)
    _, provider, web = look([web_plan(wikipedia=["Priya Nair"])], told, "What is she known for?")
    assert web.plans == [] and "Priya" not in str(provider.calls)


def test_a_continued_chat_keeps_the_first_one_s_meeting_words_off_the_web() -> None:
    """Also when its summary of the meetings left them out. What the owner said is free, unless
    the summary of the meetings holds it too: that errs on the safe side."""
    first = chat(MEETING, ("general", "Is March cold?", "It is mild."))
    private = carried_private(first, MemoryChats().create(mode="general", title="t"))
    assert "zorblatt" in private.split() and "march" not in private.split()
    plan = web_plan(wikipedia=["Zorblatt"])
    _, _, web = look([plan], [], "Who is it?", whole="With Zorblatt.", private=private)
    assert web.plans == []


def test_a_currency_named_in_a_meeting_can_be_looked_up() -> None:
    told = chat(("meetings", "What was it?", "He pays 400 USD."))
    _, _, web = look(
        [web_plan(rates={"from": "USD", "to": "INR"})], told, "How many rupees is a dollar?"
    )
    assert len(web.plans) == 1


def test_the_same_page_cut_to_another_length_is_not_listed_twice() -> None:
    shorter = dataclasses.replace(SOURCE, text="Te")
    web = Webs(Gathered((SOURCE,), 1, 0), Gathered((shorter,), 1, 0))
    plans = [web_plan(wikipedia=["Okapi"]), web_plan(wikipedia=["Okapi animal"])]
    looking, _, _ = look(plans, [], "Okapi?", web=web)
    looking.search()
    assert looking.sources == (SOURCE,)


def test_both_searches_share_one_limit_of_time() -> None:
    seen: list[str] = []

    def slow(http: object, query: str) -> list[Found]:
        seen.append(query)
        time.sleep(0.15 if len(seen) == 1 else 5)
        return [Found("wikipedia", query, f"https://x.org/{query}", "x.org", "Text.")]

    def sources(budget_s: float) -> WebSources:
        return WebSources(None, today=NOW.date, budget_s=budget_s, looks={"wikipedia": slow})  # type: ignore[arg-type, dict-item]

    plans = [web_plan(wikipedia=["one"]), web_plan(wikipedia=["two"])]
    looking, _, _ = look(plans, [], "Which?", web=sources(0.5))
    began = time.monotonic()
    looking.search()
    assert seen == ["one", "two"] and time.monotonic() - began < 0.45
    seen.clear()
    looking, provider, _ = look(plans, [], "Which?", web=sources(0.1))
    assert not looking.sources and not looking.may_search and len(provider.calls) == 1


def test_a_number_the_owner_gave_is_free_however_it_is_grouped() -> None:
    told = chat(("meetings", "Is the rent 41500 in 2027?", "Yes, in 2027 41,500."))
    for query in ("rent 41500 2027", "rent 41,500", "rent 2027"):
        _, _, web = look([web_plan(wikipedia=[query])], told, "What is usual?")
        assert len(web.plans) == 1, query


def test_a_choice_s_words_stay_private_when_its_answer_lacks_them_or_it_is_asked_again() -> None:
    told = chat(
        ("meetings", "Priya Nair", "She sends the quote."),
        ("meetings", "Priya Nair", "She sends the quote."),  # "Ask again": a typed question now
        ("general", "Who was that?", "It was Priya Nair."),
    )
    told[0] = dataclasses.replace(told[0], kind=CHOSEN)
    for question in ("What is she known for?", "Priya Nair"):  # the last: "Ask in General"
        _, _, web = look([web_plan(wikipedia=["Priya Nair"])], told, question)
        assert web.plans == []


def test_a_second_rate_is_kept_beside_the_first() -> None:
    def rate(title: str) -> Source:
        return dataclasses.replace(SOURCE, tool="rates", title=title, url="https://rates.test/")

    web = Webs(Gathered((rate("USD to INR"),), 1, 0), Gathered((rate("EUR to INR"),), 1, 0))
    plans = [web_plan(rates={"from": c, "to": "INR"}) for c in ("USD", "EUR")]
    looking, _, _ = look(plans, [], "A dollar, no, a euro in rupees?", web=web)
    looking.search()
    assert [s.title for s in looking.sources] == ["USD to INR", "EUR to INR"]


def test_numbers_known_apart_do_not_make_a_private_one_known() -> None:
    told = chat(
        ("meetings", "We have 41 desks and 500 chairs. And the rent?", "It is 41,500."),
    )
    for query in ("rent 41,500", "rent 41500"):
        _, _, web = look([web_plan(wikipedia=[query])], told, "What is usual?")
        assert web.plans == [], query


def test_the_text_of_a_web_page_frees_no_private_word() -> None:
    page = dataclasses.replace(SOURCE, text="Many, among them Zorblatt.")
    web = Webs(Gathered((page,), 1, 0), Gathered((), 0, 0))
    plans = [web_plan(wikipedia=["Okapi"]), web_plan(wikipedia=["Zorblatt"])]
    looking, _, _ = look(plans, chat(MEETING), "Okapi?", web=web)
    looking.search()
    assert looking.held_back and len(web.plans) == 1


def test_answers_after_a_removed_one_are_kept_from_the_writer_of_a_search() -> None:
    told = chat(MEETING, ("general", "Say it again.", "Zorblatt pays."))
    told[1] = dataclasses.replace(told[1], state="removed", answer=None)
    _, provider, _ = look([web_plan(wikipedia=["Okapi"])], told, "Who are they?")
    assert "Zorblatt" not in str(provider.calls)


def test_a_chat_continued_after_its_meeting_was_deleted_keeps_its_words_private() -> None:
    first = chat(MEETING, ("general", "Say it again.", "Zorblatt pays."))
    first[1] = dataclasses.replace(first[1], state="removed", answer=None)
    private = carried_private(first, MemoryChats().create(mode="general", title="t"))
    _, _, web = look([web_plan(wikipedia=["Zorblatt"])], [], "Who are they?", private=private)
    assert web.plans == []


def test_an_answer_that_may_repeat_the_meetings_is_not_read_by_the_writer_of_searches() -> None:
    again = ("general", "So remind me why?", "The supplier went insolvent, owing forty thousand.")
    before = ("general", "What is an okapi?", "A giraffe.")
    answers = [turn.answer for turn in conversation(chat(before, MEETING, again), NEW)]
    assert answers == ["A giraffe.", FROM_MEETINGS, AFTER_MEETINGS]


@pytest.mark.parametrize(
    ("query", "held"),
    [
        ("forty-one thousand five hundred rent", True),
        ("41.5k rent", True),
        ("Let It Be album", False),
    ],
)
def test_a_number_from_the_meetings_is_known_however_it_is_written(query: str, held: bool) -> None:
    told = ("meetings", "What did we agree?", "Let me look. Zorblatt pays 41,500.")
    looking, _, _ = look([web_plan(wikipedia=[query])] * 2, chat(told), "Look that up")
    looking.search()
    assert looking.held_back is held


def test_a_web_answer_after_the_meetings_is_read_by_its_titles_only() -> None:
    messages = chat(MEETING, ("general", "And the news?", "Your supplier went insolvent."))
    sourced = {"sources": [{"title": "Insolvency"}]}
    messages[-1] = dataclasses.replace(messages[-1], answer=sourced)
    assert conversation(messages, NEW)[-1].answer == "(answered from the web: Insolvency)"


def test_a_continued_chat_still_keeps_later_answers_from_the_writer_of_searches() -> None:
    nameless = ("meetings", "What happened?", "the supplier went insolvent")
    again = ("general", "Why again?", "The supplier went insolvent.")
    for carried in (carried_private(chat(nameless), NEW), "(meetings)"):
        summaries = {**NEW.summaries, "private": Summary(carried)}
        continued = dataclasses.replace(NEW, summaries=summaries)  # type: ignore[arg-type]
        assert conversation(chat(again), continued)[0].answer == AFTER_MEETINGS
        assert "(meetings)" in carried_private([], continued)  # and the next one
    assert carried_private(chat(again), NEW) == ""
