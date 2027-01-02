"""The web searches of one answer, typed or spoken (Talk design §6.2): written from the
conversation (A22), kept clear of what only the owner's meetings say, looked up, and tried once
more when the answer isn't there. Logs carry counts, never a word."""

from __future__ import annotations

import dataclasses
import re
import time
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime
from typing import Any, Final, Literal

import structlog

from evra.assistant.compose import NOT_HEARD, Turn, answer_text, answered_questions, long_date
from evra.llm.cancel import Cancel
from evra.llm.provider import ChatResult, LlmProvider
from evra.notes.validate import claim_numbers
from evra.store.chats import Chat, Message, Summary
from evra.web.gather import Source, WebSources
from evra.web.plan import WebPlan, plan_web

log = structlog.get_logger(__name__)

MOST: Final = 2  # searches for one answer
FROM_MEETINGS: Final = "(answered from the owner's meetings)"
AFTER_MEETINGS: Final = "(an answer that may repeat the owner's meetings)"
# In a continued chat's `private` words: the chat before used the meetings. No word can equal it
USED_MEETINGS: Final = "(meetings)"
CHOSE_IN_MEETINGS: Final = "(a choice made in My meetings)"
CHOSEN: Final = "choice"  # the `kind` of a question worded by code, not by the owner
_LETTERS = re.compile(r"[^\W\d_]+")
_IN_A_NAME = re.compile(r"(?<=[^\W\d_])['\u2019-](?=[^\W\d_])")  # O'Brien, and OBrien
_NUMBER = re.compile(r"\d+(?:[^\w\n]{1,2}\d+)*")  # with its separators: "4,15,000", "555 0199"
_TELLING: Final = 4  # so many digits in common make two numbers one, however they are grouped
# They begin sentences, so a capital does not make them names
_COMMON = frozenset(
    re.findall(
        r"\w+",
        "a about after all also an and are as at be been before both but by can did do does "
        "each for from had has have he her his how i if in is it its my no not nobody none "
        "nothing of on one or our she so some that the their them then there these they this "
        "those to two last next only catch was we were what "
        "when where which who why with would yes yet you your let look me something ",
    )
)


def _plain(text: str) -> str:
    """Without accents."""
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def _names(text: str) -> list[str]:
    return [w for form in (text, _IN_A_NAME.sub("", text)) for w in _LETTERS.findall(form)]


def _numbers(text: str) -> list[set[str]]:
    """Each number's groups of digits, and all its digits joined."""
    runs = [re.findall(r"\d+", run) for run in _NUMBER.findall(text)]
    return [{*groups, "".join(groups)} for groups in runs]


def _folded(texts: Iterable[str]) -> set[str]:
    """Casefolded: every word, and every number's forms."""
    plain = _plain("\n".join(texts))
    words = {word.casefold() for word in _names(plain)}
    return words.union(claim_numbers(plain), *_numbers(plain))


def names_and_numbers(text: str) -> set[str]:
    """Casefolded: every word with a capital or in a script without small letters, and every
    number's forms, those in words too ("forty thousand")."""
    plain = _plain(text)
    names = {word.casefold() for word in _names(plain) if not word.islower()}
    return (names - _COMMON).union(claim_numbers(plain), *_numbers(plain))


def _in_a_row(numbers: Iterable[str]) -> set[str]:
    """Every _TELLING digits in a row."""
    return {n[i : i + _TELLING] for n in numbers for i in range(len(n) - _TELLING + 1)}


def _gives_away(text: str, private: set[str], known: set[str]) -> bool:
    """Whether `text` holds one of the `private` words or numbers that is not `known`."""
    plain, secret = _plain(text), private - known
    if ({word.casefold() for word in _names(plain)} | claim_numbers(plain)) & secret:
        return True
    telling = _in_a_row(n for n in secret if n.isdigit())
    telling -= _in_a_row(n for n in known if n.isdigit())
    for forms in _numbers(plain):
        joined = max(forms, key=len)
        groups = forms - {joined}
        # two known numbers side by side are known ("41500 2027"); "41" and "500" are not 41,500
        side_by_side = groups and all(len(g) >= _TELLING and g in known for g in groups)
        if joined in known or side_by_side:
            continue
        new = forms - known
        if new & secret or _in_a_row(new) & telling:
            return True
    return False


def _used_meetings(messages: Sequence[Message], chat: Chat) -> bool:
    """Whether this chat, or one it was continued from, holds anything of the meetings."""
    carried = [
        chat.summaries[kind].text for kind in ("meetings", "private") if kind in chat.summaries
    ]
    return any(text.strip() for text in carried) or any(
        m.role != "user" and (m.mode == "meetings" or m.state == "removed") for m in messages
    )


def conversation(messages: Sequence[Message], chat: Chat) -> list[Turn]:
    """The chat as the writer of a search reads it: no My meetings answer is in it. Nor is the
    text of any answer after one, also in a chat continued from one that used them: it may put the
    meetings in words that code can't compare. Of one from the web, the sources' titles stay."""
    chosen, gone, told = _chosen(messages), False, _used_meetings((), chat)
    turns: list[Turn] = []
    for question, final in answered_questions(messages, -1):
        gone = gone or final.state == "removed"
        if final.mode == "meetings" or gone:
            answer, told = FROM_MEETINGS, True
        elif told:
            titles = [str(s.get("title", "")) for s in (final.answer or {}).get("sources") or []]
            answer = f"(answered from the web: {'; '.join(titles)})" if titles else AFTER_MEETINGS
        else:
            answer = answer_text(final).strip() or NOT_HEARD
        asked = CHOSE_IN_MEETINGS if question.text in chosen else question.text
        turns.append(Turn(asked, answer))
    return turns


def _from_meetings(messages: Sequence[Message], chat: Chat) -> set[str]:
    """Names and numbers My meetings gave in this chat, or in the one it was continued from. An
    answer after one that went with its meeting counts as its own: it may repeat it."""
    answers, gone = [], False
    for message in messages:
        if message.role != "user" and (message.mode == "meetings" or gone):
            # the words a talk said, and the points under them, also of an answer cut off
            answers += [message.text, answer_text(dataclasses.replace(message, state="answered"))]
        gone = gone or message.state == "removed"
    if gone:
        answers.append(chat.summaries["whole"].text)
    answers += _chosen(messages)
    told = names_and_numbers("\n".join([*answers, chat.summaries["meetings"].text]))
    return told | set(chat.summaries.get("private", Summary()).text.split())


def _chosen(messages: Sequence[Message]) -> set[str]:
    return {m.text for m in messages if m.role == "user" and m.kind == CHOSEN}


def _said(messages: Sequence[Message]) -> list[str]:
    """The owner's own words. Not a choice's, also when "Ask again" sent them as a question."""
    chosen = _chosen(messages)
    return [m.text for m in messages if m.role == "user" and m.text not in chosen]


def _in_the_open(messages: Sequence[Message]) -> set[str]:
    """What the owner said themself, and what the web sources shown were called."""
    titles = [
        str(source.get("title", ""))
        for m in messages
        for source in (m.answer or {}).get("sources") or []
    ]
    return _folded([*_said(messages), *titles])


def carried_private(messages: Sequence[Message], chat: Chat) -> str:
    """The words a chat continued from this one must keep off the web: its `private` summary."""
    words = _from_meetings(messages, chat) - _in_the_open(messages)
    if _used_meetings(messages, chat):
        words.add(USED_MEETINGS)
    return " ".join(sorted(words))


class Lookup:
    """`messages` are the chat's before the question."""

    def __init__(
        self,
        provider: LlmProvider,
        web: WebSources,
        *,
        model: str,
        chat: Chat,
        messages: Sequence[Message],
        question: str,
        now: datetime,
        cancel: Cancel,
        on_stage: Callable[[Literal["planning", "searching"], int | None], None],
    ) -> None:
        self._provider = provider
        self._web = web
        self._model = model
        self._question = question
        self._now = now
        self._cancel = cancel
        self._on_stage = on_stage
        self._turns = conversation(messages, chat)
        self._links = _said(messages)
        self._private = _from_meetings(messages, chat)
        self._open = _in_the_open(messages) | _folded([long_date(now.date())])
        if question not in _chosen(messages):
            self._open |= _folded([question])
        self._left = MOST
        self._spent_s = 0.0
        self.sources: tuple[Source, ...] = ()
        self.searches: list[dict[str, str]] = []  # those made: the tool, and what it was asked
        self.skipped: list[dict[str, str]] = []
        self.calls: list[ChatResult] = []
        self.in_full = ""  # the question, as the writer of the first search understood it
        self.tried = False  # something was looked up
        self.held_back = False  # a search was dropped for what it holds
        self.web_failed = False

    @property
    def may_search(self) -> bool:
        """Whether the writer of the answer may ask for another search."""
        return bool(self.sources) and self._can_search()

    def search(self) -> None:
        """Look the question up; again at once when the web was reached and had nothing. Raises
        as `plan_web` and `gather` do."""
        found = self._search()
        if found == 0 and not self.sources and self._can_search():
            self._search()

    def _can_search(self) -> bool:
        return self._left > 0 and self._spent_s < self._web.budget_s

    def shown(self) -> dict[str, Any]:
        """What is stored with the answer, for the page."""
        shown = {
            "sources": [s.view() for s in self.sources],
            "searches": self.searches,
            "skipped": self.skipped,
        }
        return {name: value for name, value in shown.items() if value}

    def _search(self) -> int:
        """One search: how many new sources it gave."""
        self._left -= 1
        self._on_stage("planning", None)
        plan, result = plan_web(
            self._provider,
            model=self._model,
            question=self._question,
            now=self._now,
            cancel=self._cancel,
            turns=self._turns,
            links=self._links,
            searched=[s["text"] for s in self.searches],
            found=[s.title for s in self.sources],
        )
        self.calls.append(result)
        self.in_full = self.in_full or " ".join(plan.question.split())
        plan = self._allowed(plan)
        if plan.empty:
            self._left = 0
            return 0
        self.tried = True
        self._on_stage("searching", plan.count)
        self.searches += _searches(plan)
        began = time.monotonic()
        gathered = self._web.gather(plan, self._cancel, spent_s=self._spent_s)
        self._spent_s += time.monotonic() - began
        self.skipped += [link for link in gathered.skipped_links if link not in self.skipped]
        have = {_same(s) for s in self.sources}
        new = [s for s in gathered.sources if _same(s) not in have]
        self._open |= _folded(s.title for s in new)  # a page's text holds too many words
        # after the ones the model has read, so that Ollama reuses its reading of them
        self.sources += tuple(
            dataclasses.replace(s, n=n) for n, s in enumerate(new, start=len(self.sources) + 1)
        )
        self.web_failed = not self.sources and gathered.web_down
        if gathered.all_failed:
            self._left = 0
        return len(new)

    def _allowed(self, plan: WebPlan) -> WebPlan:
        """The plan without the searches made already, and without any that holds a name or a
        number known only from the meetings."""
        made = {(s["tool"], s["text"].casefold()) for s in self.searches}
        again = ("rates", _rates(plan).casefold()) in made

        def ok(tool: str, text: str) -> bool:
            if _gives_away(text, self._private, self._open):
                self.held_back = True
                return False
            return (tool, text.casefold()) not in made

        kept = dataclasses.replace(
            plan,
            wikipedia=tuple(q for q in plan.wikipedia if ok("wikipedia", q)),
            news=plan.news if ok("news", plan.news) else "",
            weather_place=plan.weather_place if ok("weather", plan.weather_place) else "",
            # two currency codes name nobody
            rates=None if again else plan.rates,
            pages=plan.pages if not self.tried else (),  # they were read, or can't be
        )
        if self.held_back:
            log.info("web_search_held_back", kept=kept.count, of=plan.count)
        return kept


def _same(source: Source) -> tuple[str, str, str]:
    """Its text is cut to what the other sources leave, so only a news page's items go by it.
    All rates have one address, and all weather: their titles tell them apart."""
    return source.url, source.title, source.text if source.tool == "news" else ""


def _rates(plan: WebPlan) -> str:
    return " to ".join(plan.rates or ())


def _searches(plan: WebPlan) -> list[dict[str, str]]:
    made = [("wikipedia", query) for query in plan.wikipedia]
    made += [("news", plan.news), ("weather", plan.weather_place)]
    made += [("rates", _rates(plan))]
    return [{"tool": tool, "text": text} for tool, text in made if text]
