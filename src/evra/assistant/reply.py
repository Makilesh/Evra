"""One reply on the Assistant page (spec §5.1-§5.5, §5.9): old turns folded first when the budget
needs it (S20) and one step does it, then a General answer streamed (A16), or My meetings' plan
(stored, a starter's, a command's or A14's) and the answer its kind takes: the rows with no answer
call, points checked against the notes or lines code found first (A15), the prep brief (A13 v3),
or asking back, offering General and declining by code. A topic or a detail also searches every
Ready document (the passages take their share of the evidence first); a list, a catch-up, an
ask-back and General never do. A proposed action is only recorded in this step. Logs carry modes,
kinds, states, codes and counts, never a question, a name, a passage or an answer."""

from __future__ import annotations

import dataclasses
import sqlite3
from collections.abc import Callable, Iterable, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal

import structlog

from evra.assistant import answer_json
from evra.assistant.answer_json import Ask, Offer
from evra.assistant.commands import Preset, code_plan, parse_command, preset_plan
from evra.assistant.compose import (
    EVIDENCE_TOKENS,
    Turn,
    due_fold,
    fold,
    general_no_lookup_system,
    general_system,
    general_web_system,
    history_turns,
    newest_turns,
    summary_kind,
)
from evra.assistant.dates import DateRange
from evra.assistant.general import GeneralResult, Steer, answer_general, sounds_like_meetings
from evra.assistant.grounded import (
    PART_LINES_TOKENS,
    GroundedResult,
    answer_grounded,
    catch_up,
    fit_passages,
    line_evidence,
    note_evidence,
    part_evidence,
    passage_cost,
    with_passages,
)
from evra.assistant.lookup import Lookup
from evra.assistant.lookups import Scope, list_answer, list_promises, meetings_in, scope_of
from evra.assistant.plan import CheckedPlan, make_plan, meetings_system, plan_lists
from evra.config import LlmSettings
from evra.documents.search import DocumentSearch, Hit
from evra.llm.cancel import Cancel
from evra.llm.prompt_files import load_part
from evra.llm.provider import ChatResult, LlmCancelled, LlmError, LlmProvider
from evra.llm.schemas import PlanKind
from evra.notes.errors import NoteError
from evra.notes.job import failure_reason
from evra.notes.semantic import Embedder
from evra.store.chats import Chat, ChatMode, Message, MessageState, Summary, SummaryKind
from evra.store.people import Person, PersonStore
from evra.store.speakers import SpeakerStore
from evra.web.gather import WebSources

log = structlog.get_logger(__name__)

Stage = Literal["loading", "folding", "planning", "searching", "reading", "checking", "writing"]
AnswerKind = Literal[
    "list", "topic", "detail", "catchup", "general", "ask_back", "decline", "answer", "reminded"
]  # "general": My meetings' "This isn't in your meetings"; "answer": a General-mode answer;
# "reminded": what code says of the reminder it set, in either mode
ASK_PEOPLE = 6  # an ask-back `who` offers every label by name, at most this many
ASK_MEETINGS = 5  # an ask-back `which_meeting` offers the newest meetings in scope
_KINDS: dict[PlanKind, AnswerKind] = {  # research and draft are answered as topics in this step
    "list": "list", "topic": "topic", "research": "topic", "draft": "topic", "detail": "detail",
    "catchup": "catchup", "general": "general", "ask_back": "ask_back", "decline": "decline",
}  # fmt: skip
NOT_FOUND_ONLINE = "I searched the web, but couldn't find that."
_ASKS: dict[str, Ask] = {"who": "who", "when": "when", "which_meeting": "which_meeting"}


@dataclass(frozen=True)
class Request:
    mode: ChatMode
    text: str
    preset: Preset | None = None
    person_id: str | None = None
    steer: Steer | None = None
    plan: CheckedPlan | None = None  # a stored plan run again (a choice or a chip)
    sought: bool = False  # a talk's: looked for in the meetings even when the plan says elsewhere


@dataclass(frozen=True)
class Outcome:
    state: MessageState
    kind: AnswerKind
    text: str
    answer: dict[str, Any] | None
    coverage: dict[str, Any] | None
    action: dict[str, Any] | None
    reason: str | None
    meeting_ids: tuple[str, ...]
    model: str
    prompt_version: str
    tokens_in: int
    tokens_out: int
    cached_tokens: int
    seconds: float
    dropped: int


@dataclass(frozen=True)
class Deps:
    provider: LlmProvider
    connect: Callable[[], sqlite3.Connection]
    llm: LlmSettings
    embedder: Embedder | None
    now: Callable[[], datetime]
    web: WebSources | None = None  # General looks things up when set (Web answers is on)
    documents: DocumentSearch | None = None  # My meetings' topics and details search these too


@dataclass(frozen=True)
class _WebPlanCall:
    """What the web plan call (A22) cost, as `_outcome` sums it."""

    tokens_in: int
    tokens_out: int
    cached_tokens: int
    seconds: float
    prompt_version: str


_Call = CheckedPlan | GroundedResult | GeneralResult | _WebPlanCall  # each says what it cost


def run_reply(
    deps: Deps,
    chat: Chat,
    history: Sequence[Message],
    request: Request,
    *,
    on_stage: Callable[[Stage, int | None, AnswerKind | None], None],
    on_delta: Callable[[str, str], None],
    on_fold: Callable[[SummaryKind, str, int], object],
    cancel: Cancel,
) -> Outcome:
    """Answer `request` in `chat`, whose earlier messages are `history`. Reports each stage as it
    starts with its count and, once the plan has picked it, the answer's kind (`on_stage`;
    the window words "reading" by it), a General answer's pieces as they come (`on_delta`), and
    a new summary: which, its text and the position it runs to (`on_fold`). An LlmError or
    NoteError ends it "failed" with its reason's code; a stop ends it "stopped" with the stop's
    reason, a General answer keeping what it had written."""
    reply = _Reply(deps, request, on_stage=on_stage, cancel=cancel)
    outcome = reply.run(chat, history, on_delta=on_delta, on_fold=on_fold)
    log.info(
        "assistant_answered",
        mode=request.mode,
        kind=outcome.kind,
        state=outcome.state,
        reason=outcome.reason,
        actions=0 if outcome.action is None else 1,
        meetings=len(outcome.meeting_ids),
        dropped=outcome.dropped,
        seconds=round(outcome.seconds, 2),
    )
    return outcome


class _Reply:
    """One reply while it runs: what it reads with, the stages it reports and the calls it made
    (each counted once in the outcome)."""

    def __init__(
        self,
        deps: Deps,
        request: Request,
        *,
        on_stage: Callable[[Stage, int | None, AnswerKind | None], None],
        cancel: Cancel,
    ) -> None:
        self.deps = deps
        self.request = request
        self.on_stage: Callable[[Stage, int | None], None] = lambda stage, n: on_stage(
            stage, n, self.planned
        )
        self.cancel = cancel
        self.now = deps.now()
        self.kind: AnswerKind = "answer" if request.mode == "general" else "topic"  # till planned
        self.planned: AnswerKind | None = None  # the kind the plan picked, once it has
        self.calls: list[_Call] = []

    def run(
        self,
        chat: Chat,
        history: Sequence[Message],
        *,
        on_delta: Callable[[str, str], None],
        on_fold: Callable[[SummaryKind, str, int], object],
    ) -> Outcome:
        try:
            if self.request.mode == "general":
                kept = self._fold(chat, history, "general", on_fold)
                turns = newest_turns(history_turns(history, mode="general", after=kept.upto))
                names = self._names()
                looking = self._lookup(chat, history)
                return self._general(self.request.text, kept.text, turns, names, on_delta, looking)
            with closing(self.deps.connect()) as conn:
                return self._meetings(conn, chat, history, on_delta, on_fold)
        except (LlmError, NoteError) as exc:
            return self._ended(exc)

    def _fold(
        self,
        chat: Chat,
        history: Sequence[Message],
        mode: ChatMode,
        on_fold: Callable[[SummaryKind, str, int], object],
    ) -> Summary:
        """The summary an answer in `mode` reads, its oldest turns folded in first once it is
        past its budget (S20). One too far behind for a single fold is read as it is, with the
        newest turns that fit: the answer does not wait, and the service folds after it."""
        kind = summary_kind(mode)
        kept = chat.summaries[kind]
        due = due_fold(history, kind, kept)
        if due is None or due.more:
            return kept
        self.on_stage("folding", None)
        build = general_system if mode == "general" else meetings_system
        text = fold(
            self.deps.provider,
            model=self.deps.llm.model,
            system=build(today=self.now.date()),
            summary=kept.text,
            turns=due.turns,
            cancel=self.cancel,
        )
        if not text:  # nothing came back: nothing is lost
            return kept
        on_fold(kind, text, due.upto)
        return Summary(text, due.upto)

    def _names(self) -> list[str]:
        with closing(self.deps.connect()) as conn:
            return [p.name for p in PersonStore(conn).list_people()]

    def _lookup(self, chat: Chat, history: Sequence[Message]) -> Lookup | None:
        """What looks the question up, with Web answers on."""
        if self.deps.web is None:
            return None
        return Lookup(
            self.deps.provider,
            self.deps.web,
            model=self.deps.llm.model,
            chat=chat,
            messages=history,
            question=self.request.text,
            now=self.now,
            cancel=self.cancel,
            on_stage=self.on_stage,
        )

    def _general(
        self,
        question: str,
        summary: str,
        turns: Sequence[Turn],
        names: Sequence[str],
        on_delta: Callable[[str, str], None],
        looking: Lookup | None = None,
    ) -> Outcome:
        """General (A16), streamed, with "writing" at the first piece; "Ask My meetings instead"
        when the question sounds like the meetings (RULING 16). `looking` (General mode
        only, never My meetings) looks the question up first, and the answer is written from the
        sources (A23), after another search if it asks for one."""
        self.kind = self.planned = "answer"
        writing = False

        def delta(text: str, thinking: str) -> None:
            nonlocal writing
            if not writing:
                writing = True
                self.on_stage("writing", None)
            on_delta(text, thinking)

        def write() -> GeneralResult:
            day = self.now.date()
            if looking is None:
                system = general_system(today=day, summary=summary)
            elif looking.sources:
                system = general_web_system(today=day, summary=summary)
            else:
                system = general_no_lookup_system(
                    today=day, summary=summary, tried=looking.tried, held_back=looking.held_back
                )
            result = answer_general(
                self.deps.provider,
                model=self.deps.llm.model,
                system=system,
                turns=turns,
                question=question,
                now=self.now,
                on_delta=delta,
                cancel=self.cancel,
                steer=self.request.steer,
                sources=looking.sources if looking else (),
                web_on=looking is not None,
                may_search=looking is not None and looking.may_search,
                in_full=looking.in_full if looking else "",
            )
            self.calls.append(result)
            return result

        if looking is not None:
            self._search(looking)
        result = write()
        if result.asked and looking is not None and looking.may_search:
            self._search(looking)
            result = write()
        silent = result.state == "answered" and not result.text.strip()
        if looking is not None and looking.tried and silent:  # or it asked for a third search
            result = dataclasses.replace(result, text=NOT_FOUND_ONLINE)
            delta(NOT_FOUND_ONLINE, "")
        offer = {"offer": "meetings"} if sounds_like_meetings(question, names) else None
        reason = (self.cancel.reason or "stopped") if result.state == "stopped" else None
        reason = "cut_off" if result.cut else reason  # kept, with a line saying it was cut
        if (
            reason is None and looking is not None and looking.web_failed
        ):  # every lookup failed: answered from the model alone
            reason = "web_failed"
        shown = looking.shown() if looking is not None else {}
        answer = {**(offer or {}), **shown} or None
        return self._outcome(result.state, "answer", answer, text=result.text, reason=reason)

    def _search(self, looking: Lookup) -> None:
        """A stop or a provider error ends the reply in `run`, as the answer call's does."""
        made = len(looking.calls)
        try:
            looking.search()
        finally:
            self.calls += [_plan_call(call) for call in looking.calls[made:]]

    def _meetings(
        self,
        conn: sqlite3.Connection,
        chat: Chat,
        history: Sequence[Message],
        on_delta: Callable[[str, str], None],
        on_fold: Callable[[SummaryKind, str, int], object],
    ) -> Outcome:
        """The plan, from the request, a starter, a command or the plan call; then its answer."""
        people = PersonStore(conn).list_people()
        request = self.request
        plan = request.plan
        command = None
        if plan is None and request.preset is None:
            command = parse_command(conn, request.text, self.now)
        if command is not None and command.general is not None:  # General, this once
            whole = self._fold(chat, history, "general", on_fold)
            read = history_turns(history, mode="general", after=whole.upto)
            names = [p.name for p in people]
            return self._general(command.general, whole.text, newest_turns(read), names, on_delta)
        kept = self._fold(chat, history, "meetings", on_fold)
        system = meetings_system(today=self.now.date(), summary=kept.text)
        turns = newest_turns(history_turns(history, mode="meetings", after=kept.upto))
        if plan is None and request.preset is not None:
            if request.person_id is None and request.preset in ("catch_up", "open_from_last"):
                return self._ask_back(conn, _waiting_plan(request.preset), "who", people)
            plan = preset_plan(conn, request.preset, request.person_id, self.now)
        if command is not None:
            if command.ask_who:
                return self._ask_back(conn, _waiting_plan("catch_up"), "who", people)
            plan = command.plan
        if plan is None:
            self.on_stage("planning", None)
            rows = answer_json.last_rows(history)
            plan = make_plan(
                self.deps.provider,
                model=self.deps.llm.model,
                system=system,
                turns=turns,
                lists=dataclasses.replace(plan_lists(conn, rows), documents=self._document_names()),
                question=request.text,
                now=self.now,
                cancel=self.cancel,
            )
            self.calls.append(plan)
        self.kind = self.planned = _KINDS.get(plan.kind, "topic")
        outcome = self._by_kind(conn, plan, people, system, turns)
        if plan.action == "none":
            return outcome
        # proposed only: recorded for the card step 3 adds, and nothing changes
        action = {"action": plan.action, "rows": list(plan.row_refs)}
        return dataclasses.replace(outcome, action=action)

    def _document_names(self) -> tuple[str, ...]:
        """The Ready documents' names for the plan call; none when they can't be read."""
        docs = self.deps.documents
        if docs is None:
            return ()
        try:
            return tuple(docs.names())
        except Exception as e:  # never fails the answer: it is planned without them
            log.warning("document_names_failed", kind=type(e).__name__)
            return ()

    def _by_kind(
        self,
        conn: sqlite3.Connection,
        plan: CheckedPlan,
        people: Sequence[Person],
        system: str,
        turns: Sequence[Turn],
    ) -> Outcome:
        if plan.kind == "decline":
            reason = None if plan.decline == "none" else plan.decline
            return self._outcome("answered", "decline", None, reason=reason)
        if plan.kind == "general":
            if self.request.sought:
                detail = dataclasses.replace(plan, kind="detail")
                found = self._grounded(conn, detail, people, system, turns)
                if found.state != "not_found":
                    return found
            return self._outcome("answered", "general", {"offer": "general"})
        if plan.kind == "ask_back":  # one that says nothing more asks who
            ask = _ASKS.get(plan.ask, "who")
            asked = dataclasses.replace(plan, ask=ask)
            runs = dataclasses.replace(asked, kind=answer_json.after_ask(asked))  # RULING 18
            return self._ask_back(conn, runs, ask, people)
        if plan.kind == "catchup":
            return self._catch_up(conn, plan, people)
        if plan.date_words.strip() and plan.dates is None:  # never all dates (RULING 7)
            return self._ask_back(conn, plan, "when", people)
        if plan.kind == "list":
            return self._list(conn, plan)
        return self._grounded(conn, plan, people, system, turns)

    def _list(self, conn: sqlite3.Connection, plan: CheckedPlan) -> Outcome:
        """The rows themselves, with no answer call: answered, a count of 0 included."""
        today = self.now.date()
        lists = list_answer(conn, plan, today)
        meeting_ids = tuple(dict.fromkeys(m for a in lists for m in a.meeting_ids))
        overdue = any(a.what == "promises" and not a.overdue for a in lists) and (
            list_promises(conn, scope_of(plan), side=plan.side, overdue=True, today=today).count > 0
        )
        named = answer_json.named_people(meeting_ids, SpeakerStore(conn).people_by_meeting())
        chips = answer_json.chips(lists, any_overdue=overdue, named=named)
        answer = answer_json.lists_answer(lists, plan, chips)
        return self._outcome("answered", "list", answer, meeting_ids=meeting_ids)

    def _grounded(
        self,
        conn: sqlite3.Connection,
        plan: CheckedPlan,
        people: Sequence[Person],
        system: str,
        turns: Sequence[Turn],
    ) -> Outcome:
        """A topic from the notes, a detail from the lines, of the meetings in the plan's scope,
        with the passages that answer it from every Ready document (dates narrow the meetings
        only). The passages are found first and the meetings get what of EVIDENCE_TOKENS they
        leave: a detail's lines at most PART_LINES_TOKENS of it when no note reaches the topic
        bar, and a topic the notes miss as a whole is looked for by its parts. With no document
        Ready, no search: the evidence is the meetings' alone. Nothing covering it anywhere: not
        found, saying what was searched, with no answer call."""
        detail = plan.kind == "detail"
        scope = scope_of(plan)
        meetings = meetings_in(conn, scope)
        question = plan.standalone.strip() or self.request.text
        docs = self.deps.documents
        documents = 0 if docs is None else docs.ready()
        hits: list[Hit] = []
        if docs is not None and documents > 0:
            try:
                hits = fit_passages(docs.search(question, self.deps.embedder))
            except LlmCancelled:
                raise
            except Exception as e:  # never fails the answer: the meetings answer alone
                log.warning("document_search_failed", kind=type(e).__name__)
                documents = 0
        embedder = self.deps.embedder
        budget = EVIDENCE_TOKENS - passage_cost(hits)
        if detail:
            within = PART_LINES_TOKENS if hits else None
            evidence = line_evidence(conn, meetings, question, embedder, budget, within=within)
        else:
            evidence = note_evidence(conn, meetings, question, embedder, budget)
            if evidence is None and hits:
                # only meetings this reply's own plan call named are widened: they are a guess. A
                # stored plan's may be the owner's pick ("which meeting?"), and a date or a person
                # is the owner's word (with either the scope holds no meeting ids)
                guessed = self.request.plan is None and bool(scope.meeting_ids)
                wider = meetings_in(conn, Scope()) if guessed else None
                evidence = part_evidence(conn, meetings, question, embedder, budget, wider=wider)
        if documents > 0:
            evidence = with_passages(evidence, hits, searched=len(meetings), documents=documents)
        kind: AnswerKind = "detail" if detail else "topic"
        if evidence is None:
            source = "lines" if detail else "notes"
            searched = answer_json.coverage(
                searched=len(meetings),
                read=0,
                dates=scope.dates,
                source=source,
                documents=documents,
            )
            answer = answer_json.points_answer((), plan, (), offer="general")
            return self._outcome("not_found", kind, answer, coverage=searched)
        self.on_stage("reading", evidence.read)
        result = answer_grounded(
            self.deps.provider,
            model=self.deps.llm.model,
            system=system,
            turns=turns,
            evidence=evidence,
            question=question,
            now=self.now,
            people=[p.name for p in people],  # every label's name, whatever the scope
            cancel=self.cancel,
        )
        self.calls.append(result)
        self.on_stage("checking", len(result.points) + result.dropped)
        offer: Offer | None = "general" if result.state == "not_found" else None
        return self._points(conn, kind, plan, result, scope.dates, offer=offer, documents=documents)

    def _catch_up(
        self, conn: sqlite3.Connection, plan: CheckedPlan, people: Sequence[Person]
    ) -> Outcome:
        """The prep brief (A13 v3) on exactly one person; with none or several, ask who."""
        by_id = {p.id: p for p in people}
        person = by_id.get(plan.person_ids[0]) if len(plan.person_ids) == 1 else None
        if person is None:
            return self._ask_back(conn, plan, "who", people)
        self.on_stage("reading", None)
        result = catch_up(
            self.deps.provider,
            conn,
            model=self.deps.llm.model,
            person=person,
            llm=self.deps.llm,
            cancel=self.cancel,
        )
        self.calls.append(result)
        if result.prompt_version:  # a brief was written, and its points checked
            self.on_stage("checking", len(result.points) + result.dropped)
        return self._points(conn, "catchup", plan, result, None, offer=None)

    def _points(
        self,
        conn: sqlite3.Connection,
        kind: AnswerKind,
        plan: CheckedPlan,
        result: GroundedResult,
        dates: DateRange | None,
        *,
        offer: Offer | None,
        documents: int = 0,
    ) -> Outcome:
        """The checked points as the answer, with the line above it: the meetings searched and
        read, and the `documents` searched when any were."""
        meeting_ids = tuple(dict.fromkeys(m for p in result.points for m in p.meeting_ids))
        named: list[Person] = []
        if kind != "catchup":  # a catch-up never offers itself
            named = answer_json.named_people(meeting_ids, SpeakerStore(conn).people_by_meeting())
        answer = answer_json.points_answer(
            result.points, plan, answer_json.chips(named=named), offer=offer
        )
        searched = answer_json.coverage(
            searched=result.searched,
            read=result.read,
            dates=dates,
            source=result.source,
            documents=documents,
        )
        return self._outcome(
            result.state,
            kind,
            answer,
            coverage=searched,
            meeting_ids=meeting_ids,
            dropped=result.dropped,
        )

    def _ask_back(
        self, conn: sqlite3.Connection, plan: CheckedPlan, ask: Ask, people: Sequence[Person]
    ) -> Outcome:
        """One question back, its choices from code's lists. The plan is kept with them, so the
        owner's choice runs it with no plan call."""
        if ask == "who":
            choices = answer_json.person_choices(people[:ASK_PEOPLE])
        elif ask == "when":
            choices = answer_json.date_choices()
        else:
            choices = answer_json.meeting_choices(self._newest_in_scope(conn, plan))
        meeting_ids = tuple(str(c["meeting_id"]) for c in choices if c["kind"] == "meeting")
        answer = answer_json.ask_answer(ask, choices, plan)
        return self._outcome("answered", "ask_back", answer, meeting_ids=meeting_ids)

    def _newest_in_scope(self, conn: sqlite3.Connection, plan: CheckedPlan) -> list[dict[str, Any]]:
        """The newest meetings in the plan's scope; when its dates leave none (a weekday no
        meeting with that person was on), the newest without the dates."""
        scope = scope_of(plan)
        found = meetings_in(conn, scope)
        if not found and scope.dates is not None:
            found = meetings_in(conn, dataclasses.replace(scope, dates=None))
        return found[:ASK_MEETINGS]

    def _ended(self, exc: LlmError | NoteError) -> Outcome:
        """A stop ends the reply "stopped" with the stop's reason; any other failure "failed"
        with the code the window turns into a sentence."""
        if isinstance(exc, LlmCancelled):
            return self._outcome("stopped", self.kind, None, reason=exc.reason)
        return self._outcome("failed", self.kind, None, reason=failure_reason(exc))

    def _outcome(
        self,
        state: MessageState,
        kind: AnswerKind,
        answer: dict[str, Any] | None,
        *,
        text: str = "",
        coverage: dict[str, Any] | None = None,
        meeting_ids: tuple[str, ...] = (),
        reason: str | None = None,
        dropped: int = 0,
    ) -> Outcome:
        """The outcome, with every call this reply made counted once."""
        return Outcome(
            state=state,
            kind=kind,
            text=text,
            answer=answer,
            coverage=coverage,
            action=None,
            reason=reason,
            meeting_ids=meeting_ids,
            model=self.deps.llm.model,
            prompt_version=_versions(c.prompt_version for c in self.calls),
            tokens_in=sum(c.tokens_in for c in self.calls),
            tokens_out=sum(c.tokens_out for c in self.calls),
            cached_tokens=sum(c.cached_tokens for c in self.calls),
            seconds=sum(c.seconds for c in self.calls),
            dropped=dropped,
        )


def _plan_call(result: ChatResult) -> _WebPlanCall:
    return _WebPlanCall(
        tokens_in=result.tokens_in,
        tokens_out=result.tokens_out,
        cached_tokens=result.cached_tokens,
        seconds=result.seconds,
        prompt_version=load_part("a22_web_plan").version,
    )


def _versions(versions: Iterable[str]) -> str:
    """Every prompt the reply used, once each, in order: "a20-v1+a14-v5" and "a20-v1+a15-v1" make
    "a20-v1+a14-v5+a15-v1"."""
    return "+".join(dict.fromkeys(part for v in versions for part in v.split("+") if part))


def _waiting_plan(preset: Preset) -> CheckedPlan:
    """What a starter that needs a person, or /catchup with no one it can match, runs once the
    owner says who: a catch-up, or the list of what is still open (then with that person)."""
    if preset == "open_from_last":
        return code_plan("list", lookups=("promises", "open_questions"))
    return code_plan("catchup")
