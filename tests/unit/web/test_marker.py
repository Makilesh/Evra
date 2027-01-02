import pytest

from evra.web.marker import Opening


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
