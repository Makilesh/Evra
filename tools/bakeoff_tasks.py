"""Do tasks said in a chat get caught (chat tasks design §9)? 60 made-up turns, 30 with a task and
30 without, through A30 and its checks. A catch counts when the task has the right action, doer
and time words. Needs Ollama. Scores are counts, never percentages.

    uv run python tools/bakeoff_tasks.py gemma4:12b [--fresh] [--show]
"""

from __future__ import annotations

import argparse
import statistics
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # `tools` when run as a script

from evra.assistant.compose import Turn
from evra.config import LlmSettings
from evra.console import safe_console
from evra.llm.cancel import Cancel
from evra.llm.ollama import OllamaProvider
from evra.services.assistant_reply import assistant_settings
from evra.tasks.find import Found, find_tasks

TARGET_CAUGHT = 27  # of 30
TARGET_WRONG = 1  # of 30


@dataclass(frozen=True)
class Case:
    message: str
    due: str = ""  # a word its time must hold
    remind: str = ""
    who: str | None = None
    action: str = "add"
    before: Turn | None = None
    saved: tuple[str, ...] = ()


_WEEK = Turn("The client wants it sooner.", "You could ask for a week more on Monday. Will you?")
_QUOTE = ("Send Priya the quote",)

TASKS = (
    Case("I'll send Priya the quote by Friday.", due="friday"),
    Case("Remind me to call the bank at three.", remind="three"),
    Case("Remind me tomorrow to send the quote by Friday.", due="friday", remind="tomorrow"),
    Case("Arjun's sending me the numbers on Monday.", due="monday", who="arjun"),
    Case("Priya asked me to look at the contract."),
    Case("Make that Thursday.", due="thursday", action="change", saved=_QUOTE),
    Case("Forget that one, it's not needed any more.", action="remove", saved=_QUOTE),
    Case("Yes, I will.", due="monday", before=_WEEK),
    Case("don't let me forget to water the plants tonight", remind="tonight"),
    Case("I need to renew my passport before the end of the month.", due="month"),
    Case("I told Meera I'd review her slides tomorrow morning.", due="tomorrow"),
    Case("I promised Sam a call next week.", due="next week"),
    Case("Can you remind me in two hours to take the bread out?", remind="two hours"),
    Case("Lena will get me the signed form by Wednesday.", due="wednesday", who="lena"),
    Case("I asked Omar to book the room for the 14th.", who="omar"),
    Case("I've got to pay the electricity bill today.", due="today"),
    Case(
        "What's a good opening line for the pitch? I have to send it to Dana by noon.", due="noon"
    ),
    Case("The landlord wants the form back, so I'll post it on Saturday.", due="saturday"),
    Case("I'm going to ring the dentist at 4.", due="4"),
    Case("Set a reminder for 7 pm to pick up Noor.", remind="7"),
    Case("Thanks, that helps. I'll write the summary tonight then.", due="tonight"),
    Case("My manager wants me to draft the budget by 12 December.", due="december"),
    Case("Sure, let's do that.", due="monday", before=_WEEK),
    Case("I'll book the flights and then I'll tell Ravi the dates by Thursday.", due="thursday"),
    Case("Remind me about the insurance renewal on January 5.", remind="january"),
    Case("Ines said she'd send me her comments by tomorrow.", due="tomorrow", who="ines"),
    Case("Actually, remind me at 5 instead.", remind="5", action="change", saved=_QUOTE),
    Case("I have to get the car serviced this week.", due="this week"),
    Case("I'll be the one to order the cake for Tuesday.", due="tuesday"),
    Case("I agreed to proofread Tom's thesis."),
)

NOTHING = (
    Case("I should really exercise more."),
    Case("Maybe we could hire someone for that."),
    Case("Arjun's moving to Pune on Monday."),
    Case("Hm, maybe.", before=_WEEK),
    Case("Interesting, tell me more.", before=_WEEK),
    Case("What's the weather like on Friday?"),
    Case("Write me a short thank-you note for Priya."),
    Case("I sent the quote to Priya yesterday."),
    Case("How do I file a tax return?"),
    Case("Should I call the bank tomorrow?"),
    Case("I might go to Lisbon in May."),
    Case("The meeting with the client is on Thursday at 10."),
    Case("Meera got promoted last week and starts on Monday."),
    Case("If I get the job, I'll move in June."),
    Case("No, I don't want to do that.", before=_WEEK),
    Case("Explain how compound interest works."),
    Case("I love working on Saturdays."),
    Case("Sam is writing a novel. He wants to finish it by Christmas."),
    Case("One day I'll learn the piano."),
    Case("Translate 'see you tomorrow' into Spanish."),
    Case("I've already booked the room."),
    Case("What did you mean by that?", before=_WEEK),
    Case("The shop closes at six."),
    Case("I was going to call her, but she called me first."),
    Case("Is it better to rent or buy?"),
    Case("I wish I could take Friday off."),
    Case("My sister's getting married in October."),
    Case("Thanks, that's all for today."),
    Case("He told her he'd fix the roof by spring."),
    Case("I'll think about it.", before=_WEEK),
)


# written after A30's wording was settled on the 60 above, and never used to tune it
FRESH_TASKS = (
    Case("I need to hand in the grant application by the 20th.", due="20th"),
    Case("Don't let me forget Ada's birthday present on Saturday.", remind="saturday"),
    Case("Yusuf promised me the keys by Friday evening.", due="friday", who="yusuf"),
    Case("I said I'd help Carla move this weekend.", due="weekend"),
    Case("Okay, I'll ask the plumber to come round."),
    Case("Is oat milk better? Anyway, I've got to return the books tomorrow.", due="tomorrow"),
    Case("My boss asked me to prepare the slides for Monday.", due="monday"),
    Case("Yeah, good idea, I'll do that.", due="monday", before=_WEEK),
    Case("Change that to next Tuesday.", due="tuesday", action="change", saved=_QUOTE),
    Case("Remind me to take my tablets at half past eight.", remind="eight"),
    Case("I'm sending Felix the photos tonight.", due="tonight"),
    Case("I asked Hana for the invoice, she'll send it on Thursday.", due="thursday", who="hana"),
    Case("I owe Ben a reply, I'll write back today.", due="today"),
    Case("Cancel that reminder.", action="remove", saved=_QUOTE),
    Case("We agreed that I'd update the website before March.", due="march"),
)
FRESH_NOTHING = (
    Case("I'm tired of sending reminders to everyone."),
    Case("Nina is flying to Oslo on Friday."),
    Case("Perhaps I'll repaint the kitchen in spring."),
    Case("Can you draft an email to Felix about the delay?"),
    Case("I paid the invoice this morning."),
    Case("What should I cook tonight?"),
    Case("The train leaves at 7 tomorrow."),
    Case("Not now, I'd rather wait.", before=_WEEK),
    Case("He promised his daughter a bike for Christmas."),
    Case("It would be nice to see them in summer."),
    Case("Summarise the plot of Hamlet."),
    Case("I usually run on Sundays."),
    Case("Why would I do that?", before=_WEEK),
    Case("Carla's team has to finish the migration by June."),
    Case("Good morning! I slept well."),
)


def caught(case: Case, found: Sequence[Found]) -> bool:
    return any(
        f.action == case.action
        and case.due in f.due.casefold()
        and case.remind in f.remind.casefold()
        and (case.who is None or case.who in (f.who or "").casefold())
        for f in found
    )


def run(model: str, *, show: bool, fresh: bool) -> None:
    tasks, nothing = (FRESH_TASKS, FRESH_NOTHING) if fresh else (TASKS, NOTHING)
    share = len(tasks) / len(TASKS)
    llm = assistant_settings(LlmSettings(model=model))
    provider = OllamaProvider(llm)
    seconds: list[float] = []

    def ask(case: Case) -> tuple[Found, ...]:
        found, result = find_tasks(
            provider,
            model=model,
            message=case.message,
            before=case.before,
            saved=case.saved,
            cancel=Cancel(),
        )
        seconds.append(result.seconds)
        return found

    print(f"== {model}")
    right = wrong = 0
    for case in tasks:
        found = ask(case)
        ok = caught(case, found)
        right += ok
        if show or not ok:
            print("ok  " if ok else "MISS", case.message, "=>", list(found))
    for case in nothing:
        found = ask(case)
        wrong += bool(found)
        if show or found:
            print("WRONG" if found else "ok  ", case.message, "=>", list(found))
    met = "met" if right >= TARGET_CAUGHT * share and wrong <= TARGET_WRONG else "MISSED"
    print(f"caught {right}/{len(tasks)}, wrongly saved {wrong}/{len(nothing)}: {met}")
    print(f"median {statistics.median(seconds):.2f} s a call")


def main(argv: Sequence[str] | None = None) -> int:
    safe_console()
    parser = argparse.ArgumentParser(description="Tasks in a chat: are they caught?")
    parser.add_argument("models", nargs="+")
    parser.add_argument("--show", action="store_true")
    parser.add_argument("--fresh", action="store_true", help="30 more turns, never tuned on")
    args = parser.parse_args(argv)
    for model in args.models:
        run(model, show=args.show, fresh=args.fresh)
    return 0


if __name__ == "__main__":
    sys.exit(main())
