"""A citation the model writes in the text is moved out of it, in square brackets or round ones:
the catch-up's points read "Sam Okafor: Review the error codes (m:2)" in the window (Task 14)."""

from evra.llm.schemas import NoteBullet
from evra.notes.validate import Grounder

NOTES = {
    "m:1": "Sam Okafor: Draft the December release notes (due by the end of the month)",
    "m:2": "Sam Okafor: Review the error codes",
}


def test_round_bracket_citations_are_moved_out_of_the_text() -> None:
    grounder = Grounder(aliases={a: a for a in NOTES}, utterance_text=NOTES, nearby=0)
    bullets = [
        NoteBullet(text="Sam Okafor: Review the error codes (m:2)", citations=["m:2"]),
        NoteBullet(text="Sam Okafor: Draft the December release notes (m:1).", citations=["m:1"]),
        NoteBullet(text="Review the error codes (m:1, m:2)", citations=["m:2"]),
    ]
    checked = [c for c, _ in grounder.check_all(bullets)]
    assert [(c.text, c.citations) if c else None for c in checked] == [
        ("Sam Okafor: Review the error codes", ("m:2",)),
        ("Sam Okafor: Draft the December release notes.", ("m:1",)),
        ("Review the error codes", ("m:2", "m:1")),
    ]
    # words in round brackets that are not citations stay
    [(kept, _)] = grounder.check_all(
        [NoteBullet(text="Review the error codes (the codes)", citations=["m:2"])]
    )
    assert kept is not None and kept.text == "Review the error codes (the codes)"


def test_a_note_keeps_user_and_line_words_in_round_brackets() -> None:
    """Only m: and d: citations move out of round brackets (gemma4 wrote those): on a meeting's
    note, "(user)" or "(u:2)" is text, never a citation that grounds a point in the typed notes."""
    lines = {"u:1": "We ship the beta on Friday", "u:2": "Friday works for the beta"}
    grounder = Grounder(
        aliases={"u:1": "a1", "u:2": "a2"},
        utterance_text={"a1": lines["u:1"], "a2": lines["u:2"]},
        user_notes="ship the beta friday",
    )
    [(kept, _)] = grounder.check_all(
        [NoteBullet(text="We ship the beta on Friday (user)", citations=["u:1"])]
    )
    assert kept is not None
    assert (kept.text, kept.citations) == ("We ship the beta on Friday (user)", ("a1",))
    # "(u:2)" is text too: its "2" is a number no cited line says, so the point goes
    assert grounder.check_all(
        [NoteBullet(text="We ship the beta on Friday (u:2)", citations=["u:1"])]
    ) == [(None, "number_not_cited")]


def test_passage_labels_are_moved_out_of_the_text() -> None:
    """A document passage's label written in a point's text ("(d:1)", "[d:1]") moves out as m:
    does: its "1" is never a number the passage must say, and the owner never reads the label."""
    sources = {
        "d:1": "Either party may end the agreement with thirty days' written notice.",
        "m:1": "Sam Okafor: Send the notice by Friday",
    }
    grounder = Grounder(aliases={a: a for a in sources}, utterance_text=sources, nearby=0)
    bullets = [
        NoteBullet(text="The notice period is thirty days (d:1).", citations=["d:1"]),
        NoteBullet(text="The notice period is thirty days [d:1].", citations=["d:1"]),
        NoteBullet(text="Sam sends the thirty days notice by Friday (m:1, d:1)", citations=["m:1"]),
    ]
    checked = [c for c, _ in grounder.check_all(bullets)]
    assert [(c.text, c.citations) if c else None for c in checked] == [
        ("The notice period is thirty days.", ("d:1",)),
        ("The notice period is thirty days.", ("d:1",)),
        ("Sam sends the thirty days notice by Friday", ("m:1", "d:1")),
    ]
    # a number the passage never says still drops the point
    assert grounder.check_all(
        [NoteBullet(text="The notice period is 45 days (d:1).", citations=["d:1"])]
    ) == [(None, "number_not_cited")]
