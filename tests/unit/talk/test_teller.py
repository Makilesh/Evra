"""What the window is told while it is slow to answer."""

import threading
from collections.abc import Mapping
from typing import Any

from evra.talk.teller import WAITING, Teller

WAIT_S = 10.0


class Window:
    """Takes nothing until `answers` is set."""

    def __init__(self) -> None:
        self.answers = threading.Event()
        self.asked = threading.Event()
        self.told: list[tuple[str, Any]] = []
        self.last = threading.Event()

    def __call__(self, name: str, payload: Mapping[str, Any]) -> None:
        self.asked.set()
        assert self.answers.wait(WAIT_S)
        self.told.append((name, payload.get("n")))
        if name == "last":
            self.last.set()
        if payload.get("n") == "broken":
            raise RuntimeError("a fault")


def view(state: str, n: object, message_id: str = "a1") -> dict[str, Any]:
    return {"n": n, "message": {"id": message_id, "state": state}}


def test_order_is_kept_and_only_what_is_out_of_date_is_left_out() -> None:
    window = Window()
    tell = Teller(window)
    tell("talk.state", {"n": 1})
    assert window.asked.wait(WAIT_S)
    tell("assistant.updated", view("streaming", 2))
    tell("talk.level", {"n": 3})
    tell("talk.state", {"n": 4})
    tell("assistant.updated", view("streaming", 5))
    tell("talk.level", {"n": 6})
    tell("assistant.updated", view("streaming", 7, "other"))
    tell("assistant.updated", view("answered", 8))
    tell("talk.turn", {"n": 9})
    tell("last", {"n": 10})
    window.answers.set()
    assert window.last.wait(WAIT_S)
    assert [n for _, n in window.told] == [1, 4, 6, 7, 8, 9, 10]


def test_what_waits_is_bounded_and_the_newest_stays() -> None:
    window = Window()
    tell = Teller(window)
    tell("talk.state", {"n": 0})
    assert window.asked.wait(WAIT_S)
    for n in range(1, 1000):
        tell("talk.state", {"n": n})
    tell("last", {"n": 1000})
    window.answers.set()
    assert window.last.wait(WAIT_S)
    assert [n for _, n in window.told] == [0, *range(1001 - WAITING, 1001)]


def test_an_event_that_cannot_be_told_does_not_stop_the_next() -> None:
    window = Window()
    window.answers.set()
    tell = Teller(window)
    tell("talk.state", {"n": "broken"})
    tell("last", {"n": 2})
    assert window.last.wait(WAIT_S)
