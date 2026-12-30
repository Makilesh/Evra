"""What a talk asks the AI model: the partner's replies and, while the owner is not waiting, the
chat's name (A19), a step of folding (A21), and the chat read ahead so that the next reply starts
fast. Each call runs on the caller's thread, one at a time, and ends at once when its Cancel is
set. Logs carry reasons and counts, never a word."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Sequence
from contextlib import closing
from datetime import datetime
from typing import Protocol

import structlog

from evra.assistant.compose import NOT_HEARD, Turn, compose, due_fold, fold, newest_turns
from evra.assistant.general import GENERAL_SAMPLING, general_user
from evra.assistant.title import propose_title
from evra.config import LlmSettings
from evra.llm.cancel import Cancel
from evra.llm.provider import LlmError, LlmProvider
from evra.notes.context import as_data
from evra.notes.job import failure_reason
from evra.services.assistant_reply import assistant_settings
from evra.store.chats import Chats, ChatStore, MemoryChats, Message
from evra.talk.messages import Background
from evra.talk.partner import PartnerResult, partner_system, partner_turns, reply

log = structlog.get_logger(__name__)


class Mind(Protocol):
    def load(self, cancel: Cancel) -> None: ...

    def answer(
        self, chat_id: str, said: str, on_text: Callable[[str], None], cancel: Cancel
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
    ) -> None:
        self._connect = connect
        self._memory = memory
        self._llm = llm
        self._provider_factory = provider_factory
        self._now = now
        self._renamed = renamed

    def load(self, cancel: Cancel) -> None:
        """Have the model in memory, with the instructions a new chat's replies begin with. By a
        call like a reply's, since the provider's own `load` can't be cancelled."""
        settings = assistant_settings(self._llm())
        self._read_in(self._provider_factory(settings), settings.model, "", [], cancel)

    def answer(
        self, chat_id: str, said: str, on_text: Callable[[str], None], cancel: Cancel
    ) -> PartnerResult:
        """The partner's reply to `said`, the chat's question whose answer is still to come."""
        settings = assistant_settings(self._llm())
        with closing(self._connect()) as conn:
            summary, turns = self._read(self._chats(conn), chat_id)
        return reply(
            self._provider_factory(settings),
            model=settings.model,
            summary=summary,
            turns=turns,
            said=said,
            now=self._now(),
            on_delta=on_text,
            cancel=cancel,
        )

    def help(self, chat_id: str, call: Background, cancel: Cancel) -> bool:
        """The background call. True once the chat has its name, or won't get one."""
        settings = assistant_settings(self._llm())
        try:
            provider = self._provider_factory(settings)
            with closing(self._connect()) as conn:
                chats = self._chats(conn)
                if call.name:
                    self._name(chats, chat_id, call, provider, settings.model, cancel)
                    return True
                changed = bool(call.question) and self._fold(
                    chats, chat_id, provider, settings.model, cancel
                )
                if changed or not call.question:
                    self._read_ahead(chats, chat_id, provider, settings.model, cancel)
        except LlmError as exc:  # a reply reports its own errors
            log.info("talk_help_ended", naming=call.name, reason=failure_reason(exc))
            return call.name and not cancel.is_set()
        except KeyError:  # the chat was deleted
            return True
        return False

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
            system=partner_system(summary),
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
            system=partner_system(""),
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
            compose(partner_system(summary), newest_turns(turns), last).messages,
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


def _before_the_latest(messages: Sequence[Message]) -> list[Message]:
    """The messages before the latest question. Its answer can still be given again from the
    page, and one already in the summary would then be known by its old text only."""
    asked = max((m.position for m in messages if m.role == "user"), default=0)
    return [m for m in messages if m.position < asked]
