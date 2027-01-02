# Talk part 6: the note from a talk, and tasks said aloud

**Goal:** a saved chat with a talk in it can become a note in which nothing Evra suggested counts as the owner's until they said yes; and a task said in a talk is saved as a typed one is, a reminder confirmed aloud.
**Spec:** `docs/superpowers/specs/2026-12-29-talk-design.md` §8 and §10; `docs/superpowers/specs/2026-12-29-chat-tasks-design.md` §5 and §7.
**How:** the chat is copied into a `solo` meeting's transcript (`notes/chat_copy.py`) and the note job runs on it unchanged. Before it is saved, `notes/agreed.py` sorts its points by whose lines they rest on, with one yes/no call (A29) for each idea that was Evra's first. In a talk, A30 runs where the background calls already run.

## Constraints
- A decision or next step needs the owner's words; an idea that was Evra's first needs a clear yes after it. A failed check is a no.
- A line copied from a message keeps its id when the chat is copied again, so ticks, links and an older note stay right.
- Evra is never the owner of a task. My meetings never reads Evra's lines or "Evra's suggestions".
- A chat that is not saved is never copied. Deleting the chat keeps the note.
- No reply's first word comes later because of tasks (within 0.1 s).
- Logs carry counts and codes, never words.

## Review focus
- "Maybe", "I'll think about it", "interesting", a change of subject, a question back, a yes to something else.
- A chat continued after its note: updated lines, ticks, a day later's "tomorrow".
- A task undone in the chat, set aside on Promises, or ticked, then the note written or updated.
- The note asked for while a reply, a talk, a recording or another note runs; the chat deleted meanwhile.
- A task's call cut by the owner's next words; words that grow while A30 runs; a talk that ends before it ran.

## Tasks
- [x] 1. Migration 0010 and the copy: `meeting.conversation_id`; `utterance.message_id`, `said_at`; `action_item.task_id`; undone tasks remembered; a removed answer empties its lines.
- [x] 2. Evra as a speaker: labels, the talk's own A0, A4 and A5, the `solo` template, the chat's title; My meetings leaves Evra's lines and suggestions out.
- [x] 3. Whose idea it was: `notes/agreed.py` and A29.
- [x] 4. Next steps and tasks: the saved one counts, an undone one stays away, a dated one becomes a task with its reminder.
- [x] 5. Tasks said aloud: reminders first and confirmed, the rest while Evra speaks.
- [x] 6. The window: "Write the note" in the thread and the chat's head, the note's page for a talk.
- [x] 7. Measured (`tools/bakeoff_talk_note.py`, `tools/bakeoff_talk.py`); reviewed by a fresh reader; records.
