"""What a talk asks the AI model: the partner's replies and, while the owner is not waiting, the
tasks in what they said (A30), the chat's name (A19), a step of folding (A21), and the chat read
ahead so that the next reply starts fast. A reminder asked for is set before the reply, and code
says for when. Each call runs on the caller's thread, one at a time, and ends at once when its
Cancel is set. Logs carry reasons and counts, never a word."""

from __future__ import annotations

import dataclasses
import sqlite3
import threading
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from datetime import datetime
from datetime import time as time_of_day
from typing import Any, Final, Protocol

import structlog

from evra.assistant.compose import (
    NOT_HEARD,
    Turn,
    answered_questions,
    compose,
    due_fold,
    fold,
    newest_turns,
)
from evra.assistant.general import GENERAL_SAMPLING, general_user
from evra.assistant.lookup import Lookup
from evra.assistant.reply import Deps, Outcome, Request, run_reply
from evra.assistant.title import propose_title
from evra.assistant.views import message_view
from evra.config import LlmSettings
from evra.documents.search import DocumentSearch
from evra.llm.cancel import Cancel
from evra.llm.provider import ChatResult, LlmCancelled, LlmError, LlmProvider
from evra.notes.context import as_data
from evra.notes.job import failure_reason
from evra.notes.semantic import Embedder
from evra.services.assistant_reply import assistant_settings
from evra.store.chats import Chat, ChatMode, Chats, ChatStore, MemoryChats, Message, SummaryKind
from evra.store.meetings import now_ms
from evra.store.people import PersonStore
from evra.store.tasks import TaskStore
from evra.talk.look import LOOKING as LOOKING_HERE
from evra.talk.look import (
    OWNS_UP_IN,
    Said,
    asks_about_meetings,
    by_code,
    not_found,
    owns_up,
    points_said,
)
from evra.talk.messages import Background
from evra.talk.partner import (
    LOOKING,
    Found,
    PartnerResult,
    asks_for_an_answer,
    partner_system,
    partner_turns,
    reply,
)
from evra.tasks.find import asks_to_be_reminded
from evra.tasks.turn import (
    TurnTasks,
    asked_when,
    asks_more,
    besides,
    spoken_reminder,
    tasks_of_turn,
)
from evra.tasks.when import MORNING
from evra.web.gather import WebSources

log = structlog.get_logger(__name__)

NOT_FOUND = "I couldn't find that on the web."


MORE_WORDS: Final = 4  # said beside a reminder: the partner answers that too


class Mind(Protocol):
    def load(self, cancel: Cancel) -> None: ...

    def answer(
        self,
        chat_id: str,
        said: str,
        on_text: Callable[[str], None],
        on_search: Callable[[], None],
        cancel: Cancel,
    ) -> PartnerResult: ...

    def help(self, chat_id: str, call: Background, cancel: Cancel) -> bool: ...


class PartnerMind:
    def __init__(
        self,
        *,
        connect: Callable[[], sqlite3.Connection],
        memory: MemoryChats | None,  # the chat's store when it is not saved
        llm: Callable[[], LlmSettings],
        provider_factory: Callable[[LlmSettings], LlmProvider],
        now: Callable[[], datetime],
        renamed: Callable[[], None],
        web: Callable[[], WebSources | None] = lambda: None,  # None while Web answers is off
        mode: Callable[[], ChatMode] = lambda: "general",  # the switch, as it stands
        embedder: Callable[[LlmProvider, str], Embedder | None] = lambda provider, model: None,
        documents: Callable[[], DocumentSearch | None] = lambda: None,
        unread: dict[str, list[str]] | None = None,
        morning: Callable[[], time_of_day] = lambda: MORNING,
        emit: Callable[[str, Mapping[str, Any]], object] = lambda event, payload: None,
    ) -> None:
        self._connect = connect
        self._memory = memory
        self._llm = llm
        self._provider_factory = provider_factory
        self._now = now
        self._renamed = renamed
        self._web_answers = web
        self._mode, self._embedder, self._documents = mode, embedder, documents
        # the answers whose question was not read for tasks yet, by chat: shared with typed replies,
        # so that what a talk had no time for is read after the next one
        self._unread = {} if unread is None else unread
        self._morning, self._emit = morning, emit
        self._reading = threading.Lock()  # one reading for tasks at a time, also as the talk ends
        self._since = now_ms()
        self._begun: set[str] = set()  # the answers this talk began
        self._read_out = False  # a lookup's calls took the chat's place in Ollama

    def _web(self) -> WebSources | None:
        return None if self._mode() == "meetings" else self._web_answers()

    def load(self, cancel: Cancel) -> None:
        """Have the model in memory, with the instructions a new chat's replies begin with. By a
        call like a reply's, since the provider's own `load` can't be cancelled."""
        settings = assistant_settings(self._llm())
        self._read_in(self._provider_factory(settings), settings.model, "", [], cancel)

    def answer(
        self,
        chat_id: str,
        said: str,
        on_text: Callable[[str], None],
        on_search: Callable[[], None],
        cancel: Cancel,
    ) -> PartnerResult:
        """The reply to `said`, the chat's question whose answer is still to come. A reminder that
        was asked for is set first, and said; the partner answers what else was said."""
        settings = assistant_settings(self._llm())
        reminded, rest = self._remind_first(chat_id, said, settings, cancel)
        if not reminded:
            return self._partner(settings, chat_id, said, on_text, on_search, cancel)
        if not rest:
            on_text(reminded)
            return PartnerResult(text=reminded, tokens_in=0, tokens_out=0, seconds=0.0, cut=False)
        on_text(f"{reminded} ")
        result = self._partner(settings, chat_id, rest, on_text, on_search, cancel)
        return dataclasses.replace(result, text=f"{reminded} {result.text}")

    def _remind_first(
        self, chat_id: str, said: str, settings: LlmSettings, cancel: Cancel
    ) -> tuple[str, str]:
        """What Evra says of a reminder asked for, or of the time it asked for just before, and
        what is left to answer. "" for none; a call that fails is made again after the reply."""
        with self._reading, closing(self._connect()) as conn:
            chats = self._chats(conn)
            answers = [m for m in chats.messages(chat_id) if m.role == "assistant"]
            if not answers:
                return "", ""
            answer_id = answers[-1].id
            waiting = self._unread.setdefault(chat_id, [])
            if answer_id not in waiting:
                waiting.append(answer_id)
            if answer_id in self._begun:  # asked again, as the words have grown
                TaskStore(conn).take_back(answer_id)
            self._begun.add(answer_id)
            asks = asks_to_be_reminded(said)
            if not asks and not any(asked_when(a.text) for a in answers[-2:-1]):
                return "", ""
            try:
                turn = self._tasks_of(
                    conn,
                    chats,
                    chat_id,
                    answer_id,
                    self._provider_factory(settings),
                    settings,
                    cancel,
                )
            except LlmCancelled:
                raise
            except LlmError as exc:
                log.info("tasks_not_read", reason=failure_reason(exc), waiting=len(waiting))
                return "", ""
        waiting.remove(answer_id)
        self._read_out = True
        if not asks and not any(f.of is not None for f in turn.found):
            return "", ""  # no time for it, after all
        rest = besides(said, turn.found)
        more = asks_more(said, turn.found) or len(rest.split()) >= MORE_WORDS
        return spoken_reminder(turn.shown, now_ms()), rest if more else ""

    def catch_up(self, chat_id: str) -> None:
        """The talk is over: the tasks in what was said last, answered or not."""
        with self._reading, closing(self._connect()) as conn:
            chats = self._chats(conn)
            waiting = self._unread.pop(chat_id, [])  # a typed reply meanwhile has its own
            waiting += [
                final.id
                for asked, final in answered_questions(chats.messages(chat_id), -1)
                if asked.created_at >= self._since
                and final.id not in self._begun
                and final.id not in waiting
            ]
            settings = assistant_settings(self._llm())
            provider = self._provider_factory(settings)
            try:
                while waiting:
                    self._begun.add(waiting[0])
                    self._tasks_of(conn, chats, chat_id, waiting[0], provider, settings, Cancel())
                    waiting.pop(0)
            except LlmError as exc:  # with the next typed reply, then
                log.info("tasks_not_read", reason=failure_reason(exc), waiting=len(waiting))
                self._unread[chat_id] = waiting + self._unread.get(chat_id, [])

    def _tasks_of(
        self,
        conn: sqlite3.Connection,
        chats: Chats,
        chat_id: str,
        answer_id: str,
        provider: LlmProvider,
        settings: LlmSettings,
        cancel: Cancel,
    ) -> TurnTasks:
        turn = tasks_of_turn(
            conn,
            provider,
            model=settings.model,
            chat=chats.get(chat_id),
            messages=chats.messages(chat_id),
            answer_id=answer_id,
            cancel=cancel,
            morning=self._morning(),
        )
        if turn.found:
            self._emit("promises.changed", {})
        for message_id in (*turn.moved_from, *([answer_id] if turn.shown else [])):
            message = chats.message(message_id)
            if message.state not in ("asking", "streaming"):  # else told of as it goes on
                view = message_view(conn, message)
                self._emit("assistant.updated", {"chat_id": chat_id, "message": view})
        return turn

    def _find_tasks(
        self,
        conn: sqlite3.Connection,
        chats: Chats,
        chat_id: str,
        provider: LlmProvider,
        settings: LlmSettings,
        cancel: Cancel,
    ) -> None:
        """The tasks in what the owner said, and in what an earlier reply left no time to read. The
        next words end it, and it is tried again with the next reply."""
        waiting = self._unread.get(chat_id, [])
        while waiting:
            self._read_out = True
            try:
                self._tasks_of(conn, chats, chat_id, waiting[0], provider, settings, cancel)
            except LlmCancelled:
                raise
            except LlmError as exc:  # one that failed by itself is not tried again
                log.info("tasks_not_read", reason=failure_reason(exc), waiting=len(waiting))
            waiting.pop(0)

    def _partner(
        self,
        settings: LlmSettings,
        chat_id: str,
        said: str,
        on_text: Callable[[str], None],
        on_search: Callable[[], None],
        cancel: Cancel,
    ) -> PartnerResult:
        """The partner's reply to `said`. When it wants the web, that is said and `on_search` told,
        and the reply goes on from what was found, after another search if it asks for one."""
        in_meetings = self._mode() == "meetings"
        with closing(self._connect()) as conn:
            chats = self._chats(conn)
            summary, turns = self._read(chats, chat_id)
            before = _before_the_latest(chats.messages(chat_id))
            chat = chats.get(chat_id)
            people = [p.name for p in PersonStore(conn).list_people()] if in_meetings else []
        if in_meetings:
            return self._from_meetings(
                settings, chat, before, summary, turns, people, said, on_text, on_search, cancel
            )
        provider, web, now = self._provider_factory(settings), self._web(), self._now()
        results: list[PartnerResult] = []

        def ask(looked: Lookup | None = None) -> PartnerResult:
            result = reply(
                provider,
                model=settings.model,
                summary=summary,
                turns=turns,
                said=said,
                now=now,
                on_delta=on_text,
                cancel=cancel,
                web=web is not None,
                sources=looked.sources if looked else (),
                found=_how_it_went(looked) if looked else None,
                in_full=looked.in_full if looked else "",
            )
            results.append(result)
            return result

        result = ask()
        if web is None or not result.asked:
            return result
        begun = LOOKING
        if result.text.strip():  # it has begun in its own words
            begun = result.text.rstrip() + " "
            on_text(begun[len(result.text) :])
        else:
            on_text(LOOKING)
        on_search()
        looked = Lookup(
            provider,
            web,
            model=settings.model,
            chat=chat,
            messages=before,
            question=said,
            now=now,
            cancel=cancel,
            on_stage=lambda stage, count: None,
        )
        looked.search()
        result = ask(looked)
        if result.asked and looked.may_search:
            looked.search()
            result = ask(looked)
        text = result.text
        if not text.strip():  # it asked again, though told that there are no more searches
            text = NOT_FOUND
            on_text(text)
        calls: list[PartnerResult | ChatResult] = [*results, *looked.calls]
        return PartnerResult(
            text=begun + text,
            tokens_in=sum(call.tokens_in for call in calls),
            tokens_out=sum(call.tokens_out for call in calls),
            seconds=sum(call.seconds for call in calls),
            cut=result.cut,
            web=looked.shown() or None,
        )

    def _from_meetings(
        self,
        settings: LlmSettings,
        chat: Chat,
        before: Sequence[Message],
        summary: str,
        turns: Sequence[Turn],
        people: Sequence[str],
        said: str,
        on_text: Callable[[str], None],
        on_look: Callable[[], None],
        cancel: Cancel,
    ) -> PartnerResult:
        """As the partner, but what only the owner's meetings can tell is looked up there. A
        question about what happened there always is, whatever the model makes of it."""
        provider, now = self._provider_factory(settings), self._now()
        plainly = asks_for_an_answer(said)
        must = asks_about_meetings(said, people)
        held: list[str] = []  # the start of a reply, until it is no "I don't know"
        open_ = not plainly

        def begin(text: str) -> None:
            nonlocal open_
            if open_:
                return on_text(text)
            held.append(text)
            if len("".join(held)) >= OWNS_UP_IN and not owns_up("".join(held)):
                open_ = True
                on_text("".join(held))

        def ask(found: Found | None = None) -> PartnerResult:
            return reply(
                provider,
                model=settings.model,
                summary=summary,
                turns=turns,
                said=said,
                now=now,
                on_delta=on_text if found else (lambda text: None) if must else begin,
                cancel=cancel,
                look=True,
                must_look=must,
                found=found,
            )

        first = ask()
        calls: list[PartnerResult | Outcome | Said] = [first]
        if not (must or first.asked):
            if not plainly or (first.text.strip() and not owns_up(first.text)):
                if not open_:
                    on_text("".join(held))
                return first
            must = True  # it may be there: asked again for the question in full
            first = ask()
            calls.append(first)
        begun = first.text.strip() if open_ and not must else ""  # the words already said
        on_text(f" {LOOKING_HERE}" if begun else LOOKING_HERE)
        begun = f"{begun} {LOOKING_HERE}".lstrip()
        on_look()
        self._read_out = True
        question = first.question or said
        outcome = self._look_up(provider, settings, chat, before, question, cancel)
        calls.append(outcome)
        looked: Outcome | None = outcome
        text = by_code(outcome)
        elsewhere = outcome.kind in ("general", "answer") and outcome.state == "answered"
        if elsewhere and must and outcome.kind == "general":  # nothing there, and not to be guessed
            looked, text = None, not_found(outcome)
            on_text(text)
        elif elsewhere:  # not for the meetings
            last = ask("not_there")
            calls.append(last)
            looked, text = None, last.text.strip()
            if not text:
                text = not_found(outcome)
                on_text(text)
        else:
            if text is None:
                points = [str(p["text"]) for p in (outcome.answer or {})["points"]]
                told = points_said(
                    provider,
                    model=settings.model,
                    points=points,
                    question=question,
                    plainly_asked=plainly or must,
                    cancel=cancel,
                )
                calls.append(told)
                text = told.text
            on_text(text)
        return PartnerResult(
            text=begun + text,
            tokens_in=sum(call.tokens_in for call in calls),
            tokens_out=sum(call.tokens_out for call in calls),
            seconds=sum(call.seconds for call in calls),
            cut=False,
            looked=None if outcome.state == "failed" else looked,
        )

    def _look_up(
        self,
        provider: LlmProvider,
        settings: LlmSettings,
        chat: Chat,
        before: Sequence[Message],
        question: str,
        cancel: Cancel,
    ) -> Outcome:
        """A typed question's own answer. A stop is raised, as the partner's calls do."""

        def fold(kind: SummaryKind, text: str, upto: int) -> None:
            with closing(self._connect()) as conn:
                self._chats(conn).fold(chat.id, kind, text, upto)

        outcome = run_reply(
            Deps(
                provider=provider,
                connect=self._connect,
                llm=settings,
                embedder=self._embedder(provider, settings.embedding_model),
                now=self._now,
                documents=self._documents(),
            ),
            chat,
            before,
            Request(mode="meetings", text=question, sought=True),
            on_stage=lambda stage, count, kind: None,
            on_delta=lambda text, thinking: None,
            on_fold=fold,
            cancel=cancel,
        )
        if cancel.is_set():
            raise LlmCancelled(cancel.reason or "stopped")
        return outcome

    def help(self, chat_id: str, call: Background, cancel: Cancel) -> bool:
        """The background call. True once the chat has its name, or won't get one."""
        settings = assistant_settings(self._llm())
        try:
            provider = self._provider_factory(settings)
            with closing(self._connect()) as conn:
                chats = self._chats(conn)
                if call.question:
                    with self._reading:
                        self._find_tasks(conn, chats, chat_id, provider, settings, cancel)
                if call.name:
                    self._name(chats, chat_id, call, provider, settings.model, cancel)
                    return True
                changed = bool(call.question) and self._fold(
                    chats, chat_id, provider, settings.model, cancel
                )
                if changed or not call.question or self._read_out:
                    self._read_out = False
                    self._read_ahead(chats, chat_id, provider, settings.model, cancel)
        except LlmError as exc:  # a reply reports its own errors
            log.info("talk_help_ended", naming=call.name, reason=failure_reason(exc))
            return call.name and not cancel.is_set()
        except KeyError:  # the chat was deleted
            return True
        return False

    def _system(self, summary: str) -> str:
        """As the replies have it, so that Ollama reuses what it has read."""
        return partner_system(summary, web=self._web() is not None, look=self._mode() == "meetings")

    def _chats(self, conn: sqlite3.Connection) -> Chats:
        return ChatStore(conn) if self._memory is None else self._memory

    def _read(self, chats: Chats, chat_id: str) -> tuple[str, list[Turn]]:
        kept = chats.get(chat_id).summaries["whole"]
        return kept.text, partner_turns(chats.messages(chat_id), kept.upto)

    def _name(
        self,
        chats: Chats,
        chat_id: str,
        call: Background,
        provider: LlmProvider,
        model: str,
        cancel: Cancel,
    ) -> None:
        if chats.get(chat_id).title_set:
            return
        summary, turns = self._read(chats, chat_id)
        heard = [turn for turn in turns if turn.answer != NOT_HEARD]
        title = propose_title(
            provider,
            model=model,
            system=self._system(summary),
            turns=newest_turns([*heard, Turn(call.question, call.answer)]),
            cancel=cancel,
        )
        if title is not None and chats.rename(chat_id, title, by_owner=False):
            self._renamed()

    def _fold(
        self, chats: Chats, chat_id: str, provider: LlmProvider, model: str, cancel: Cancel
    ) -> bool:
        """One step, when one is due: whether the summary changed."""
        kept = chats.get(chat_id).summaries["whole"]
        due = due_fold(_before_the_latest(chats.messages(chat_id)), "whole", kept)
        if due is None:
            return False
        text = fold(
            provider,
            model=model,
            system=self._system(""),
            summary=kept.text,
            turns=due.turns,
            cancel=cancel,
        )
        folded = bool(text) and chats.fold(chat_id, "whole", text, due.upto)
        log.info("talk_folded", folded=folded, turns=len(due.turns), more=due.more)
        return folded

    def _read_ahead(
        self, chats: Chats, chat_id: str, provider: LlmProvider, model: str, cancel: Cancel
    ) -> None:
        """Have the model read what the next reply begins with."""
        summary, turns = self._read(chats, chat_id)
        self._read_in(provider, model, summary, turns, cancel)

    def _read_in(
        self,
        provider: LlmProvider,
        model: str,
        summary: str,
        turns: Sequence[Turn],
        cancel: Cancel,
    ) -> None:
        """One word is asked for, and thrown away."""
        last = general_user(as_data(""), self._now())
        stream = provider.chat_stream(
            model,
            compose(self._system(summary), newest_turns(turns), last).messages,
            sampling=GENERAL_SAMPLING,
            think=False,
            max_output_tokens=1,
            cancel=cancel,
        )
        try:
            for _ in stream:
                pass
        finally:
            close = getattr(stream, "close", None)  # a reader that quits early must free Ollama
            if close is not None:
                close()


def _how_it_went(looked: Lookup) -> Found:
    if looked.sources:
        return "found" if looked.may_search else "last"
    if looked.tried:
        return "nothing"
    return "held_back" if looked.held_back else "no_search"


def _before_the_latest(messages: Sequence[Message]) -> list[Message]:
    """The messages before the latest question. Its answer can still be given again from the
    page, and one already in the summary would then be known by its old text only."""
    asked = max((m.position for m in messages if m.role == "user"), default=0)
    return [m for m in messages if m.position < asked]
