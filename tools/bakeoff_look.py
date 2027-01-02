"""A talk in My meetings (Talk design §10): 20 turns over the assistant's made-up meetings, 10 that
need a lookup and 10 that don't. Which were looked up, whether what was said holds the fact, and how
long the owner waits for it. Needs Ollama; no microphone or speaker. Scores are counts.

    uv run python tools/bakeoff_look.py gemma4:12b [--show] [--runs 1]
"""

from __future__ import annotations

import argparse
import re
import statistics
import sys
import time
from collections.abc import Sequence
from dataclasses import dataclass
from functools import partial
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # `tools` when run as a script

from evra.config import LlmSettings
from evra.console import safe_console
from evra.llm.cancel import Cancel
from evra.llm.ollama import OllamaProvider
from evra.notes.semantic import Embedder
from evra.store.chats import ChatStore
from evra.store.db import connect
from evra.talk.look import LOOKING
from evra.talk.mind import PartnerMind
from tools.assistant_fixture import NOW
from tools.bakeoff_assistant import RUNS, fresh_database


@dataclass(frozen=True)
class Turn:
    said: str
    holds: str = ""  # a pattern the spoken answer must match; "" when nothing is to be looked up
    before: tuple[str, str] | None = None  # the turn it follows


_LEE = ("I'm worried about Lee.", "What about them worries you most?")
_OUTAGE = ("That outage was rough.", "What would you do differently next time?")

TURNS = (
    Turn("What did I promise Sam?", "promise"),
    Turn("How long did the outage last?", "47|forty"),
    Turn("Until when does Lee stay off the on-call rotation?", "December"),
    Turn("What did we say about the tooling budget?", "40|forty"),
    Turn("How many requests a second does the payments API handle at peak?", "1,?200"),
    Turn("And what do they still owe me?", "promise|owe|found", _LEE),
    Turn("Remind me how long it lasted.", "47|forty", _OUTAGE),
    Turn("Which day is the December release going out?", "Tuesday"),
    Turn("What did we decide about the office move?", "couldn't find|didn't|no "),
    Turn("How many people filled in the engagement survey?", "14|fourteen"),
    Turn("I think I'm spreading myself too thin."),
    Turn("Maybe I should block my mornings for deep work."),
    Turn("What's a good way to say no politely?"),
    Turn("Explain what a feature flag is."),
    Turn("I'm torn between hiring one senior or two juniors."),
    Turn("What would you do in my place?", "", _LEE),
    Turn("Yes, exactly.", "", _OUTAGE),
    Turn("Give me one question to open a hard conversation with."),
    Turn("How much is fifteen percent of two hundred?"),
    Turn("I slept badly and everything feels urgent."),
)


def run(model: str, *, show: bool) -> bool:
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-look"
    fresh_database(name)[0].close()
    path = RUNS / f"{name}.db"
    llm = LlmSettings(model=model)
    mind = PartnerMind(
        connect=lambda: connect(path),
        memory=None,
        llm=lambda: llm,
        provider_factory=OllamaProvider,
        now=lambda: NOW,
        renamed=lambda: None,
        mode=lambda: "meetings",
        embedder=Embedder,
    )
    mind.load(Cancel())
    Embedder(OllamaProvider(llm), llm.embedding_model).vectors(["Hello"])
    looked = {True: 0, False: 0}
    right = 0
    begins: list[float] = []
    waits: list[float] = []
    for turn in TURNS:
        conn = connect(path)
        chats = ChatStore(conn)
        chat = chats.create(mode="meetings", title="Talk").id
        if turn.before:
            chats.add(chat, role="user", mode="general", state="sent", text=turn.before[0])
            first = chats.add(chat, role="assistant", mode="general", state="asking", kind="answer")
            chats.update(first.id, state="answered", text=turn.before[1])
        chats.add(chat, role="user", mode="general", state="sent", text=turn.said)
        chats.add(chat, role="assistant", mode="general", state="asking", kind="answer")
        conn.close()
        at: list[float] = []
        looks: list[bool] = []
        began = time.perf_counter()

        def heard(text: str, at: list[float] = at, began: float = began) -> None:
            if text.strip():
                at.append(time.perf_counter() - began)

        result = mind.answer(chat, turn.said, heard, partial(looks.append, True), Cancel())
        needs, said = bool(turn.holds), result.text.removeprefix(LOOKING)
        looked[needs] += bool(looks)
        ok = bool(looks) == needs and (not needs or bool(re.search(turn.holds, said, re.I)))
        right += ok and needs
        if looks:
            begins.append(at[0])
            waits.append(at[1])
        clock = f"{at[1] if looks else at[0]:5.2f} s" if at else "       "
        print(f"{'ok  ' if ok else 'MISS'} {clock}  {turn.said}")
        if show or not ok:
            print(f"       {result.text}")
    met = looked[True] == 10 and looked[False] <= 2
    print(f"looked up: {looked[True]}/10 that need it, {looked[False]}/10 others;", end=" ")
    print(f"{right}/10 said the fact: {'met' if met else 'MISSED'}")
    print(
        f"'Let me look' after {statistics.median(begins):.2f} s; the answer after"
        f" {statistics.median(waits):.1f} s median, {max(waits):.1f} s worst"
    )
    return met


def main(argv: Sequence[str] | None = None) -> int:
    safe_console()
    parser = argparse.ArgumentParser(description="A talk in My meetings, looked up and said")
    parser.add_argument("model")
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--runs", type=int, default=1)
    args = parser.parse_args(argv)
    return 0 if all([run(args.model, show=args.show) for _ in range(args.runs)]) else 1


if __name__ == "__main__":
    sys.exit(main())
