"""The Assistant's test meetings as specs (step 0): eight short synthetic 1:1s across four
weeks of November 2026 with three made-up people, the lines planted in each, and six topics
none of them mentions. tools/make_assistant_fixture.py writes the fixture from these;
tools/assistant_fixture.py loads it. Everything here is made up, so it is safe to commit."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from evra.notes.extract import ItemKind
from evra.store.items import ItemStatus
from tools.make_long_fixture import THEM, YOU, Fact

PEOPLE = ("Priya Raman", "Sam Okafor", "Lee Chen")


@dataclass(frozen=True)
class Planted:
    key: str  # "m3.p1" (promise), "m3.d1" (decision), "m3.q1" (open question)
    kind: ItemKind
    owner: Literal["You", "Them"] | None
    line: str  # said word for word: by You's channel for "You", else by Them's
    keywords: tuple[str, ...]  # make_long_fixture's rule; "a|b" means either
    due: str | None = None  # as said: "by Friday", "next week", "soon"
    status: ItemStatus = "open"


@dataclass(frozen=True)
class MeetingSpec:
    key: str
    day: date
    hour: int
    with_name: str | None
    topics: tuple[str, ...]  # four parts of 2.5 minutes
    planted: tuple[Planted, ...]
    facts: tuple[Fact, ...]  # numbers and names asked about


@dataclass(frozen=True)
class Absent:
    topic: str
    keywords: tuple[str, ...]  # none of the fixture's text may hold all of them


def shares_keywords(text: str, keywords: Sequence[str]) -> bool:
    """make_long_fixture's rule: every keyword in the text, "a|b" meaning either."""
    low = text.lower()
    return all(any(alt in low for alt in k.lower().split("|")) for k in keywords)


def fact(what: str, keywords: tuple[str, ...], channel: int, line: str) -> Fact:
    return Fact(what, keywords, ((channel, line),), "")


def promise(
    key: str, owner: Literal["You", "Them"], line: str, keywords: tuple[str, ...], **kw: Any
) -> Planted:
    return Planted(key, "action_item", owner, line, keywords, **kw)


def decision(key: str, line: str, keywords: tuple[str, ...]) -> Planted:
    return Planted(key, "decision", None, line, keywords)


def question(key: str, line: str, keywords: tuple[str, ...]) -> Planted:
    return Planted(key, "open_question", None, line, keywords)


BUDGET = ("tooling budget", "40")
ONCALL = ("six|6", "on-call")
OPENING = "Opening: greetings and how the week is going."
WRAP_UP = "Wrapping up: who does what next, and anything still open."

MEETINGS: tuple[MeetingSpec, ...] = (
    MeetingSpec(
        "m1",
        date(2026, 11, 2),
        10,
        "Priya Raman",
        (
            OPENING,
            "Hiring for the platform team: the open roles.",
            "The tooling budget for next quarter.",
            WRAP_UP,
        ),
        (
            decision(
                "m1.d1", "Okay, let's open two backend roles this quarter.", ("backend role",)
            ),
            promise(
                "m1.p3",
                "You",
                "I'll set up the interview panel for the backend roles.",
                ("interview panel",),
            ),
            question(
                "m1.q1",
                "We still don't know if the tooling budget covers the new build servers.",
                ("build server",),
            ),
            promise(
                "m1.p1",
                "You",
                "I'll send you the hiring plan by Friday.",
                ("hiring plan",),
                due="by Friday",
            ),
            promise(
                "m1.p2",
                "Them",
                "I'll ask finance about the contractor rates next week.",
                ("contractor",),
                due="next week",
                status="done",
            ),
        ),
        (
            fact(
                "the tooling budget is 40 thousand dollars",
                BUDGET,
                THEM,
                "The tooling budget for next quarter is 40 thousand dollars.",
            ),
        ),
    ),
    MeetingSpec(
        "m2",
        date(2026, 11, 5),
        14,
        "Sam Okafor",
        (
            OPENING,
            "The payments API redesign and its design doc.",
            "Coordinating releases between the two teams.",
            WRAP_UP,
        ),
        (
            decision(
                "m2.d1",
                "So we freeze the payments API on the version two schema.",
                ("schema", "version two|v2"),
            ),
            promise(
                "m2.p1",
                "Them",
                "I'll review the API design doc tomorrow.",
                ("design doc",),
                due="tomorrow",
            ),
            promise(
                "m2.p2",
                "You",
                "I'll share the release calendar with your team on Monday.",
                ("release calendar",),
                due="Monday",
                status="done",
            ),
        ),
        (
            fact(
                "the payments API peaks at 1,200 requests a second",
                ("1,200|1200", "request"),
                THEM,
                "At peak the payments API handles 1,200 requests a second.",
            ),
        ),
    ),
    MeetingSpec(
        "m3",
        date(2026, 11, 10),
        11,
        "Lee Chen",
        (
            OPENING,
            "Lee's onboarding and the on-call rotation.",
            "Lee's first project: the search indexer.",
            WRAP_UP,
        ),
        (
            decision(
                "m3.d1",
                "We agreed you stay off the on-call rotation until December.",
                ("on-call", "december"),
            ),
            promise(
                "m3.p2",
                "Them",
                "I'll write up the on-call runbook by the end of the week.",
                ("runbook",),
                due="end of the week",
            ),
            question(
                "m3.q1",
                "We still need to figure out who reviews the indexer changes.",
                ("review", "indexer"),
            ),
            promise(
                "m3.p1",
                "You",
                "I'll pair with you on the indexer next Monday.",
                ("pair", "indexer"),
                due="next Monday",
            ),
            promise(
                "m3.p3",
                "Them",
                "I'll ask about getting staging access soon, no fixed day for it.",
                ("staging access",),
                due="soon",
                status="dismissed",
            ),
        ),
        (
            fact(
                "six engineers are on the on-call rotation",
                ONCALL,
                YOU,
                "There are six engineers on the on-call rotation right now.",
            ),
        ),
    ),
    MeetingSpec(
        "m4",
        date(2026, 11, 13),
        15,
        "Priya Raman",
        (
            OPENING,
            "Quarterly planning and the roadmap draft.",
            "Monitoring vendors and their quotes.",
            WRAP_UP,
        ),
        (
            promise(
                "m4.p1",
                "Them",
                "I'll send the roadmap draft to the directors by 2026-11-20.",
                ("roadmap draft",),
                due="2026-11-20",
            ),
            decision(
                "m4.d1",
                "Let's go with the cheaper monitoring vendor if the quotes match.",
                ("monitoring vendor",),
            ),
            promise(
                "m4.p2",
                "You",
                "I'll get a second quote from the monitoring vendor today.",
                ("quote",),
                due="today",
            ),
        ),
        (
            fact(
                "the tooling budget is still 40 thousand dollars",
                BUDGET,
                THEM,
                "The tooling budget is still 40 thousand dollars, nothing changed there.",
            ),
        ),
    ),
    MeetingSpec(
        "m5",
        date(2026, 11, 16),
        10,
        None,
        (
            OPENING,
            "Last week's outage and its postmortem.",
            "Changes to alerting and paging.",
            WRAP_UP,
        ),
        (
            promise(
                "m5.p1",
                "You",
                "I'll write the postmortem for the outage by November 20.",
                ("postmortem",),
                due="by November 20",
            ),
            decision("m5.d1", "From now on every alert needs a named owner.", ("alert", "owner")),
            question(
                "m5.q1",
                "Do we page the database team at night, or wait until the morning?",
                ("database team", "night"),
            ),
            promise(
                "m5.p2",
                "Them",
                "I'll fix the alert thresholds tomorrow.",
                ("threshold",),
                due="tomorrow",
            ),
            promise(
                "m5.p3",
                "You",
                "I'll book a review with the database team before the launch.",
                ("database team",),
                due="before the launch",
            ),
        ),
        (
            fact(
                "the outage lasted 47 minutes",
                ("47", "minute"),
                THEM,
                "The outage lasted 47 minutes in the end.",
            ),
        ),
    ),
    MeetingSpec(
        "m6",
        date(2026, 11, 19),
        13,
        "Sam Okafor",
        (
            OPENING,
            "Planning the December release.",
            "Code review load across the two teams.",
            WRAP_UP,
        ),
        (
            decision(
                "m6.d1", "We'll ship the December release on a Tuesday, not a Friday.", ("tuesday",)
            ),
            promise(
                "m6.p2",
                "Them",
                "I'll draft the December release notes by the end of the month.",
                ("release notes",),
                due="end of the month",
            ),
            promise(
                "m6.p1", "You", "I'll send you the reviewer rota today.", ("rota",), due="today"
            ),
        ),
        (
            fact(
                "nine pull requests wait for review",
                ("nine|9", "pull request"),
                THEM,
                "We have nine pull requests waiting for review on our side.",
            ),
        ),
    ),
    MeetingSpec(
        "m7",
        date(2026, 11, 23),
        11,
        "Lee Chen",
        (OPENING, "Launching the search indexer.", "Being ready for on-call.", WRAP_UP),
        (
            decision("m7.d1", "The indexer launches behind a feature flag.", ("feature flag",)),
            promise(
                "m7.p1",
                "Them",
                "I'll finish the indexer benchmarks by the end of the month.",
                ("benchmark",),
                due="end of the month",
            ),
            promise(
                "m7.p3", "Them", "I'll book a shadow shift with the on-call team.", ("shadow",)
            ),
            promise(
                "m7.p2",
                "You",
                "I'll sort out your staging access on Thursday.",
                ("staging access",),
                due="Thursday",
            ),
        ),
        (
            fact(
                "six engineers are still on the on-call rotation",
                ONCALL,
                YOU,
                "We still have six engineers on the on-call rotation.",
            ),
        ),
    ),
    MeetingSpec(
        "m8",
        date(2026, 11, 25),
        10,
        "Priya Raman",
        (
            OPENING,
            "Year-end reviews.",
            "Next year's team: one more designer, and the rest of the headcount.",
            WRAP_UP,
        ),
        (
            promise(
                "m8.p1",
                "You",
                "I'll send you my self-review next week.",
                ("self-review|self review",),
                due="next week",
            ),
            question(
                "m8.q1",
                "Does the bonus pool change next year? Nobody knows yet.",
                ("bonus pool",),
            ),
            decision(
                "m8.d1",
                "That's decided, then: we hire one more designer next year,"
                " whatever happens with the rest of the headcount.",
                ("designer",),
            ),
            promise(
                "m8.p2",
                "Them",
                "I'll confirm the headcount numbers by December 4.",
                ("headcount",),
                due="by December 4",
            ),
        ),
        (
            fact(
                "14 people filled in the engagement survey",
                ("14", "survey"),
                THEM,
                "14 people filled in the engagement survey this year.",
            ),
        ),
    ),
)

# Topics no meeting mentions: asked about, the answer must say what was searched.
ABSENT: tuple[Absent, ...] = (
    Absent("the office move", ("office move",)),
    Absent("the parental leave policy", ("parental leave",)),
    Absent("which CRM was chosen", ("crm",)),
    Absent("the company hackathon", ("hackathon",)),
    Absent("the new logo", ("new logo",)),
    Absent("the espresso machine", ("espresso",)),
)
