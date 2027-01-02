# Talk: a voice conversation inside the Assistant (design)

Status: approved by the owner on 2026-12-29. What the owner decided on 2026-12-29 is
marked **(owner)**; everything marked *(my call)* is a proposal they can change.

## 1. Why

D18 promised Solo: thinking out loud with Evra and keeping a note of it. The owner decided it
belongs in the Assistant, not on a page of its own, so typing and talking are one conversation.
It also proves the loop the rest of Phase 3 needs: speech, model, voice.

## 2. Goals, non-goals, anti-goals

Goals
- A **Talk** button in the Assistant opens a voice view in the same chat. **(owner)**
- Hands-free: it listens, notices the owner has finished, answers aloud, listens again. **(owner)**
- The view always shows whether it is listening, thinking or speaking. **(owner)**
- It behaves as a thinking partner: short spoken replies, asks questions, pushes back. **(owner)**
- Ending a talk offers "Write the note", which is optional. **(owner)**
- It uses the web when Web answers is on. **(owner)**
- Promises and tasks said in a talk are understood, and reminded of when they have a time.
  **(owner)** Designed in `2026-12-29-chat-tasks-design.md`, since typed chats get it too.
- In General, from the end of speech to Evra's first sound: median at most 2 s.

Non-goals, for now
- Interrupting Evra by voice. The mic is ignored while Evra speaks. **(owner, may change later)**
- A wake phrase, a global hotkey, languages other than English, cloning a voice.
- Reading web sources aloud: they are shown in the chat. *(my call)*
- Keeping any audio of a talk. Only the words are kept. *(my call)*

Anti-goals
- The mic on when the owner did not start it, or on without the view saying so.
- An Evra suggestion recorded as the owner's decision or promise when they never agreed.
- Assistant answers read aloud as they are.

## 3. How it works today, and what that means

| Fact in the code | What it means for Talk |
| --- | --- |
| The note writer, its check, Ask, Promises and My meetings all read `meeting` + `utterance` rows, and citations are utterance ids. | A chat becomes a note by being copied into a transcript (§8). |
| Channel 1 is "Them", "the other person on the call", in the labels, the shared prompt (A0), the item owners and the speaker rows. `utterance.origin` (`human` or `evra`) exists but nothing writes or reads it. | Evra must become a speaker of its own, or its ideas would be filed as another person's promises. |
| Stopped answers are left out of the chat's history, and the question goes with them. | A reply cut off is kept as far as it was said, and the owner's words are kept even with no reply (§5.3). |
| My meetings leaves General answers out of its history, since they are not evidence. | Talk's partner and the planner read different histories (§6.3). |
| A question holds 2,000 characters. | About two minutes of speech. Talk needs a longer limit. |
| The My meetings planner takes about 3 s before any answer starts. | Planning every spoken turn would break the pace (§6.2). |
| Speech is cut after 0.4 s of silence. | Too quick to mean "I have finished" (§5.2). |
| A recording needs the mic and the PC's sound together. | Talk opens the mic alone, with its own small capture. |
| The Assistant's replies and questions share one slot, and a recording ends them. | Talk takes that slot for as long as it runs. |

## 4. Approaches

The first round offered a Solo page (A1), a mic and speaker button on the Assistant (A2), and a
page that can be talked over (A3). The owner replaced all three with Talk inside the Assistant.
Three choices were left inside that:

**How a chat becomes a note**
- **Copy the chat into a transcript (chosen, my call).** The writer, the check, the citations and
  every page that reads notes work as they are. It costs a second copy of the words and one new
  speaker.
- Teach the note writer to read chats. No copy, but every table, check and page that points at an
  utterance would need a second kind of source.
- Write a summary into the chat. The least work, but no citations, no promises, and not a note.

**How Talk answers from My meetings, and from the web**
- **Let the partner's own call ask for a lookup (chosen, my call).** Only turns that need the
  meetings or the web pay for them.
- Plan every turn, as typing does: about 3 s more on every turn, even "yes, go on".
- Search on every turn without a plan: fast, but it loses dates, people and lists.

**Which voice engine**
- **Pocket, with Kokoro as an optional download to try. (owner)** Measured on this PC while
  gemma4:12b was generating: from text to first sound, Pocket 0.59 s median and 0.83 s worst,
  Kokoro 1.35 s and 3.24 s.
- A voice on the GPU does not fit: about 2.4 GB is free beside gemma4:12b, and 0.3 GB once the
  search model is loaded.

## 5. The talk

### 5.1 What the owner sees

**Talk** sits beside Send. Pressing it is the only thing that turns the mic on. The box gives way
to the voice view, and the thread stays above it, each turn added as it is said.

```
  You    I think I should move the release to January.
  Evra   What gets worse if you do? Last time a delay cost you the pilot.

 ┌──────────────────────────────────────────────────────────────────┐
 │  ● Listening   ▂▅▃▂                      [My meetings | General]  │
 │  Microphone on: Headset (Jabra)                                  │
 │  Type instead…                                        [ End talk ]│
 └──────────────────────────────────────────────────────────────────┘

 │  … Thinking                                         [ Skip  Esc ] │
 │  … Looking through your meetings                    [ Skip  Esc ] │
 │  … Searching the web                                [ Skip  Esc ] │
 │  ◖ Speaking    Microphone ignored              [ Stop speaking Esc ] │
```

- State is a word and a shape, never colour alone, and is announced to screen readers.
- **Esc** or the button cuts Evra off while it thinks or speaks, and it listens again at once.
  While it listens Esc does nothing, so a talk is never ended by accident.
- **Typing during a talk** is one more turn: Evra answers it aloud. **End talk** returns to the
  ordinary box in the same chat.
- The mic goes off when the owner ends the talk, opens another chat or page, starts a recording,
  or closes Evra, and after **two minutes** without speech, with a line saying why. *(my call)*
  Minimising the window does not end a talk.
- With no AI model set up, Talk is not shown. The first press with no voice downloaded offers the
  download (§7) and turns no mic on.
- The exact look is drawn as a mockup for the owner before the window is built.

### 5.2 One turn

1. **Listening.** The chosen microphone, 16 kHz, through the same speech detection recordings use.
   Each stretch of speech is transcribed as soon as it closes (0.4 s of silence).
2. **Finished?** *(my call, tuned by measurement)* After 0.7 s of silence when the words so far end
   like a sentence; after 1.6 s when they end on a comma, a joining word ("and", "because", "so")
   or a filler ("um"). Speech in between carries the turn on. Several stretches make one turn.
3. **Thinking.** The turn is stored and sent to the model, streamed.
4. **Speaking.** The reply is cut into pieces: a first clause of at least 8 characters, then whole
   sentences. Each piece is cleaned (§5.3), spoken, and played in order, the next one being made
   while the last plays. Microphone sound is thrown away from the first piece until 0.3 s after
   the last sample has left the speaker, and speech detection starts afresh.
   When the owner asks to be reminded, code answers instead, from the time it set (chat tasks
   design §5).
5. Listening again.

**If the owner speaks again before the answer's first sound** *(my call)*, the reply is dropped and
the new words join the same turn, so a turn ended too early costs nothing. Evra waits to hear whether
the sound had words in it; a cough or a door changes nothing. The same holds while it looks
something up, once "Let me look" has been said.

A turn holds up to 8,000 characters (about nine minutes); at the limit Evra answers what it has.
Sound with no words in it adds no turn.

Estimate in General: 0.7 s to notice the end + 0.59 s to the first sound = about 1.3 s, with the
transcript ready inside the 0.7 s. After an unfinished-sounding sentence, about 2.2 s. Neither has
been measured end to end yet.

### 5.3 What is said, and what is kept

The chat shows and keeps the model's text. Only the spoken copy changes: markdown, links and
citation marks go, and numbers, decimals, times, percentages, money and years are written as
words, because Pocket misreads "12.5%" and "5:30". This is our own small module, no new package.

When the owner cuts Evra off, the message keeps the pieces that had started playing and nothing
after them, marked "Cut off". It stays in the conversation, so Evra knows what was heard.
If they skip it before any sound, the message is "Skipped", with no text, and the owner's own words
stay in the conversation: Evra still knows what they said. *(my call)*

Evra's lines always come from the model's text, never from the microphone.

### 5.4 Long talks, and what else can run

- Folding old turns into the chat's summary takes a model call. In a talk it runs while Evra is
  speaking, so the owner never waits for it. If they speak first, it stops and is tried later.
- Talk is refused, with the usual reasons, while a recording runs, a note is being written, or
  another chat is being answered. While Talk runs, other questions and "Write again" are refused.
- **Record always wins:** it ends the talk, as it ends a reply today, and then records. *(my call)*
- The model is warmed as Talk opens and kept loaded for five minutes after the last turn.

## 6. What Evra says

### 6.1 The partner

Talk has instructions of its own (A27), in both modes. First draft:

> You are {name}, thinking something through with the owner, out loud. They hear you; they do not
> read you.
> - One to three short sentences. No lists, no headings, no symbols. Start with a short clause.
> - Work on their thinking, not on a finished answer. Ask one question at a time, the one that
>   would change most.
> - Push back when a reason is weak, a cost is missing or two things they said do not fit. Say
>   plainly what you doubt and why. Agree only when you do, and say what convinced you.
> - Never open with praise, and never repeat what they said back to them.
> - An idea of yours is a suggestion: "You could…". Never say they decided or promised something
>   they did not.
> - Never say you have saved, set or sent anything.
> - If you do not know, say so. Never invent names, numbers, dates or sources.
> - When they ask for a plain answer or a summary, give it, with no question after it.

Replies are at most 160 tokens.

### 6.2 General and My meetings

Talk uses the Assistant's own switch, which stays in view and can be moved during a talk. **(owner)**
A setting says which side Talk starts in, **General** by default **(owner)**. If the owner moved
the switch by hand since opening the chat, their pick wins over the setting. *(my call)*

**General.** A27 answers from what the model knows. When **Web answers** is on in Settings, Talk uses
it too **(owner)**:

1. A27 gets one more rule: when the turn needs recent, changing or checkable facts, or names a link,
   answer only `[web]`. Every other reply is as fast as before, since nothing is planned for it.
2. Evra says "Let me look that up." and the state shows "Searching the web". A rewritten search
   (below) runs through the same sources as a typed question, and the answer is written from what
   they found, in one or two spoken sentences. The sources are shown in the chat, not read out.
3. If nothing could be read, Evra says so and answers from what it knows.

**Evra writes the search, not the owner. (owner)** The words said are rarely good search words
("so how old is he, anyway?"). Today the call that writes the search (A22) sees only the last
message, so a follow-up is searched without its subject. In Talk and in typed chats alike:

- It reads the recent conversation and first writes the question out in full ("How old is Arthur
  Mensch, the head of Mistral AI?"), then searches made to find that answer: the subject by its full
  name, the year when it matters, no filler, and one search for each separate fact.
- **If what was found does not hold the answer, it tries once more** with a new search, told what
  the first one was and what it found. The writer of the answer asks for this before its first word,
  so a good first search costs nothing extra. Then Evra answers, or says plainly what it could not
  find. A second try adds about 3 s, and both share today's limit of 20 s. *(my call: once)*
- The chat shows the searches made, under the answer.
- **A meeting's words must not leave the PC.** The rewriting never sees My meetings answers. Code
  then drops any search holding a name or number that is in this chat's My meetings answers but in
  neither the owner's own words nor a web source.

A web answer starts after about **5 s** (estimate: 3.7 s median to a typed one's first word). With Web
answers off, nothing touches the network, and Evra says when a question needs fresher facts than it
has. As when typing, My meetings never uses the web.

**My meetings.** Two steps:

1. A27 with one more rule: when the turn needs a fact from the owner's meetings or documents,
   answer only `[look]` and the question written out in full ("What did Priya agree about the
   date?"). Otherwise it replies as in General, just as fast. Code asks for the
   lookup itself when a turn names a person Evra knows or uses a meeting word ("promised",
   "last week"), so a missed `[look]` cannot turn into an invented fact.
2. On a lookup Evra says "Let me look." and the state shows it. The question goes through the
   same plan, search and check as a typed one. The checked points go to the chat with their
   citations. A second call (A28) sees only those points and puts them into one or two spoken
   sentences, then one question. Code then checks that every name and number in what it says is in
   the points; if one is not, Evra speaks the points themselves. Nothing found is said plainly.

A lookup takes about **7 s** before the answer starts (estimate: a typed question takes 6 s median),
with "Let me look" after about 1.3 s. The other kinds of answer are spoken briefly and shown in
full: a list is counted and its first three rows said, and a question back is asked aloud.

### 6.3 What is stored, and who reads what *(my call)*

- A lookup's answer is one message holding both the words Evra spoke and the checked points. The
  window shows the words, then the points with their citations. Cutting Evra off shortens the
  words; the points stay, since they were found and checked.
- **The partner** (A27) reads the whole conversation in both modes, typed and spoken: from a lookup,
  the words spoken. The call that writes a web search does not see My meetings answers (§6.2). So moving the switch never makes it forget.
- **The planner and the check** keep today's rule: General answers, and Talk replies made without a
  lookup, are never evidence. The question written out in step 1 carries what "she" or "that"
  meant, so the planner does not need them.
- The note takes the words spoken, since those are what the owner agreed or disagreed with.

## 7. Voices

- **Pocket** is the voice engine **(owner)**: Kyutai Pocket TTS, int8, CC-BY-4.0, on the processor,
  in a worker process of its own like speech recognition's. 98 MB to download, offered on the first
  Talk or in Settings, checked against pinned SHA-256s, credited in About and the licence register.
- **Four voices, and the user switches between them in Settings (owner)**: the CC0 voices of
  `kyutai/tts-voices` `voice-zero/`, read by LibriVox volunteers. The owner heard all four and kept
  all four. They run at nearly the same speed (first clause 0.27–0.39 s median). One is about 8 dB
  quieter than the loudest, so Evra evens out their loudness. Voice 1 is the one a new install
  starts with. *(my call)* Settings gives them plain names, not the readers' names; the readers are
  credited. A new choice is used from Evra's next reply on, with nothing more to download.
- The sample recordings in the model's archive are never unpacked or shipped, and nothing in Evra
  offers to copy a voice.
- **Settings → Talk** has two choices: *Talk starts in* (General or My meetings) and *Voice*, a list
  with a **play button** on each **(owner)** that says one fixed sentence. Playing is refused
  during a recording or a talk.
- **Kokoro** is under "Try another voice engine", as an experiment **(owner)**: Apache-2.0, 126 MB,
  downloaded only when asked for, removable, never the default. One voice, `af_heart`. Its line
  says it is slower and can skip words.
  - It reads from a word list and silently skips what is missing: "makes", "wants", "decisions",
    "that's", "what's", most names and all digits. Numbers as words and opened-out contractions
    ("that is") fix part of it. Other missing words are still skipped. The chat shows every word.
  - Its archive holds `espeak-ng-data`, which comes from a GPL project. Evra unpacks only listed
    files, so it never reaches the disk's model folder. The licence of its word list still has to
    pass the licence gate; if it fails, Kokoro is left out and the owner is told.
  - **2027-01-02: it failed, so Kokoro is left out** (DECISIONS "Kokoro is left out").
- If the chosen voice is missing, Talk uses the first Pocket voice.

## 8. From a chat to a note

Ending a talk shows, in the thread: **"Talk ended · 12 min · Write the note"**. Ignoring it does
nothing. It stays available from the chat's head for any saved chat that has a talk in it. For a
"Don't save this chat" chat it is not offered, since the note would save it. *(my call)*

### 8.1 The copy

- "Write the note" makes a `meeting` with mode `solo` and template `solo`, linked to the chat, with
  the chat's title. The whole chat is copied, typed and spoken, since it is one conversation.
  *(my call)*
- Each message becomes lines cut at sentence ends (about 40 words at most). The owner's are
  channel 0, origin `human`; Evra's channel 1, origin `evra`. Each line keeps its message's id.
- Skipped, failed and removed answers are left out; the owner's words before them are kept.
- The note's date is the day of the chat's first talk, and updating the note does not move it. A due
  phrase ("by Friday") is read from the day its own line was said, not from the note's date.
  *(my call)*
- Times are the conversation's own clock: a spoken line lasts as long as it did, a typed one as
  long as it would take to say, and a gap counts at most 2 s. So a chat spread over days does not
  look like a long meeting to the part that splits long calls.
- One chat has one note. After more talk the button says "Update the note", which replaces the
  lines and writes the note again. Ticked items keep their state as they do on a rewrite today.
- Deleting the chat keeps the note. When a meeting is deleted, lines copied from answers that used
  it are emptied and note points citing them go, as chat answers already do.

### 8.2 Evra as a speaker

A line of origin `evra` is labelled "Evra" everywhere: transcript, prompts, citations. A `solo`
meeting has two speakers, You and Evra, no "with" control, and its own version of A0 saying who
they are. An item's
owner is You, or a person the owner said will do it for them (chat tasks design §5); never Evra.

### 8.3 The note

Template `solo`: Summary · What you were working out · Where you got to · Decisions · Next steps ·
Open questions · **Evra's suggestions (not agreed)**.

### 8.4 Suggestions are not decisions **(owner)**

The prompt asks for it, and code enforces it:

1. A decision or a next step must cite at least one of the owner's lines. One resting on Evra's
   lines alone goes to "Evra's suggestions".
2. When the owner's cited lines do not support it by themselves, the idea came from Evra. It then
   needs a later line of the owner's, and a yes/no check (A29) reads Evra's line and the owner's
   next three turns: did they clearly agree? Only a clear yes keeps it. "Maybe", "I'll think about
   it", "interesting", changing the subject, or a failed check all mean no.
3. Any other point resting only on Evra's lines must stand in "Evra's suggestions" too.

Elsewhere: My meetings never uses Evra's lines or that section as evidence, so a suggestion cannot
come back later as a fact. An agreed next step appears in Promises as the owner's. One
already saved during the chat is not listed twice (chat tasks design §7).

## 9. When something goes wrong

| What | What the owner gets |
| --- | --- |
| The mic is missing, busy or blocked | Talk does not start; the same message and fix recordings give |
| The mic disappears during a talk | One try to reopen it, then the talk ends and says so |
| No speaker, or the voice fails | The reply is shown as text, the view says it could not speak, and the talk goes on |
| Speech recognition fails on a stretch | "I didn't catch that", shown and not spoken; it listens again |
| Ollama stops, or a reply fails | The usual message in the chat; after two in a row the talk ends |
| Evra closes or crashes | Every finished turn is already stored |

Logs carry states, counts and seconds. Never words, titles or audio.

## 10. How we will know it works

No test uses a microphone. A made-up owner, spoken by a different voice, is fed in as if it were one.

- **Speed** (`tools/bakeoff_talk.py`, gemma4:12b, 20 turns): General median at most 2 s and worst at
  most 3 s from the end of speech to first sound; "Let me look" in the same; a lookup's answer
  median at most 8 s. Cut off to silence: at most 0.2 s.
- **Turn-taking:** 20 turns with thinking pauses of up to 1.2 s: at most 2 cut short.
- **The partner** (24 made-up turns): at least 95% of replies within 60 words; none opening with
  praise; at least 10 of 12 planted weak reasons challenged. Read by hand as well.
- **My meetings** (20 turns, 10 needing a lookup): 10 of 10 looked up, at most 2 of the others.
- **The web** (20 turns with Web answers on, 10 needing it): at least 9 looked up, at most 1 of the
  others; an answer starts within 6 s median. No name or number that appears only in a planted
  meeting answer is ever in a request.
- **Searches written by Evra** (24 follow-ups, typed and spoken, whose subject is only in an earlier
  turn): the subject is in the search for at least 22; the answer is right for more of them than
  with today's A22. The 24 questions of `tools/bakeoff_web.py` do no worse than today.
- **Suggestions** (12 made-up talks, 24 planted suggestions, 12 agreed to and 12 not): **none** of
  the 12 not agreed becomes a decision or a next step; at least 9 of the 12 agreed do.
- The voice process's memory is measured beside gemma4:12b and the search model.
- The owner makes the last check, on their own microphone, with speakers and with headphones.

## 11. Build order

Each stage is usable, and measured before the next.

1. The voice worker, Pocket, spoken text, Settings → Talk with play buttons.
2. Talk in General: the view, the turn, cut off, the partner, then Web answers.
3. Talk in My meetings.
4. The note, and tasks said in a talk.
5. Kokoro, to try.

`documents-answers` should be merged first: stage 3 uses the plan and search it changes, and it
already uses the name A26.

## 12. Left to the builder

Module and event names, the migration's exact columns, thread layout, the wording of A28, A29, the new A22,
the spoken web answer and the solo A0, piece lengths, and the pause lengths once measured. If making a whole piece before
playing it misses the 2 s target, the voice worker may send its sound in parts.
