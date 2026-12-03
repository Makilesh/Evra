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
