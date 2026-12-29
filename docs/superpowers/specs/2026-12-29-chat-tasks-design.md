# Tasks and reminders from a chat or a talk (design)

Status: for the owner's approval. No code before that. **(owner)** marks what the owner asked for on
2026-12-29; *(my call)* marks a proposal they can change. It goes with
`2026-12-29-talk-design.md` and works the same for typed chats.

## 1. What the owner asked for

In a chat or a talk, Evra understands when something is a promise or a task being given, and when
it has a time on it the app sends a reminder. **(owner)**

## 2. How it works today

- Promises come only from a meeting's note. Every one belongs to a meeting and a version of its note.
- A promise's due phrase ("by Friday") is read as a **date** by code (`notes/due.py`). It drops
  "morning" and "evening" and does not know a clock time ("at 3") or "in two hours".
- The Assistant's planner already spots "remind me" and "add a promise" in My meetings, but nothing
  acts on it. The older plan (S12, S23) was that every change waits for a card to be confirmed.
- Evra has no Windows notifications and no tray icon, and closing the window quits it.

## 3. Goals, non-goals, anti-goals

Goals
- A task the owner clearly takes on, gives or reports is caught, with its time, without a command.
- A reminder arrives on time, or as soon as it can, with what to do and by when.
- Nothing is added without the owner seeing it, and one press undoes it.

Non-goals, for now
- Repeating reminders ("every Monday"). Evra says it can only set the next one, and offers that.
- Calendars, email, reminders on a phone, a reminder with no date or time.
- Reminders for promises from recorded meetings (§8).

Anti-goals
- Guessing a date. Making a task of a passing thought. Making Evra's own idea the owner's task.
- A notification popping up over a call or a shared screen.

## 4. Approaches

**When a task is saved**
- **Save it at once, show it, one press to undo (chosen, my call).** A forgotten card would mean a
  forgotten promise, and nobody talking hands-free wants to press Confirm. This changes the older
  rule that every action waits for a card, for this one action.
- Ask first, every time: nothing wrong is ever saved, but an ignored card means no reminder.
- Only when told "remind me": the simplest, but it is not understanding.

**How a task is found**
- **A small model call after the reply (chosen, my call).** It never delays an answer.
- Have the reply mark tasks as it is written: no extra call, but it makes replies less reliable.
- Word rules in code: fast, but "I'll send it Friday" has a thousand forms.

**How a reminder reaches the owner**
- **Evra stays in the tray and sends it (chosen, my call).** Plain Windows calls, no new package.
- Hand it to Windows' own scheduler, which works with Evra fully closed: it needs a new compiled
  package Smart App Control may block, or a task that starts Evra. Later, if wanted.

## 5. Understanding a task

After each answered turn, a call (A30) reads the owner's message, the turn before it, Evra's reply,
and the last five tasks saved in this chat, numbered. It returns nothing, or up to three of:

| Field | Meaning |
| --- | --- |
| action | add, change or remove; the last two with the number of a saved task |
| who, for whom | who does it ("you" or a name), and who it is for, if anyone |
| task | what to do, under 20 words |
| said | the owner's words it rests on, copied exactly |
| due | the words for when it must be done, copied exactly, or empty |
| remind | the words for when to be reminded, copied exactly, or empty |
| asked | whether the owner asked to be reminded |

| The owner says | What Evra does |
| --- | --- |
| "I'll send Priya the quote by Friday." | Your task, due Friday, with a reminder |
| "Remind me to call the bank at three." | Your task, reminder at 15:00 |
| "Remind me tomorrow to send the quote by Friday." | Your task, due Friday, reminder tomorrow 09:00 |
| "Arjun's sending me the numbers on Monday." | Arjun's task, due Monday, with a reminder to check |
| "Priya asked me to look at the contract." | Your task, no time, no reminder |
| "I should really exercise more." "Maybe we could hire." | Nothing |
| "Arjun's moving to Pune on Monday." | Nothing: it is news |
| "Make that Thursday." "Forget that reminder." | The task just saved is changed; its reminder is removed |
| Evra: "Ask for a week more on Monday?" You: "Yes, I will." | Your task, due Monday |
| Evra: "You could ask for a week more." You: "Hm, maybe." | Nothing |

**Someone else's task** is saved only when the owner is waiting for it: it comes to them ("me", "us"),
or they asked for it. Anything else about other people is news. *(my call)*

Code then checks it: "said", "due" and "remind" must really be in the owner's message. An idea that
was Evra's needs the same clear yes as in the note (Talk design §8.4), and only then may the time be
in Evra's words. A task like one already saved in the chat is not saved twice. Names are linked to
people Evra knows only when the whole name matches one of them.

**When the owner asks to be reminded**, code sees it ("remind me", "don't let me forget") and A30 runs
first, in both modes, before any reply. Evra's answer then comes from code, from the time it set:
"I'll remind you today at 15:00: call the bank." The model answers only when the message asks
something else as well. In every other reply Evra is told never to claim it has saved or set
anything. The planner's own "remind" and "add a promise" are no longer used.

Otherwise the call runs once the reply is written; in a talk, while Evra is speaking and before any
folding of old turns. A new question stops it
and it is tried with the next turn. If it fails, the chat is unaffected and nothing is saved.

**What the owner sees**, in the thread under the turn:

```
  ✓ Added to Promises   Send Priya the quote
    Due Fri 1 Jan · reminder Fri 09:00          [Change]  [Undo]
```

When a time was given but cannot be read, the row asks "When should I remind you?" and no reminder is
set until it is answered. In a talk a reminder that was asked for is also confirmed aloud, by
code, in few words: "Okay, today at three."

A "Don't save this chat" chat saves a task only when the owner asks to be reminded, and the row says
it is kept outside the chat. *(my call)*

## 6. When the reminder comes

Code works out the time from the owner's words and the moment they said them. The model never does.
`due.py` learns clock times ("at 3", "15:30", "noon"), parts of the day and "in two hours". "At 3"
means the next 3 o'clock between 07:00 and 21:59, and the row always shows the full date and time.

| What was said | Reminder *(my call)* |
| --- | --- |
| "Remind me at 3" / "in two hours" | At that time |
| "Remind me on Friday" / "by Friday" | 09:00 that day |
| "Tomorrow morning" / "afternoon" / "evening" | 09:00 / 14:00 / 18:00 |
| Due at a clock time, "by 5 pm on Friday" | One hour before |
| Due today, when 09:00 has passed | 16:00, or in one hour if that has passed too |

The 09:00 can be changed in Settings. Times are kept with their moment in the world, so a clock
change or a new time zone does not move "in two hours".

**The notification** is an ordinary Windows one: the task, who it is for, when it is due. Clicking it
opens Evra at the task on Promises, where it can be ticked, or reminded again in an hour or tomorrow.
It is sent once.

- **During a recording or a talk it waits,** and comes when that ends, so it never shows on a shared
  screen. For calls Evra is not recording, Windows' own Do not disturb applies.
- **If Evra was closed or the PC asleep,** what was missed comes at the next start or wake. More than
  one comes as a single notice: "3 reminders while Evra was closed".
- A task ticked done, undone or set aside sends nothing.

**Staying open.** With a reminder waiting, closing the window keeps Evra in the tray (Open, Quit).
The first time, Evra says so.
Opening Evra again shows the one already running: a second copy must never start, since it would send
reminders twice and take a running recording for a crashed one. Nothing guards against that today. A Settings switch, "Keep Evra in the tray for reminders", is on by
default, and starting with Windows is a second one, off by default. In the tray the microphone is off
and no model is loaded. *(my call)*

## 7. Where they live

- Tasks from chats are records of their own, linked to the chat and the message, since a promise
  today must belong to a meeting's note. Reminders are a second record pointing at a task.
- **Promises** shows both kinds together, "You promised" and "They promised", with the same Done box,
  Not a promise and Undo. A chat's task links to its chat instead of a meeting.
- My meetings answers about promises ("What's overdue?", "What do I owe Priya?") include them: by the
  person who does them or whom they are for, and by the day they were said.
- When a chat becomes a note, a task already saved from it is not listed twice: the saved one, with
  its reminder and its tick, is the one that counts. An undone one does not come back.
- A next step with a future date that only the note finds becomes a task too, with its reminder, and
  the note shows it. *(my call)*
- Deleting the chat keeps its tasks. The owner removes a task on Promises.
- Everything stays on the PC. Logs carry counts and states, never a task's words. Windows keeps a
  shown notification in its own list until it is cleared.

## 8. Meeting promises

Promises from recorded meetings keep their due dates but send no reminders at first. *(my call)*
Turning them on would fire for every old promise at once, and a rewritten note replaces its promises.
A "Remind me" on a Promises row is the natural next step, and is in BACKLOG.

## 9. How we will know it works

- **Understanding** (gemma4:12b, 60 made-up turns: 30 with a task, 30 with wishes, questions, other
  people's news and Evra's own ideas): at least 27 of 30 caught, at most 1 of 30 wrongly saved, and
  no idea of Evra's saved without a yes.
- **Times:** 60 phrases across a clock change, midnight and a year's end: every one right or asked
  about, none wrong.
- **Reminders:** with a pretend clock, for on time, asleep, closed, recording, ticked and undone. One
  real notification is checked by eye on this PC with a made-up task.
- **No delay:** the time to a reply's first word is the same with and without it, within 0.1 s.

## 10. Build order

1. Tasks and times in typed chats, and on Promises.
2. The notification, the tray and Settings.
3. In a talk, then in a talk's note.

Stages 1 and 2 do not need Talk, so they can be built before it or beside it. Stage 3 needs
Talk's General stage (2), and its last part Talk's note (4).

## 11. Left to the builder

Table and event names, the wording of A30, how the tray icon and notification are drawn with Win32
calls, and how the window hides and returns under pywebview. That last one is tried in a spike first.
If hiding the window does not work reliably, the owner is told before anything else is chosen.
