"""Document search's made-up test set (Phase 2, task 13): four documents and forty questions.
tools/bakeoff_documents.py builds the files from these with tools/document_files.py and asks the
questions. The meetings the combined questions lean on are the Assistant's made-up ones
(tools/assistant_specs.py). Every company, product and figure here is invented, so it is safe to
commit."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

CONTRACT = "Monitoring services agreement.pdf"
DECK = "Tallyfern product deck.pptx"
SPEC = "Payments API version two specification.docx"
HANDBOOK = "Team handbook.md"

# The agreement, one string a page. Paragraphs are split by a blank line.
CONTRACT_PAGES: tuple[str, ...] = (
    """Monitoring services agreement. Page 1: parties and definitions.

This agreement is made between the Customer, a software company, and the Provider, a supplier of
hosted monitoring services. It sets out what the Provider delivers, what the Customer pays, and
what each side owes the other if something goes wrong.

In this agreement, "Service" means the hosted monitoring platform described on page 2.
"Business day" means Monday to Friday, leaving out public holidays where the Customer has its
main office. "Customer data" means every metric, log line, trace and configuration that the
Customer sends to the Service or creates inside it. "Incident" means an unplanned interruption of
the Service or a loss of its quality.

The schedules to this agreement form part of it. Where a schedule and the main text disagree, the
main text wins.""",
    """Page 2: scope of the services.

The Provider supplies the Service for up to 120 monitored hosts. The Service collects metrics,
logs and traces, shows them on dashboards, and raises alerts when a rule the Customer wrote is
met. Each alert can be routed to a person or a rota.

The Provider gives onboarding help for the first six weeks, at no extra charge, limited to 20
hours of an engineer's time. After that, help beyond ordinary support is billed at the day rate
on page 4.

The Service does not include writing the Customer's alert rules, running the Customer's on-call
rota, or fixing faults in the Customer's own software. The Customer remains responsible for
deciding which alerts matter and who answers them.""",
    """Page 3: term and renewal.

This agreement starts on the date of the last signature and runs for an initial term of 24
months. At the end of the initial term it renews by itself for further periods of 12 months each,
unless either side says in writing that it does not wish to renew.

A notice not to renew must reach the other side at least 90 days before the current term ends. A
notice that arrives later takes effect at the end of the following renewal period.

The Customer may add hosts at any time during a term. Added hosts run until the end of the term
that is current when they are added, and are charged in proportion to the months that remain.""",
    """Page 4: fees.

The fee for up to 120 monitored hosts is 4,800 dollars a month. Each further block of 10 hosts
costs 350 dollars a month. The fee covers support during business days and the onboarding help
described on page 2.

Engineering work outside ordinary support is charged at 1,100 dollars a day, and is only carried
out after the Customer has approved an estimate in writing.

The Provider may change the fee once in each renewal period, with at least 120 days of written
notice. An increase may not be more than 6 percent over the fee of the period before. The fee
does not change during the initial term.""",
    """Page 5: invoicing and payment.

The Provider invoices the fee each quarter in advance. Charges for extra engineering days are
invoiced in the month after the work is done, with the approved estimate attached.

The Customer pays each undisputed invoice within 45 days of receiving it. If the Customer
disputes a charge, it says so in writing within 15 days and pays the rest on time.

Late payment of an undisputed amount carries interest at 1.5 percent a month, counted from the
day after it fell due. The Provider may suspend the Service only after an undisputed amount has
been overdue for 30 days and it has given a further 10 days of written warning.""",
    """Page 6: service levels.

The Provider aims for the Service to be available 99.9 percent of each calendar month. Planned
maintenance announced at least five business days ahead does not count against availability, up
to a limit of four hours a month.

For a severity one incident, where the Service is unusable or alerts are not being sent, the
Provider answers within 30 minutes at any hour and gives an update every hour until the Service
is restored. For a severity two incident, where part of the Service is degraded, it answers
within four business hours. Other requests are answered within two business days.

The Provider publishes a written report on each severity one incident within five business days.""",
    """Page 7: service credits.

If availability in a month falls below 99.9 percent, the Customer receives a credit of 10 percent
of that month's fee. Below 99.5 percent the credit is 25 percent of the month's fee. Below 98
percent the credit is 50 percent, and the Customer may also end the agreement under page 11.

The Customer asks for a credit within 60 days of the end of the month concerned. Credits are set
against the next invoice and are not paid out in cash, except when the agreement has ended and no
further invoice will be raised.

Service credits are the Customer's only money remedy for missed availability, but they do not
limit any claim for loss of data.""",
    """Page 8: data handling.

Customer data belongs to the Customer. The Provider uses it only to run the Service and to give
support, and never to train models or to sell anything to anyone.

Customer data is stored in the region the Customer chose when it signed up, and is not moved to
another region without written agreement. It is encrypted while stored and while being sent.

Metrics are kept for 13 months. Logs and traces are kept for 30 days unless the Customer pays for
a longer period. When the agreement ends, the Customer has 30 days to export its data, after
which the Provider deletes it from live systems, and from backups within a further 60 days, and
confirms the deletion in writing.""",
    """Page 9: security and breaches.

The Provider keeps an access log for every member of its staff who can read Customer data, and
reviews that access each quarter. Staff access requires two factors.

If the Provider learns of unauthorised access to Customer data, it tells the Customer within 24
hours, even if the facts are not yet complete. It follows with what it knows about the data
affected, the likely effect and the steps taken, and keeps the Customer informed until the matter
is closed.

The Customer may audit the Provider's security once in any 12 months, on 20 business days of
notice, at the Customer's own cost.""",
    """Page 10: limitation of liability.

Neither side is liable for loss of profit, loss of goodwill or any indirect loss.

Each side's total liability under this agreement is capped at the fees paid in the 12 months
before the event that gave rise to the claim. For a breach of the data handling or security terms
on pages 8 and 9, the cap is instead twice that amount.

Nothing in this agreement limits liability for death or personal injury caused by negligence, for
fraud, or for anything else that the law does not allow to be limited. The Customer's duty to pay
fees that are properly due is not subject to the cap.""",
    """Page 11: ending the agreement.

Either side may end this agreement for a material breach that the other has not put right within
30 days of being told about it in writing. Either side may end it at once if the other becomes
insolvent.

The Customer may also end it for convenience after the first 12 months, by giving 60 days of
written notice and paying an early ending charge equal to two months of the current fee.

The Customer may end it without any charge if availability falls below 98 percent in any month,
or below 99.5 percent in three months in a row. It gives that notice within 45 days of the last
of those months.""",
    """Page 12: general terms.

Notices under this agreement are sent in writing to the address each side gave when signing, and
take effect when received.

Neither side may transfer this agreement without the other's consent, which is not to be refused
without good reason. A change to this agreement is only valid when both sides sign it.

Neither side is responsible for a delay caused by events outside its reasonable control, but if
such a delay lasts more than 40 days the other side may end the agreement without charge.

The parties try to settle any dispute between their senior managers within 20 business days
before either of them starts court proceedings.""",
)

# The deck, one (title, body, speaker notes) a slide.
DECK_SLIDES: tuple[tuple[str, str, str], ...] = (
    (
        "Tallyfern: monitoring a small team can run",
        "Metrics, logs and traces in one place\nAlerts with an owner\nSet up in an afternoon",
        "Open by asking who was woken up last month, and whether the alert that woke them was"
        " worth it.",
    ),
    (
        "The problem",
        "Too many alerts, too few owners\nThree tools to look at during an incident\n"
        "Costs that grow faster than the team",
        "Most teams we interviewed muted at least one alert channel. In our survey of 60 teams,"
        " 7 in 10 alerts needed no action at all.",
    ),
    (
        "What Tallyfern does",
        "One agent on each host\nOne screen for an incident\nOne owner for each alert rule",
        "Keep this slide short. The detail is on the next three.",
    ),
    (
        "Alerts with owners",
        "Every alert rule has one named owner\nA rule with no owner cannot be switched on\n"
        "Unowned rules are listed every Monday",
        "This is the feature buyers remember. Say plainly that a rule without an owner is refused,"
        " not merely flagged.",
    ),
    (
        "Quiet hours and escalation",
        "Low severity alerts wait until the morning\nHigh severity alerts page at once\n"
        "An unanswered page escalates after 15 minutes",
        "If asked, the quiet hours are set for each team, and the default is 22:00 to 07:00.",
    ),
    (
        "The incident timeline",
        "Deploys, alerts and messages on one line\nExport as a draft postmortem",
        "The export writes a first draft only. People still have to say why it happened.",
    ),
    (
        "Integrations",
        "Chat tools, issue trackers and calendars\nA webhook for everything else\n"
        "A read-only public API",
        "There are 40 built-in integrations today. Do not promise one that is not on the list.",
    ),
    (
        "Performance",
        "Data visible within 10 seconds of being sent\nDashboards open in under 2 seconds",
        "These figures are from our own load tests with 500 hosts, not from a customer.",
    ),
    (
        "Security",
        "Single sign-on on every plan\nEncryption at rest and in transit\n"
        "Data region chosen by you",
        "Single sign-on is included on the smallest plan too; several competitors charge extra.",
    ),
    (
        "Pricing",
        "Team plan: 40 dollars a host a month\nGrowth plan: 32 dollars a host from 100 hosts\n"
        "Logs kept 30 days; longer costs extra",
        "Never discount the team plan. On the growth plan an account manager may offer up to 8"
        " percent for a two year commitment.",
    ),
    (
        "Free trial",
        "21 days, every feature, up to 10 hosts\nNo payment card needed",
        "A trial can be extended once, by two weeks, if the team has installed the agent.",
    ),
    (
        "Moving from your current tool",
        "Importer for dashboards and alert rules\nRun both side by side\nSwitch off when ready",
        "The importer brings over about 80 percent of rules as they are. The rest need a person"
        " to look at them.",
    ),
    (
        "Customers so far",
        "85 paying teams\nMedian team size: 14 engineers\nMost common: software and logistics",
        "Do not name a customer unless they are on the approved reference list.",
    ),
    (
        "Roadmap",
        "Spring: cost reports by team\nSummer: mobile app for on-call\nAutumn: anomaly detection",
        "Anomaly detection is the least certain of the three. Call it a research item if pressed.",
    ),
    (
        "Next steps",
        "Pick two services to monitor\nBook a 45 minute setup call\nReview after two weeks",
        "Close by booking the setup call before the meeting ends.",
    ),
)

# The specification, as tools/document_files.make_docx takes it.
SPEC_BLOCKS: tuple[tuple[str, str], ...] = (
    ("Title", "Payments API version two"),
    ("Heading 1", "Purpose"),
    (
        "Normal",
        "This document specifies version two of the payments API. It replaces the first version,"
        " which mixed authorisation and capture in one call and made retries unsafe.",
    ),
    (
        "Normal",
        "The schema described here is frozen. A change that would break a client needs a new"
        " version number; adding an optional field does not.",
    ),
    ("Heading 1", "Authentication"),
    (
        "Normal",
        "Every request carries a bearer token in the Authorization header. Tokens are issued for"
        " one service and expire after 15 minutes. A client asks for a new token before the old"
        " one expires rather than waiting for a refusal.",
    ),
    (
        "Normal",
        "Signing keys are rotated every 90 days. The previous key stays valid for 48 hours so"
        " that a rotation never interrupts payments.",
    ),
    ("Heading 1", "Requests"),
    ("Heading 2", "Idempotency"),
    (
        "Normal",
        "Every request that creates or moves money carries an Idempotency-Key header chosen by"
        " the client. The service remembers each key for 72 hours. A repeat of a request with the"
        " same key returns the first response and moves no money.",
    ),
    (
        "Normal",
        "Reusing a key with a different body is an error and is answered with status 409. Keys are"
        " scoped to the calling service, so two services may use the same key without clashing.",
    ),
    ("Heading 2", "Amounts and currencies"),
    (
        "Normal",
        "Amounts are integers in the smallest unit of the currency. Floating point numbers are"
        " refused. The currency is a three letter code and has no default.",
    ),
    ("Heading 2", "Payment states"),
    (
        "Normal",
        "A payment moves through created, authorised, captured and settled. It can also end as"
        " declined, cancelled or refunded. An authorisation that is not captured within 7 days is"
        " cancelled by the service and the hold on the funds is released.",
    ),
    (
        "Normal",
        "A refund may be partial. The sum of the refunds on a payment can never exceed the amount"
        " captured, and a refund can be requested for up to 180 days after capture.",
    ),
    ("Heading 1", "Limits"),
    (
        "TABLE",
        "Limit|Value\nRequests for each client|300 requests a minute\n"
        "Whole platform|1,500 requests a second\nRequest body|64 kilobytes",
    ),
    (
        "Normal",
        "A client over its limit receives status 429 with a Retry-After header. Clients back off"
        " and retry with the same idempotency key.",
    ),
    ("Heading 1", "Errors"),
    (
        "Normal",
        "Errors are returned as a JSON object with a stable code, a message for a developer and"
        " the request identifier. Clients decide what to do from the code and never from the"
        " message, which may change at any time.",
    ),
    (
        "Normal",
        "The codes are invalid_request, unauthorised, key_reused, rate_limited, declined and"
        " unavailable. Only rate_limited and unavailable are safe to retry without a person"
        " looking.",
    ),
    ("Heading 1", "Webhooks"),
    (
        "Normal",
        "The service tells clients about changes of state with webhooks. A delivery that is not"
        " answered with a 2xx status is retried with growing gaps for 24 hours, after which it is"
        " parked and listed in the dashboard. Each delivery is signed, and clients check the"
        " signature before they read the body.",
    ),
    (
        "Normal",
        "Deliveries may arrive more than once and out of order. A client records the event"
        " identifier and ignores one it has already handled.",
    ),
    ("Heading 1", "Rollout"),
    (
        "Normal",
        "Version two is released in three phases. First the internal billing service moves over,"
        " then ten percent of outside traffic, then the rest. Each phase runs for at least two"
        " weeks, and moves on only when the error rate stays below 0.1 percent.",
    ),
    (
        "Normal",
        "Version one keeps working for six months after the last phase and is then switched off."
        " Clients still using it are written to each month during that time.",
    ),
)

HANDBOOK_TEXT = """# Team handbook

This handbook says how the engineering team works. It is short on purpose. Where it says nothing,
use good sense and ask.

## Working hours

Core hours are 10:00 to 16:00, when everyone can be reached. Outside them, work when it suits
you. Wednesday has no planned meetings, so that people get one long stretch of quiet work.

## Time off

Everyone has 25 days of paid holiday a year, plus public holidays. Up to 5 unused days carry over
and must be taken by the end of March. Ask at least two weeks ahead for more than three days in a
row, and put it in the shared calendar once it is agreed.

If you are ill, tell your lead on the morning of the first day. No note is needed for an absence
of five days or fewer.

## On-call

On-call runs in weekly shifts that start on Monday at 10:00. There is always a primary and a
secondary. The primary acknowledges a page within 10 minutes; if nobody does, it goes to the
secondary, and after 20 minutes to the engineering lead.

A new joiner does at least one shadow shift before taking a primary shift, and is not put on the
rota in their first month.

Each on-call week is paid at 300 dollars, and a page answered between 22:00 and 07:00 earns a
late start the next day. Hand over on Monday with a short written note: what broke, what is still
fragile, and what you changed. If an alert woke you and nothing needed doing, raise it at the
Monday review so it can be fixed or removed.

## Incidents

Anyone may declare an incident. The first person to notice runs it until someone else takes over
and says so. Write what you see and what you do in the incident channel as you go.

A postmortem is written within five working days of any incident that customers noticed. It
blames no one. Each follow-up gets an owner and a date, and the list is checked every second week.

## Code review

Every change is read by one other person before it is merged; a change to payments is read by
two. Aim to give a first response within one working day. Keep a pull request under about 400
changed lines where you can, and split it when you cannot.

The author merges, not the reviewer. A comment marked "blocking" must be settled first; anything
else is the author's choice.

## Releases

We release on Tuesdays and Thursdays. Nothing is released on a Friday, or after 15:00 on any day,
unless it fixes an incident. There is a release freeze from 18 December to 2 January, during
which only incident fixes go out.

Every release can be rolled back, and the person releasing watches the dashboards for 30 minutes
afterwards.

## Spending

Buy what you need to do your work. Anything under 500 dollars needs no approval; keep the
receipt. From 500 dollars up, your lead approves it first. A new service that bills every month
needs approval whatever it costs, and a named owner who cancels it when it stops earning its
keep.

Each person has a learning budget of 1,200 dollars a year for books, courses and conferences.
What is not spent does not carry over.

## Hiring

Each role has a written scorecard before it is advertised. Candidates meet at most four people
over no more than two sessions, and hear back within three working days of each step. The panel
writes its views separately before talking, so that the loudest voice does not decide.
"""


@dataclass(frozen=True)
class Question:
    """A "document" question is answered by one passage of `document`, holding `answer` word for
    word. A "meetings" one needs the meetings (`meetings`, fixture keys, whose words hold
    `keywords`) and, when it combines them with a document, `document` and `answer` too. An
    "absent" one is close to a document's subject but answered nowhere: no passage should be
    kept. No document holds any of its `never` phrases."""

    key: str
    group: Literal["document", "meetings", "absent"]
    text: str
    document: str | None = None
    answer: str | None = None
    meetings: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    never: tuple[str, ...] = ()


def _doc(key: str, document: str, text: str, answer: str) -> Question:
    return Question(key, "document", text, document, answer)


def _met(
    key: str,
    text: str,
    meetings: tuple[str, ...],
    keywords: tuple[str, ...],
    document: str | None = None,
    answer: str | None = None,
) -> Question:
    return Question(key, "meetings", text, document, answer, meetings, keywords)


def _none(key: str, text: str, *never: str) -> Question:
    return Question(key, "absent", text, never=never)


QUESTIONS: tuple[Question, ...] = (
    _doc(
        "d01",
        CONTRACT,
        "How much notice do we have to give if we don't want the monitoring agreement to renew?",
        "at least 90 days before the current term ends",
    ),
    _doc(
        "d02",
        CONTRACT,
        "What is the monthly fee for the monitoring service?",
        "4,800 dollars a month",
    ),
    _doc(
        "d03",
        CONTRACT,
        "How long do we have to pay an invoice from the monitoring provider?",
        "within 45 days of receiving it",
    ),
    _doc(
        "d04",
        CONTRACT,
        "What is the provider's liability cap?",
        "capped at the fees paid in the 12 months",
    ),
    _doc(
        "d05",
        CONTRACT,
        "How quickly must the provider tell us about a data breach?",
        "within 24 hours",
    ),
    _doc(
        "d06",
        CONTRACT,
        "How long are logs and traces kept by the monitoring provider?",
        "kept for 30 days unless the Customer pays",
    ),
    _doc(
        "d07",
        CONTRACT,
        "How fast does the provider answer a severity one incident?",
        "within 30 minutes at any hour",
    ),
    _doc(
        "d08",
        CONTRACT,
        "What does it cost us to end the monitoring agreement early for convenience?",
        "two months of the current fee",
    ),
    _doc(
        "d09",
        DECK,
        "How much is the Tallyfern team plan for each host?",
        "40 dollars a host a month",
    ),
    _doc("d10", DECK, "How long is the Tallyfern free trial?", "21 days, every feature"),
    _doc(
        "d11",
        DECK,
        "When does an unanswered Tallyfern page escalate?",
        "escalates after 15 minutes",
    ),
    _doc(
        "d12",
        DECK,
        "How much of our alert rules can Tallyfern's importer bring over unchanged?",
        "about 80 percent of rules",
    ),
    _doc("d13", DECK, "How many teams pay for Tallyfern today?", "85 paying teams"),
    _doc(
        "d14",
        DECK,
        "What discount can be offered on the growth plan?",
        "up to 8 percent for a two year commitment",
    ),
    _doc(
        "d15",
        SPEC,
        "How long does the payments API remember an idempotency key?",
        "remembers each key for 72 hours",
    ),
    _doc(
        "d16",
        SPEC,
        "What happens to an authorisation that is never captured?",
        "not captured within 7 days is cancelled",
    ),
    _doc(
        "d17",
        SPEC,
        "What is the rate limit for each client of the payments API?",
        "300 requests a minute",
    ),
    _doc(
        "d18",
        SPEC,
        "How long do the payments API's access tokens last?",
        "expire after 15 minutes",
    ),
    _doc(
        "d19",
        SPEC,
        "For how long are failed webhook deliveries retried?",
        "retried with growing gaps for 24 hours",
    ),
    _doc(
        "d20",
        SPEC,
        "How long does version one of the payments API keep working after the rollout?",
        "six months after the last phase",
    ),
    _doc(
        "d21",
        HANDBOOK,
        "How many days of paid holiday does everyone get?",
        "25 days of paid holiday",
    ),
    _doc(
        "d22",
        HANDBOOK,
        "How soon must the on-call primary acknowledge a page?",
        "acknowledges a page within 10 minutes",
    ),
    _doc(
        "d23",
        HANDBOOK,
        "What is the yearly learning budget for each person?",
        "learning budget of 1,200 dollars a year",
    ),
    _doc("d24", HANDBOOK, "When is the release freeze?", "from 18 December to 2 January"),
    _doc(
        "d25",
        HANDBOOK,
        "How many people have to review a change to payments?",
        "a change to payments is read by two",
    ),
    _met(
        "c01",
        "We said we'd take the cheaper monitoring vendor if the quotes match. What monthly fee"
        " does the agreement set?",
        ("m4",),
        ("monitoring vendor",),
        CONTRACT,
        "4,800 dollars a month",
    ),
    _met(
        "c02",
        "Does the payments API peak we talked about fit inside the platform limit in the"
        " specification?",
        ("m2",),
        ("1,200|1200", "payments"),
        SPEC,
        "1,500 requests a second",
    ),
    _met(
        "c03",
        "Which day did we decide the December release goes out, and does it fall in the release"
        " freeze?",
        ("m6",),
        ("tuesday", "december"),
        HANDBOOK,
        "from 18 December to 2 January",
    ),
    _met(
        "c04",
        "How long did the outage last, and what credit does the monitoring agreement give when"
        " availability is below 99.5 percent?",
        ("m5",),
        ("47", "outage"),
        CONTRACT,
        "credit is 25 percent",
    ),
    _met(
        "c05",
        "Who is writing the on-call runbook, and how soon does the handbook say a page must be"
        " acknowledged?",
        ("m3",),
        ("runbook",),
        HANDBOOK,
        "acknowledges a page within 10 minutes",
    ),
    _met(
        "c06",
        "We decided every alert needs a named owner. Does the Tallyfern deck support that?",
        ("m5",),
        ("alert", "owner"),
        DECK,
        "Every alert rule has one named owner",
    ),
    _met(
        "c07",
        "Is the tooling budget we discussed enough for purchases that need no approval under the"
        " handbook?",
        ("m1", "m4"),
        ("tooling budget", "40"),
        HANDBOOK,
        "under 500 dollars needs no approval",
    ),
    _met(
        "c08",
        "What did I promise to send Priya about the year-end review?",
        ("m8",),
        ("self-review|self review",),
    ),
    _met(
        "c09",
        "How many pull requests were waiting for review when I spoke to Sam?",
        ("m6",),
        ("nine|9", "pull request"),
    ),
    _met(
        "c10",
        "How is the search indexer going to be launched?",
        ("m7",),
        ("indexer", "feature flag"),
    ),
    # Near misses: each on a document's own subject, in its words, and answered nowhere.
    _none(
        "x01",
        "What penalty does the monitoring provider pay if the onboarding help is delivered late?",
        "penalty",
        "late delivery",
    ),
    _none("x02", "How much is the Tallyfern enterprise plan for each host?", "enterprise"),
    _none(
        "x03",
        "What is the largest amount a single payment can be in the payments API?",
        "largest amount",
        "maximum amount",
        "per payment",
    ),
    _none(
        "x04",
        "How many weeks of parental leave does the team get?",
        "parental",
        "maternity",
        "paternity",
    ),
    _none(
        "x05",
        "What is the daily meal allowance when travelling for work?",
        "meal",
        "travel",
        "per diem",
    ),
)
