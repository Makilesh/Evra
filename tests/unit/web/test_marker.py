import pytest

from evra.web.marker import LOOK, Opening


@pytest.mark.parametrize(
    ("chunks", "shown", "asked"),
    [
        (["[web]"], "", True),
        ([" [W", "eb", "] and more", " words"], "", True),
        (["[1", "] is the first."], "[1] is the first.", False),
        (["Not there. [w", "eb]"], "Not there. ", False),
        (["See [1", "], [we", "ll]."], "See [1], [well].", False),
        (["[we"], "[we", False),
        (["`[web]`"], "", True),
        (["**", "[web]", "**"], "", True),
        (["See the [web]", "(https://x.y) page"], "See the [web](https://x.y) page", False),
        (["[web]", "(https://x.y)"], "[web](https://x.y)", False),
        (["\u0130stanbul [web] is big"], "\u0130stanbul is big", False),
        ([], "", False),
    ],
)
def test_the_mark_alone_asks_and_anything_else_is_shown(
    chunks: list[str], shown: str, asked: bool
) -> None:
    opening = Opening()
    assert "".join([*(opening.feed(chunk) for chunk in chunks), opening.end()]) == shown
    assert opening.asked is asked


@pytest.mark.parametrize(
    ("chunks", "shown", "rest"),
    [
        (["[look] What did ", "Priya agree?"], "", " What did Priya agree?"),
        (["[lo", "ok", "]"], "", ""),
        (["Hmm. [loo", "k] Who pays?"], "Hmm. ", " Who pays?"),
        (["[1] No."], "[1] No.", ""),
    ],
)
def test_a_lookup_comes_with_its_question(chunks: list[str], shown: str, rest: str) -> None:
    opening = Opening(LOOK, question=True)
    got = "".join([*(opening.feed(chunk) for chunk in chunks), opening.end()])
    assert (got.strip(), opening.rest) == (shown.strip(), rest)
    assert opening.asked is ("k]" in "".join(chunks))
