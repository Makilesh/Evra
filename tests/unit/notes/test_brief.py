"""The prep brief (A13, Plan C): one call over the notes of a person's recent 1:1s, each point
checked against the notes it cites as m:<n>."""

import json
from datetime import datetime

import pytest
import structlog

from evra.config import LlmSettings
from evra.llm.schemas import NoteBullet, PrepBrief
from evra.notes.brief import (
    BRIEF_MEETINGS,
    BriefResult,
    BriefSource,
    brief_settings,
    write_brief,
)
from evra.notes.brief_sources import _record_kinds, open_records_text, owed
from evra.notes.context import LOOKALIKE_GT, LOOKALIKE_LT
from evra.notes.errors import NoteTooLong
from evra.notes.extract import ALL_KINDS
from evra.notes.validate import CheckedBullet, Grounder
from evra.store.items import StoredItem
from tests.unit.notes.fakes import FakeProvider

LAST = datetime(2026, 11, 24, 10, 0).timestamp() * 1000
BEFORE = datetime(2026, 11, 17, 10, 0).timestamp() * 1000
SOURCES = [
    BriefSource(
        "m:1",
        "meeting-1",
        "Launch date and the designer",
        int(LAST),
        "- The launch moves to October 14.\n- You will send the designer proposal by Thursday.",
    ),
    BriefSource(
        "m:2",
        "meeting-2",
        "Budget <check>",
        int(BEFORE),
        "- Twelve thousand dollars are left for contractors this quarter.",
    ),
]
SETTINGS = LlmSettings(model="fake:1b")


def reply(*points: tuple[str, list[str]]) -> str:
    return json.dumps({"points": [{"text": t, "citations": c} for t, c in points]})


def test_brief_cites_meetings() -> None:
    provider = FakeProvider(
        [
            reply(
                ("The launch moves to October 14.", ["m:1"]),
                ("Twelve thousand dollars are left for contractors.", ["m:2"]),
                ("The designer costs 4,000 dollars.", ["m:1"]),  # no note says 4,000: dropped
            )
        ]
    )
    result = write_brief(
        provider,
        model="fake:1b",
        person="Priya",
        sources=SOURCES,
        settings=SETTINGS,
    )
    assert result.state == "written"
    assert result.points == (
        CheckedBullet("The launch moves to October 14.", ("m:1",)),
        CheckedBullet("Twelve thousand dollars are left for contractors.", ("m:2",)),
    )
    assert result.sources == tuple(SOURCES)
    assert (result.model, result.prompt_version) == ("fake:1b", "a13-v3")  # no A0: not one meeting
    # what the catch-up answer reports: the points the check removed and the call's counts
    assert (result.dropped, result.tokens_in, result.tokens_out, result.cached_tokens) == (
        1,
        100,
        50,
        0,
    )
    [call] = provider.calls
    system, user = call
    assert (system.role, user.role) == ("system", "user")
    # each meeting's note is a <notes> block headed [m:k] {title} · {date}, its text made inert
    assert (
        "<notes>\n[m:1] Launch date and the designer · 2026-11-24\n"
        "- The launch moves to October 14.\n- You will send the designer proposal by Thursday.\n"
        "</notes>"
    ) in system.content
    assert f"[m:2] Budget {LOOKALIKE_LT}check{LOOKALIKE_GT} · 2026-11-17" in system.content
    assert system.content.index("[m:1]") < system.content.index("[m:2]")  # newest first
    assert user.content.startswith(
        "Prepare the owner for their next 1:1 with Priya, from the notes of their recent 1:1s"
    )
    # the promises it raises are the notes' own records: rule 4 points there, with no list
    assert "Open promises still on the owner's list" not in user.content
    assert (
        '4. In the notes, a line led by "You:" is a promise the owner still owes, and one led by'
        ' "Them:" a promise Priya still owes.'
    ) in user.content
    assert json.dumps(PrepBrief.model_json_schema(), separators=(",", ":")) in user.content


def test_a_point_may_name_the_person() -> None:
    """RC3: a note written before the owner said who the 1:1 was with says "Them"; a point that
    names the person still passes, as the note's own check lets it."""
    notes = [BriefSource("m:1", "m", "Weekly 1:1", int(LAST), "- Them: ask about the API limits.")]
    provider = FakeProvider([reply(("Priya will ask about the API limits.", ["m:1"]))])
    result = write_brief(
        provider,
        model="fake:1b",
        person="Priya Shah",
        sources=notes,
        settings=SETTINGS,
    )
    assert [p.text for p in result.points] == ["Priya will ask about the API limits."]


def test_a_point_that_shortens_a_month_its_notes_spell_out_is_kept() -> None:
    """RC19: the point the window's brief lost every time, for "Oct 14" where its notes say
    "October 14"."""
    notes = [
        BriefSource(
            "m:1", "meeting-1", "Atlas status", int(LAST), "- Them: Request a laptop refresh budget"
        ),
        BriefSource(
            "m:2",
            "meeting-2",
            "Search migration",
            int(BEFORE),
            "- Them: Tell marketing about the October 14 launch date (due today)\n"
            "- Them: Ask Priya directly about the API limits (due tomorrow)\n"
            "- Them: Check the travel policy for the November conference (due next week)",
        ),
    ]
    text = (
        "Action items for Morgan: Request laptop refresh budget, tell marketing about Oct 14"
        " launch, ask Priya about API limits, and check travel policy for November conference."
    )
    provider = FakeProvider([reply((text, ["m:1", "m:2"]))])
    result = write_brief(
        provider,
        model="fake:1b",
        person="Morgan Hale",
        sources=notes,
        settings=SETTINGS,
    )
    assert (result.state, result.points) == ("written", (CheckedBullet(text, ("m:1", "m:2")),))


OWED = [
    BriefSource(
        "m:1",
        "meeting-1",
        "Atlas status",
        int(LAST),
        "- The Atlas beta slipped a week.\n"
        "- Them: Request a budget for a laptop refresh\n"
        "- You: Send the IT permissions request (due today)",
    )
]


def _owed(*points: str) -> BriefResult:
    provider = FakeProvider([reply(*((p, ["m:1"]) for p in points))])
    return write_brief(
        provider, model="fake:1b", person="Morgan Hale", sources=OWED, settings=SETTINGS
    )


def test_a_point_that_swaps_who_owes_a_task_is_dropped() -> None:
    """The word check passes "You: request the laptop budget" against "Them: Request a budget for
    a laptop refresh", since the words match. A point led by one side whose words fit the other
    side's task better than any of its own names the wrong person, and is dropped; led by the
    person's name, a word of it or "Them", the same task is theirs."""
    theirs = [
        "Morgan Hale: request a budget for a laptop refresh",
        "Morgan: request a budget for a laptop refresh",
        "Hale: request a budget for a laptop refresh",
        "Them: request a budget for a laptop refresh",
    ]
    with structlog.testing.capture_logs() as logs:
        result = _owed("You: request the laptop budget", *theirs)
    assert [p.text for p in result.points] == theirs
    assert [e["event"] for e in logs] == ["brief_written"]
    assert (logs[0]["dropped"], logs[0]["reasons"]) == (1, {"owner_swapped": 1})
    dumped = json.dumps(logs).lower()
    assert "morgan" not in dumped and "laptop" not in dumped


def test_the_owners_task_led_by_the_person_is_dropped() -> None:
    mine = "You: send the IT permissions request (due today)"
    result = _owed(mine, "Morgan Hale: send the IT permissions request")
    assert [p.text for p in result.points] == [mine]
    assert (_owed("Morgan: send the IT permissions request").state, result.state) == (
        "unchecked",
        "written",
    )


def test_a_point_with_no_owner_lead_is_not_owner_checked() -> None:
    points = [
        "Request a budget for a laptop refresh",
        "What changed: the laptop budget request is new",
        "Open question: who sends the IT permissions request?",
    ]
    assert [p.text for p in _owed(*points).points] == points


def test_a_point_that_fits_both_sides_as_well_is_kept() -> None:
    """The check drops only a clear swap: "review the launch deck" shares two words with the
    owner's task and two with theirs."""
    notes = [
        BriefSource(
            "m:1",
            "m",
            "Weekly 1:1",
            int(LAST),
            "- You: Review the launch plan\n- Them: Share the launch deck",
        )
    ]
    point = "You: review the launch deck"
    provider = FakeProvider([reply((point, ["m:1"]))])
    result = write_brief(
        provider, model="fake:1b", person="Morgan Hale", sources=notes, settings=SETTINGS
    )
    assert [p.text for p in result.points] == [point]


def _alone(point: str, note: str, person: str = "Morgan Hale") -> list[str]:
    """The points kept of a brief whose model wrote only `point`, citing the one `note`."""
    notes = [BriefSource("m:1", "m", "Weekly 1:1", int(LAST), note)]
    provider = FakeProvider([reply((point, ["m:1"]))])
    result = write_brief(provider, model="fake:1b", person=person, sources=notes, settings=SETTINGS)
    return [p.text for p in result.points]


def test_a_point_that_only_touches_the_other_sides_task_is_kept() -> None:
    """Review (2026-11-30): only a clear swap is dropped. A due date written inline, a phrase
    added, or a point led by the person that is not a task may share a word or two more with the
    other side's task than with its own; the point is still right."""
    kept = [
        (
            "You: send the draft by Friday",
            "- You: Send the draft (due by Friday)\n- Them: Send feedback on the draft by Friday",
        ),
        (
            "You: share the Q3 roadmap with the team",
            "- You: Share the Q3 roadmap\n"
            "- Them: Review the Q3 roadmap and share feedback with the team",
        ),
        (
            "Morgan Hale: will come back with the vendor shortlist",
            "- Morgan will come back with the vendor shortlist next week\n"
            "- You: Review the vendor shortlist",
        ),
        (
            "Morgan: now leads the Atlas launch",
            "- Morgan now leads the Atlas launch\n- You: Send the Atlas launch plan to Morgan",
        ),
    ]
    for point, note in kept:
        assert _alone(point, note) == [point]


def test_a_swapped_lead_is_read_after_a_list_marker_in_bold_or_in_a_long_name() -> None:
    note = OWED[0].note_text
    for point in (
        "- You: request the laptop budget",
        "**You**: request the laptop budget",
        "**You:** request the laptop budget",
        "1. You: request the laptop budget",
    ):
        assert _alone(point, note) == [], point
    named = "Anna Maria de la Cruz: send the IT permissions request"
    assert _alone(named, note, person="Anna Maria de la Cruz") == []
    assert _alone(
        "Anna Maria de la Cruz: request a budget for a laptop refresh",
        note,
        person="Anna Maria de la Cruz",
    )


def test_a_brief_with_no_point_kept_is_unchecked() -> None:
    provider = FakeProvider([reply(("Marcus approved a 9,000 dollar budget.", ["m:1", "u:3"]))])
    result = write_brief(
        provider, model="fake:1b", person="Priya", sources=SOURCES, settings=SETTINGS
    )
    assert (result.state, result.points) == ("unchecked", ())


def test_a_repaired_brief_says_so_in_its_version() -> None:
    provider = FakeProvider(["not json", reply(("The launch moves to October 14.", ["m:1"]))])
    result = write_brief(
        provider, model="fake:1b", person="Priya", sources=SOURCES, settings=SETTINGS
    )
    assert (result.state, result.prompt_version) == ("written", "a13-v3+a9-v1")


def test_a_prompt_ollama_cut_is_too_long() -> None:
    room = SETTINGS.num_ctx - SETTINGS.max_output_tokens
    provider = FakeProvider([reply(("The launch moves to October 14.", ["m:1"]))], tokens_in=room)
    with pytest.raises(NoteTooLong):
        write_brief(
            provider,
            model="fake:1b",
            person="Priya",
            sources=SOURCES,
            settings=SETTINGS,
        )


def test_the_brief_logs_counts_never_names_or_text() -> None:
    provider = FakeProvider([reply(("The launch moves to October 14.", ["m:1"]))])
    with structlog.testing.capture_logs() as logs:
        write_brief(
            provider,
            model="fake:1b",
            person="Priya",
            sources=SOURCES,
            settings=SETTINGS,
        )
    assert [e["event"] for e in logs] == ["brief_written"]
    assert logs[0]["kept"] == 1 and logs[0]["meetings"] == 2
    dumped = json.dumps(logs).lower()
    assert "priya" not in dumped and "launch" not in dumped and "marketing" not in dumped


def test_the_brief_reads_three_meetings_with_a_short_reply_and_wait() -> None:
    llm = LlmSettings(model="fake:1b", timeout_s=600, ask_timeout_s=180, max_output_tokens=4096)
    settings = brief_settings(llm)
    assert BRIEF_MEETINGS == 3
    assert (settings.max_output_tokens, settings.timeout_s) == (1024, 180)
    # the model, its context size and its keep-alive stay the note's: Ollama never reloads it
    assert (settings.model, settings.num_ctx, settings.keep_alive) == ("fake:1b", 32768, "30s")
    thinking = brief_settings(llm.model_copy(update={"think": True}))
    assert thinking.max_output_tokens == 4096  # thinking needs the note's room


def test_a_task_is_led_once_by_who_owes_it_and_says_its_due_date_once() -> None:
    """A note's open task as the brief reads it (A13 v3's only source of promises)."""
    assert owed("Send the quote", "You", "by Friday") == "You: Send the quote (due by Friday)"
    assert owed("Them: tell marketing", "Them", None) == "Them: tell marketing"
    assert owed("you : book the room by Monday", "You", "by Monday") == (
        "You: book the room by Monday"
    )
    assert owed("Share the deck", None, "soon") == "Share the deck (due soon)"  # no one took it


def test_a_note_from_a_removed_template_lists_its_records_in_the_kinds_own_order() -> None:
    """A note keeps its template's id; a template removed since gives no section order, so its
    records are read in the kinds' own order (tasks, decisions, questions)."""
    assert _record_kinds("a-template-since-removed") == list(ALL_KINDS)
    items = [
        StoredItem("q", "open_question", "Can the limit go to 500?", None, None, ("u",), "open"),
        StoredItem("d", "decision", "Hire two contractors.", None, None, ("u",), "open"),
        StoredItem("t", "action_item", "Send the quote", "You", "Friday", ("u",), "open"),
    ]
    assert open_records_text(items, "a-template-since-removed").splitlines() == [
        "- You: Send the quote (due Friday)",
        "- Decision: Hire two contractors.",
        "- Open question: Can the limit go to 500?",
    ]


def test_grounder_without_nearby() -> None:
    """Lines of one call sit next to each other, so a name said a line away is cited from there;
    a brief's sources are meetings, not lines, and its check turns that off (nearby=0). The
    brief's m:<n> pass as aliases, in the list or in brackets in the text, and stay m:<n> (a
    note's n:<k> is read as the owner's notes)."""
    lines = {"a": "We should ship the export.", "b": "Marcus agreed."}
    point = NoteBullet(text="Marcus will ship the export.", citations=["u:1"])
    near = Grounder(aliases={"u:1": "a", "u:2": "b"}, utterance_text=lines)
    assert near.check(point) == (CheckedBullet("Marcus will ship the export.", ("a", "b")), "")
    alone = Grounder(aliases={"u:1": "a", "u:2": "b"}, utterance_text=lines, nearby=0)
    assert alone.check(point) == (None, "name_not_cited")

    notes = {"m:1": "- The export ships on Friday.", "m:2": "- Marcus owns the export."}
    named = NoteBullet(text="Marcus ships the export on Friday.", citations=["m:1"])
    # with the rule on, m:2 would count as the line after m:1
    lined_up = Grounder(aliases={k: k for k in notes}, utterance_text=notes).check(named)
    assert lined_up == (CheckedBullet("Marcus ships the export on Friday.", ("m:1", "m:2")), "")
    brief = Grounder(aliases={k: k for k in notes}, utterance_text=notes, nearby=0)
    assert brief.check(named) == (None, "name_not_cited")
    inline = NoteBullet(text="The export ships on Friday [m:1].", citations=["m:1"])
    assert brief.check(inline) == (CheckedBullet("The export ships on Friday.", ("m:1",)), "")
    label = NoteBullet(text="The export ships on Friday.", citations=["n:1"])
    assert brief.check(label) == (None, "no_valid_citation")  # the owner's notes, not given here
