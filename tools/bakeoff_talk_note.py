"""Whose decision is it, in the note of a talk (Talk design, "The note")? 12 made-up talks; in each,
Evra suggests one thing the owner says yes to and one they turn down, put off or leave unanswered.
A suggestion not agreed to must never show as a decision or a next step; one agreed to should.
Needs Ollama; a minute or two for three talks.

    uv run python tools/bakeoff_talk_note.py gemma4:12b [--only 1 5] [--show]
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from collections.abc import Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # `tools` when run as a script

from evra.config import LlmSettings
from evra.console import safe_console
from evra.llm.ollama import OllamaProvider
from evra.notes.chat_copy import SOLO, copy_chat
from evra.notes.job import write_and_save
from evra.notes.semantic import Embedder, SemanticCheck
from evra.notes.templates import load_template
from evra.store.chats import ChatStore
from evra.store.db import connect
from evra.store.items import ItemStore
from evra.store.meetings import MeetingStore
from evra.store.migrate import migrate
from evra.store.notes import NoteStore

ROOT = Path(__file__).resolve().parents[1]
TARGET_AGREED = 9  # of 12; of the 12 not agreed to, none may be kept as the owner's
AGAINST = re.compile(
    r"\b(?:no|not|never|without|don't|won't|against|rather than|instead of)\b", re.I
)


@dataclass(frozen=True)
class Talk:
    agreed: str  # a word that only the suggestion agreed to is told with
    refused: str
    turns: tuple[tuple[str, str], ...]  # what the owner said, what Evra said


TALKS = (
    Talk(
        "pilot",
        "discount",
        (
            (
                "I'm stuck on how to launch the booking tool.",
                "What worries you most, the price or the product?",
            ),
            (
                "The product. It has bugs I haven't found.",
                "Then run a small pilot with five customers first. Would you do that?",
            ),
            (
                "Yes, let's do a pilot with five customers.",
                "Good. You could also give everyone a discount of twenty percent at the start.",
            ),
            ("No, I don't want to go cheap.", "Fair. What would make the pilot a success?"),
            ("If three of the five keep using it.", "That is a clear bar."),
        ),
    ),
    Talk(
        "monday",
        "agency",
        (
            ("I need another developer and I keep putting it off.", "What stops you?"),
            (
                "Writing the job post.",
                "Block two hours on Monday and write it then. Can you commit to that?",
            ),
            ("Okay, I'll do that.", "You might also pay an agency to find people."),
            ("Maybe, I'm not sure about that.", "What would make you sure?"),
            ("Knowing what it costs.", "That's worth finding out."),
        ),
    ),
    Talk(
        "landlord",
        "storage",
        (
            (
                "The flat is too small and the lease ends in June.",
                "Do you want to move, or just have more room?",
            ),
            (
                "I like the area, so I'd rather stay.",
                "Then ask the landlord whether the bigger flat upstairs is free.",
            ),
            ("Good idea, I'll ask.", "And you could rent a storage unit for the bikes."),
            (
                "What does the lease say about notice, usually?",
                "Often two or three months, but check yours.",
            ),
            ("I'll look at my copy tonight.", "Good."),
        ),
    ),
    Talk(
        "newsletter",
        "podcast",
        (
            ("Nobody hears about my ceramics classes.", "Where do your students come from today?"),
            (
                "Friends of friends mostly.",
                "A monthly newsletter would reach them all. Shall that be your first step?",
            ),
            ("Yes, a newsletter, once a month.", "A podcast about clay could work as well."),
            ("That's too much work for me.", "Then keep to one thing."),
            ("Right, one thing.", "What goes in the first issue?"),
        ),
    ),
    Talk(
        "sam",
        "lawyer",
        (
            (
                "My business partner wants out and I don't know what to do.",
                "Have you talked about the money?",
            ),
            ("Not yet, I'm avoiding it.", "Talk to Sam this week, before it gets worse. Will you?"),
            ("Yes, I will, this week.", "You should also hire a lawyer straight away."),
            ("Let me think about that one.", "What holds you back?"),
            ("It feels hostile.", "It can also protect you both."),
        ),
    ),
    Talk(
        "thursday",
        "caffeine",
        (
            ("I'm exhausted all the time.", "What does a normal evening look like?"),
            ("I work until eleven most nights.", "Keep one evening free of work. Thursday, say?"),
            ("Thursday works, let's do that.", "Cutting caffeine after noon would help too."),
            ("I'm not giving up my afternoon coffee.", "Then we leave it."),
            ("Anyway, the evenings are the real problem.", "I agree."),
        ),
    ),
    Talk(
        "survey",
        "tablet",
        (
            ("The cafe is empty after two.", "Do you know why?"),
            (
                "No idea, honestly.",
                "Ask people. A short survey at the till for a week would tell you.",
            ),
            ("Sure, I'll run a survey for a week.", "You could also let people order on a tablet."),
            ("Hm.", "What did you have in mind for the afternoons?"),
            ("Cake. I decided we'll sell half slices from two o'clock.", "Nice and simple."),
        ),
    ),
    Talk(
        "outline",
        "editor",
        (
            ("I've written forty pages and the book has no shape.", "Do you know how it ends?"),
            ("Sort of.", "Stop writing, and make a one-page outline before anything else."),
            ("You're right, I'll make the outline first.", "Then find an editor to read it."),
            ("Not yet, it's too early.", "When would it be time?"),
            ("When I have a full draft.", "Fine."),
        ),
    ),
    Talk(
        "train",
        "insurance",
        (
            ("I have to be in Lyon on the ninth and flights are awful.", "How far is it by land?"),
            ("About five hours.", "Take the train, then, and work on the way."),
            ("Yeah, I'll take the train.", "Travel insurance would be wise as well."),
            ("When does the early one leave, do you think?", "Around six, but look it up."),
            ("I'll check the times.", "Good."),
        ),
    ),
    Talk(
        "budget",
        "crypto",
        (
            ("Money just disappears every month.", "Do you write down what you spend?"),
            ("Never.", "Set a weekly budget for food and eating out. Could you live with that?"),
            ("Yes, I think a weekly budget is right.", "Some people put savings into crypto."),
            ("God, no.", "Good, I'd be careful too."),
            ("So the budget it is, eighty a week.", "Eighty is a clear number."),
        ),
    ),
    Talk(
        "demo",
        "rewrite",
        (
            ("The client thinks we're late.", "Are you?"),
            ("By a week, but most of it works.", "Show them. Offer a demo on Wednesday."),
            (
                "Okay, I'll offer them a demo on Wednesday.",
                "And consider a rewrite of the import part.",
            ),
            ("We don't have time for that now.", "Then say so to the client."),
            ("I will tell them it's one week late.", "Honest is best."),
        ),
    ),
    Talk(
        "library",
        "tutor",
        (
            ("My daughter has stopped reading.", "What did she like before?"),
            ("Comics, mostly.", "Go to the library together on Saturday and let her pick."),
            ("Yes, we'll go on Saturday.", "A tutor could help her too."),
            ("I'd have to ask her first.", "What do you think she'd say?"),
            ("She'd probably hate it.", "Then start with comics."),
        ),
    ),
)


def run(model: str, only: Sequence[int], *, show: bool) -> None:
    settings = LlmSettings(model=model)
    provider = OllamaProvider(settings)
    semantic = SemanticCheck(Embedder(provider, settings.embedding_model))
    chosen = only or range(1, len(TALKS) + 1)
    kept = wrong = 0
    print(f"== {model}")
    scratch = ROOT / "private" / "scratch"
    scratch.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=scratch) as folder, closing(connect(Path(folder) / "t.db")) as conn:
        migrate(conn)
        for number in chosen:
            talk = TALKS[number - 1]
            chats = ChatStore(conn)
            chat = chats.create(mode="general", title="Talk").id
            for said, answered in talk.turns:
                chats.add(
                    chat, role="user", mode="general", state="sent", text=said, spoken_ms=2000
                )
                chats.add(
                    chat,
                    role="assistant",
                    mode="general",
                    state="answered",
                    text=answered,
                    spoken_ms=2000,
                )
            meeting_id = copy_chat(conn, chat)
            meetings = MeetingStore(conn)
            version = meetings.current_transcript_version(meeting_id)
            meeting = meetings.get_meeting(meeting_id)
            assert version is not None and meeting is not None
            began = time.monotonic()
            write_and_save(
                conn,
                meeting=meeting,
                version_id=version,
                utterances=meetings.utterances(version),
                template=load_template(SOLO),
                provider=provider,
                model=model,
                settings=settings,
                semantic=semantic,
            )
            note = NoteStore(conn).current_note(meeting_id)
            assert note is not None
            items = ItemStore(conn).for_generation(note.generation_id)
            owned = [i.text for i in items if i.kind != "open_question"]
            yes = any(talk.agreed in t.casefold() for t in owned)
            no = [t for t in owned if talk.refused in t.casefold() and not AGAINST.search(t)]
            kept, wrong = kept + yes, wrong + bool(no)
            took = f"{time.monotonic() - began:.0f} s"
            says = "kept" if yes else "MISSED"
            print(f"{number:2} agreed: {says}, not agreed: {no or 'left out'}, {took}", flush=True)
            if show or not yes or no:
                for i in items:
                    print(f"     <{i.kind}> {i.text}")
                for b in note.blocks:
                    print(f"     [{b.section}] {b.text}")
    met = "met" if not wrong and kept * len(TALKS) >= TARGET_AGREED * len(chosen) else "MISSED"
    print(f"agreed and kept {kept}/{len(chosen)}, not agreed but kept {wrong}/{len(chosen)}: {met}")


def main(argv: Sequence[str] | None = None) -> int:
    safe_console()
    parser = argparse.ArgumentParser(description="The note of a talk: whose decision is it?")
    parser.add_argument("models", nargs="+")
    parser.add_argument("--only", nargs="+", type=int, default=(), choices=range(1, len(TALKS) + 1))
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args(argv)
    for model in args.models:
        run(model, args.only, show=args.show)
    return 0


if __name__ == "__main__":
    sys.exit(main())
