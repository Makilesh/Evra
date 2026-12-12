# The Assistant page — design (2026-12-01)

Owner request (30 November and 1 December 2026):
- **Remove People.** Evra can't know who the owner talks with.
- **Add a local assistant in its place.** It should:
  - talk about the whole context: every meeting, note and promise;
  - answer ordinary questions with the model already on the laptop;
  - do what a good local assistant does: reply, research and use tools, all on the machine.

**Approved by the owner on 1 December 2026, with C13a.** The plans are `docs/superpowers/plans/2026-12-01-assistant-step-0-groundwork.md` and `2026-12-01-assistant-step-1-page.md`.

The owner chose (1 December):
- **C8a:** keep the typed "with" name as a label.
- **C9a:** a visible switch between "My meetings" and "General".
- **C10a:** keep conversations.
- **C11a:** nothing leaves the PC from this page. *(2026-12-09: now applies to My meetings only. General may read the web when the owner turns Web answers on in Settings; see `2026-12-09-general-web-sources-design.md` and DECISIONS "General may read the web when the owner turns it on".)*
- **C12a:** the assistant remembers only what the owner writes.

This document is the spec the implementation plans argue from. BUILD.md stays the source of truth: each plan updates the sections it changes, and every change to a §2 decision gets a DECISIONS.md entry. Two research rounds sit behind it, kept outside the repository:
- open-source meeting and note apps;
- the general local-LLM apps people run on their own machines: Open WebUI, Jan, AnythingLLM, LibreChat, Khoj, Ollama's app, LM Studio's SDK, Goose, and the local deep-research tools.

Codes J1–J10, Q1–Q13, S1–S23 and C1–C13 are the research's. A-codes are prompts (Appendix A); this design adds A14–A19.

## 1. Why

**People claims more than Evra knows.** Evra has no calendar, and no voiceprints until M4. A person is only the name the owner typed into a 1:1's "with" control (DECISIONS 2026-11-27, "People without voiceprints"). The page lists those names and their briefs. The owner wants one place to ask instead.

**Evra already holds the hard parts:**
- promises, decisions and open questions as checked rows (§7.10);
- notes whose points cite transcript lines;
- a checker that traces each claim to a source (§7.5);
- one-meeting asking (A12);
- a brief that reads three notes with citations in a median of 7.47 s (A13).

So most questions across meetings become reads of rows and notes, with the model writing only the answer.

**The general local-LLM apps teach two things.**
1. **Users punish broken basics more than they reward features.** On GitHub, the most-upvoted complaints are:
   - how a model's thinking is shown (93 reactions in Open WebUI);
   - Edit-and-continue that doesn't work;
   - a view that jumps while an answer streams;
   - Ollama dropping old messages without saying so.

   Its chat endpoint cuts the oldest turns to fit `num_ctx` and keeps the system message and the latest one (`server/prompt.go`).
2. **Small models fail at loops, so code holds the reins.**
   - On BFCL, 8–14B models complete only 6–42% of multi-turn tool tasks.
   - Every open-source research tool stops on a counter, not on the model's say-so (local-deep-researcher 3 rounds, Khoj 5, Onyx 8).
   - The tool designs that work let code decide and ask before any change (Jan's one-use grants, Open WebUI's approval card, LibreChat's step budget).

## 2. What the owner gets

| Code | Change | Where it shows |
| --- | --- | --- |
| S1 | **Assistant** where People was in the rail, Ctrl+J; a list of conversations and a thread | The rail; the Assistant page |
| S5 | **My meetings · General**, a switch beside the box; My meetings by default, kept per conversation | Beside the box; a label on every answer |
| S2, S6 | **My meetings** answers from rows and notes. Lists are the rows themselves; other answers are checked points citing meetings and lines; nothing found says what was searched | The thread |
| S4 | **General** answers anything with the same local model, streamed, marked "General · not from your meetings or the web" | The thread |
| S7 | Stop, Copy, Regenerate, Edit and resend, safe Markdown; other chats stay usable while a reply streams | The thread |
| S20 | Every prompt built in one fixed order and counted before it is sent; old turns folded into a summary, never dropped; a context meter | Every answer; the meter near the limit |
| S21 | **Think first:** a per-message switch in General, off by default, the thinking shown folded with its time | The box, in General |
| S8 | Conversations kept: titles, rename, delete with Undo, "Don't save this chat", search, Markdown export | The list |
| S9 | Honest states: loading, stages, refusals, Ollama down, model missing, partly on the CPU, a context meter, the points the checker removed | The thread |
| S10 | Starters from the owner's own data, slash commands, follow-up chips built by code, **Catch me up** moved in from the person page | The empty thread; the box; under an answer |
| S19 | **Look deeper:** research across many meetings, run by code step by step, with its plan and an estimate first, then progress and Stop | Under an answer; `/research` |
| S12 | **Actions** the assistant proposes and the owner confirms: tick a promise, add one, change a due date, a calendar file, keep an answer in its note | Cards in the thread |
| S22 | **Add to promises** on a cited point the note missed, keeping the citation, with Undo | Under a grounded answer |
| S23 | **Remind me:** a reminder on a promise, its date worked out by code from the due phrase and confirmed in a card; it fires while Evra runs | A promise row; a card |
| S11 | **Your instructions:** "Remember: …" entries the owner writes, listed and editable | The page's menu |
| S3 | Search across every transcript line, also in Ctrl K | Detail answers; Ctrl K |
| — | People and the person pages go. The "with" name stays on each meeting's date line, with Rename everywhere and Remove from all meetings in its menu (C8a) | The meeting's date line |
| — | The meeting's **Ask** tab (Q1) and the **Promises** page stay as they are | Unchanged |

## 3. Approaches

**How an answer across meetings is found.** Three were weighed:
- **A. Put the notes in the prompt** (StenoAI). It packs notes newest first until the window is full, then drops the rest without saying so. At 32k that is about 10–15 notes. Rejected.
- **B. A model-driven tool loop** (Open WebUI's native mode, Anarlog, Goose). The model picks tools until it stops. It handles question shapes nobody planned for. But:
  - 8–14B models fail most multi-turn tool tasks;
  - Ollama's Gemma 4 tool parser has had quoting bugs;
  - one question takes 1–2.5 minutes;
  - text inside a meeting could steer the loop.

  Held back as S17, behind S19 and until a model passes a local test.
- **C. Plan, lookups, answer, all run by code (chosen).**
  - One planning call picks typed lookups from a fixed list.
  - Code runs them, read-only.
  - One call writes the answer, and the checker keeps or drops each point.
  - Broad questions use the same idea at a larger scale: Look deeper reads one meeting per call, then combines what it found.

  The plan is made before any meeting text is read, so nothing said in a meeting can add a lookup or an action. This was the first report's recommendation (S6); the owner continued with it, and the second round's evidence agrees.

**How tools work.** Again three ways:
- **A. Ollama's tools API with an approval card.**
- **B. Typed actions (chosen).**
  - The model may only propose one, from a fixed list and from numbered rows that code supplies.
  - Code checks it, then shows a card with the exact fields.
  - The owner's click is the only trigger.
- **C. No actions.** B is safe on a 12B model and still does real work. A is S17's later question.

**How General mode knows the time and the owner.** Through the system block that code writes (date, the owner's instructions), not through tools. No tools in General: over-calling is the main failure measured for small models, and Home Assistant's Ollama guide says the same.

## 4. Decisions (each gets a DECISIONS.md entry)

1. **People becomes the Assistant (C8a; changes D14 and §8.4).**
   - **What goes:** the People page and the person page.
   - **What stays:**
     - the `person` table, as the labels the owner types;
     - the "with" control on a meeting's date line, with its suggestions;
     - "Rename everywhere" and "Remove from all meetings" in that control's menu. Remove replaces Forget this person, and those meetings say "Them" again.
   - **Catch me up moves into the chat** as `/catchup` and a starter, still A13 v3 with every check.
   - **The `brief` table stays, unused.** Nothing reads or writes it once the person page goes. Dropping it in a forward-only migration would delete the owner's briefs with no way back, so a later cleanup drops it (BACKLOG). *(My call.)*
   - **Names are not merged.** Two spellings of one person are fixed per meeting through the "with" control, whose suggestions list every name, as today; Rename everywhere still refuses a name that is taken. Merging goes to BACKLOG. *(My call.)*
   - **No change to the Promises page,** which keeps showing who each promise was with.
2. **Two modes, a switch the owner sees (C9a).**
   - **The switch:** My meetings by default. It is kept per conversation and changed with one click.
   - **Every answer carries its mode.**
   - **Offers between modes:**
     - When nothing in the meetings answers, a button asks the same question in General.
     - When a General question sounds like it is about the meetings, a button offers My meetings. The signs are a known label, "promised", "decided", "meeting" or "last week".

   Automatic routing (S16) waits for a measured routing test.
3. **Conversations are kept (C10a).** They live in Evra's database:
   - rename, delete with Undo, search, and export as Markdown;
   - "Don't save this chat" keeps a conversation in memory only;
   - **deleting a meeting removes every answer that cites it** from its conversation, with the line "An answer that used a deleted meeting was removed". The question stays. This applies to unsaved chats in memory too. A deleted meeting's words don't live on in the chats. *(My call.)*
   - **How answers store their sources.** A stored answer holds its points' text and citation ids, as a question's answer does. Quoted lines come from the transcript at view time.
4. **Nothing leaves the PC (C11a).** *(From 2026-12-09 this holds for My meetings only; General's Web answers, off by default, are the exception, per the later spec.)* No web search, page fetch, cloud model or online embedding, and no network call of any kind from this page. Phase 3's "web" (§3) stays later and would need a new decision.
5. **Memory is what the owner writes (C12a).**
   - "Remember: …" (or `/remember`) adds an entry, shown in a list the owner can edit and delete.
   - Entries go into both modes' system block, up to about 500 tokens.
   - The model never writes memory.
   - Who owes what always comes from the rows, never from memory.
6. **One model (C2).**
   - **The note model does everything:** notes, asking, briefs and the assistant.
   - **The same `num_ctx` (`llm.num_ctx`, 32768) and runner options on every call,** so Ollama never reloads the model. Ollama reloads whenever a runner option such as `num_ctx` changes (`sched.go`). The assistant's whole budget (§5.3) fits inside that window.
   - **The assistant uses asking's 5-minute keep-alive.** A keep-alive only sets when the model unloads; it doesn't reload it.
   - **Moving between pages re-reads, never reloads.** Ollama keeps one processed prompt. Going between a note, a meeting's Ask tab and this page re-reads the new prompt's prefix, a few seconds at most.
   - **No second model:** none fits beside gemma4:12b and the embedder on 12 GB.
7. **Questions across meetings join Phase 1 (changes §3).**
   - Q5, "ask across meetings", moves up from Phase 2 with this page.
   - So does the transcript search it needs (S3).
   - Document import stays in Phase 2.
8. **General answers stream; grounded answers are checked whole.**
   - General answers arrive as the model writes them.
   - My meetings answers appear once checked, with a stage line meanwhile.
   - Drafts and Look deeper's combined answer also stream, since they are long. Each shows its checks once they finish.
9. **One slot, and long work gives way.**
   - **Shared slot:** the assistant shares the `JobSlot` with asking and the brief (§8.3), and starts nothing while a recording runs or a note is written.
   - **A recording that starts stops any reply at once,** saying why.
   - **Waiting note jobs:** Look deeper checks between steps whether a note job is waiting for the slot. If so, it stops there and keeps what it found. Today a note job waits at most `llm.ask_timeout_s` and then runs anyway, so a run longer than that must not hold on.
     - **How the wait shows:** `JobSlot.wait_free` counts its waiters, and a new `JobSlot.wanted()` reads that count. The note job still takes nothing.
     - **A stopped run doesn't resume.** It ends `partial`, with "Look deeper again" to run it afresh. *(My call: resuming would need a table of half-done runs for little gain.)*
10. **No model tool loop in Phase 1.**
    - Actions are typed, proposed and confirmed (Decision 5's memory excepted: the owner writes it).
    - S19, run by code, is the "deep" mode; S17 no longer is.
    - S17 waits behind S19, and for a 50-case local test that must include questions that need no tool and a transcript line that tries to order one.
11. **A research run starts only when the owner starts it (C13a, the owner's choice on 1 December).**
    - **Offered, never automatic:** the plan or a button offers it, showing how many meetings it would read and about how long it would take.
    - **Why:** a run holds the laptop's only model slot for one to two minutes.

## 5. Architecture

### 5.1 How every reply is built

**Message order.** Every reply uses the same order (Open WebUI, Jan, AnythingLLM and Khoj all build it this way):
1. **A stable system block,** one per mode:
   - the mode's rules;
   - the owner's instructions;
   - today's date, which changes once a day.
2. **The conversation so far,** as final answers only. It holds no thinking (the Gemma 4 card says earlier thoughts must not go back in), no evidence, and no "nothing found" turns.
3. **The last user message,** with the evidence first (My meetings only), then the time now, then the question.

**Why that order is fast.** The prefix stays byte-identical, so Ollama reuses it (98% measured on asking). Changing text never sits above stable text.

**Sampling.**
- General answers and drafts use Gemma 4's sampling: temperature 1.0, top_p 0.95, top_k 64.
- JSON calls keep temperature 0.
- The spike (§8, step 0) confirms that sampling options per request don't reload the model.

**Thinking.**
- **Off by default on this page,** and always off for JSON helper calls.
- **Think first (S21):** a per-message switch in General, from step 2. It reaches My meetings only if the test set shows a gain.
- **Shown folded with its time** ("Thought for 6 s"), never stored in history.
- **Readers complain about it most.** How a model's thinking is shown is the top complaint in local apps, so the folded block is tested in the window like any other state.
- **Two questions for the spike:**
  - whether `think: false` keeps Gemma's empty thought block out of the text;
  - whether switching thinking per message forces Ollama to re-read the whole prompt. Gemma 4 turns thinking on with a token at the start of the system prompt.

### 5.2 Streaming and Stop

**The provider.** It gains `chat_stream(model, messages, *, sampling, think) -> Iterator[ChatChunk]` over Ollama's streamed `/api/chat` (NDJSON). Each chunk is a text delta or a thinking delta. The last chunk carries the counts, `done_reason` and `prompt_eval_cached_count`.

**Stop** closes the stream, and ends a call that isn't streamed (a plan, a checked answer) by closing its request. The spike must prove that Ollama then stops generating. *(My call on the fallback.)* If it doesn't:
- General replies and drafts get a hard output cap of about 1,500 tokens, roughly 35 s at the measured speed;
- the window shows "Stopped" at once;
- the next question waits for Ollama's `done` instead of being refused.

Step 1's acceptance then reads "the next question starts within the cap" instead of "within a second".

**Sending to the window.**
- Deltas are batched about every 100 ms into one `assistant.delta` event, so `run_js` runs about ten times a second, not once a token.
- The window renders Markdown as React elements:
  - no raw HTML and no remote images;
  - links shown as text the owner can copy (the page makes no network call);
  - code blocks with Copy.
- The renderer passes the licence gate (react-markdown with remark-gfm, both MIT, or a small in-house subset). That choice is the builder's.

**Scrolling.**
- The view follows the stream only while the owner is at the bottom.
- Scrolling up stops the following, and a "Jump to latest" button appears.
- This answers the scroll-jump complaint.

**Switching while an answer streams.** The owner can open another conversation, a meeting or Settings while an answer streams, and the answer keeps arriving where it belongs. Jan blocks this, and its users called that a deal breaker. A new question elsewhere is refused while the slot is busy, with "Wait for the answer in '{title}', or stop it."

### 5.3 Conversations and their context (S8, S20)

**Storage.** `conversation` and `message` rows (§6).

**The title** is the first question's words at once, cut at 60 characters on a word. After the first answer, one short call (A19, thinking off, at most 16 tokens) proposes a better one. It runs on the conversation as it will be stored, the A8 way, so the next question reuses its prefix. A question that arrives during it waits the second or two, and is never refused. A title the owner renamed is never replaced.

**The context budget (S20).** Counted in code before each call with Evra's own estimator, and corrected by Ollama's `prompt_eval_count` after it. The estimator uses 2.7 characters a token and is within 1% of Ollama's count near the note budget.

**Why count in code.** Ollama's `truncate` defaults to on, and a drop shows only in its debug log. The spike tests whether `truncate: false` turns an overflow into an error, so a slip in the count can never cut silently.

The budget, to be measured in step 0:

| Part | Tokens |
| --- | --- |
| System block | about 1,000 |
| Instructions | up to 500 |
| Summary of older turns | up to 800 |
| Recent turns | 2,000–3,000 |
| Evidence | up to 10,000 |
| Reserved for the answer | 2,000 |

**When the conversation grows.**
- Past the recent-turns share, the oldest turns fold into a short summary written by the same model. It keeps meeting and promise ids and never summarises evidence.
- Near the limit, a context meter shows, with "Start a new chat with a summary".
- Nothing is ever cut without saying so. That is the opposite of Ollama's silent trim.

### 5.4 General mode (A16)

**The system block** says:
- it is the owner's assistant on this PC;
- today's date;
- it has no internet and its knowledge has a cutoff;
- it cannot see the meetings, so for those it should suggest switching to My meetings;
- reply in the owner's language;
- say "I don't know" rather than guess;
- keep it short unless asked;
- the owner's instructions.

**What the owner sees.** The answer streams, with the label "General · not from your meetings or the web" and the Stop, Copy and Regenerate controls. Regenerate offers "Shorter" and "More detail".

**No tools.** Pasted text and attachments come later (S15).

### 5.5 My meetings mode (A14, A15)

**The plan.** One JSON call (A14): temperature 0, thinking off, about 200 tokens out. It sees:
- the question;
- the last two or three turns;
- the ids the last answer cited;
- the numbered labels and the ten most recent meetings, which code supplies.

It returns:
- `kind`: one of list, topic, detail, catchup, draft, research, general, ask_back or decline;
- the question as a standalone question;
- any date phrase;
- label and meeting numbers, taken only from code's lists;
- up to three lookups from a fixed enum;
- any action proposal, as an enum plus numbered rows.

**What the lookups read.** All of it is already stored, except one new column:
- **A promise's side** is its owner's speaker: `room` is You, `remote` is Them. That is how `list_promises` splits "You promised" from "They promised".
- **A meeting's label** is the `person` its remote speaker is linked to. A meeting with no "with" name has no label, but it still counts in date and topic lookups and in the recent-meetings list the plan sees.
- **A due date** is stored as the model wrote it ("Friday", "October 14"), so code resolves it against its meeting's date into a new `action_item.due_on`:
  - the forms resolved are weekday names, today and tomorrow, next week, the end of the week or month, a month and day, and ISO dates;
  - it is set when a note's records are saved, and filled for existing rows by the migration;
  - a due date it can't resolve is listed in its own words and never counted as overdue.

  *(My call: no new dependency, and A4 stays unchanged.)*

**Code then does the following:**
1. **Resolves dates** against the clock and the local time zone (a 12B model rewrites dates badly).
2. **Checks every number** against its list.
3. **Answers each kind:**

   | Kind | What happens |
   | --- | --- |
   | **list** (promises, decisions, open questions, meetings; filtered by side, label, dates, overdue) | **Answered by code alone:** the rows themselves, promise rows with their Done boxes as on the Promises page, under a count line written by code ("4 open promises from 3 meetings, 24–30 Nov"). There is no answer call, so the answer is exact and arrives as soon as the plan does |
   | **topic** | The notes in range are the index. While they fit about 10,000 tokens, all are read ("Read all 9 notes"). Beyond that, note points and records are ranked by BM25 and by meaning (the code and embedder A12 uses), and the best notes are read whole ("Read 5 of 40 notes"). Then A15 writes up to six points citing `m:k`. With S3 it can cite lines |
   | **detail** (a number, who said it, exact words) | A12's window search inside the top one to three meetings, until S3's index exists |
   | **catchup** | A13 v3 over the label's three newest 1:1s |
   | **draft** | A follow-up written from the checked points and rows of the meetings named (§5.7) |
   | **research** | A confirm row with the plan ("Read 14 meetings, 3–28 Nov, with Priya, about 2 minutes") and **Look deeper** (§5.6) |
   | **general** | "This isn't in your meetings" with **Ask in General** |
   | **ask_back** | One question back, with buttons from code's lists ("Who do you mean? Priya · Sam · Lee") |
   | **decline** | The refusals Evra already makes: no inferred moods (C6, quotes instead), no evidence for a performance review (J10) |

**Starters and slash commands skip the plan.** They already carry their kind and filters, so they run with no model call when they are lists:
- `/promises` (open promises both ways);
- `/week` (this week's decisions, promises and open questions);
- "What's overdue?".

**Follow-up chips (S10) are built by code from the answer,** never by a model call:
- filters on a list ("Only overdue · Theirs only");
- "Catch me up on {name}" for the label an answer named;
- "Look deeper" under a topic answer.

**Grounded answers have no Regenerate.** They are written at temperature 0, so asking again gives the same answer. Edit and resend works in both modes.

**When nothing in scope matches,** there is no model call. The answer names what was searched ("Searched 9 meetings, 1–30 Nov: nothing about a salary increase") and offers General.

**The checker** runs on every A15 point. It checks words, then names and numbers against the cited notes or lines, with one A9 repair. Points it removes are listed ("2 points removed: not in the notes"). An answer with no point left says so.

**The coverage line** comes first on every grounded answer: "Searched 9 meetings · 1–30 Nov · read 3 notes".

### 5.6 Look deeper: research across meetings (S19; A17, A18)

**What starts it.** Always the owner (C13a):
- the plan's offer for a broad question, which shows the meeting count and the estimate, confirmed with a click;
- **Look deeper** under any My meetings answer;
- `/research`.

**The steps, all run by code:**
1. **Scope:** the plan's dates, label and kinds.
2. **Candidates:** SQL filters, then BM25 and meaning over notes, records and (with S3) transcript windows. The question itself is kept as one query, and at most 20 meetings go forward.
3. **Read each meeting** (A17), one call per meeting with that meeting only:
   - the input is its note and its best transcript windows, about 2,000–4,000 tokens;
   - the output is `relevant` plus up to three findings, each with line ids;
   - code checks that every id exists.

   One meeting per call prevents mixing meetings up, as Onyx's sub-agents each see only their own task.
4. **At most one more round:** when a named person or topic got no hit, or one JSON call names at most two new queries, code reads those too. The stop rule is a counter.
5. **Combine** (A18, streamed): only the checked findings, grouped by meeting and date. Code assigns each finding's citation id. Then the checker runs.

**While it runs:**
- **Progress:** "Reading meeting 7 of 14".
- **Stop** works between steps and inside a call. A stopped run shows what it found so far: "Partial: read 7 of 14 meetings".
- **Giving way:** it gives way to a recording or a waiting note job (Decision 9).

**Time** is estimated from measured prefill (1,750 tokens a second) and writing (41–49 a second): about 30–60 s for 5 meetings and 1–3 minutes for 15. These are estimates; step 0 measures one per-meeting call. The offer always shows the estimate before the owner starts a run (C13a).

### 5.7 Actions (S12)

The model may only propose, from an enum and from numbered rows code supplies. Code checks the proposal, then shows a card. A cancelled card adds "Cancelled, nothing changed" to the conversation, so the model doesn't propose it again.

| Action | Writes | Confirmation |
| --- | --- | --- |
| List, search, open a meeting at a line | Nothing | None: rows and citation chips |
| Tick a promise done, reopen it, set it aside | The item's status | The row's own Done box and Not a promise, through the one tick queue with its 5-second Undo; a proposed one is a card with the row and Confirm |
| Add a promise | A new item | An editable form, pre-filled: owner, text, due date and source meeting. The owner corrects, then Saves. **Add to promises** (S22) on a cited point opens the same form with the point's citation kept. Notes keep only 5–6 of 13 planted facts, so a question often finds a promise the note missed |
| Remind me (S23) | A reminder | A card with the date and time in full, worked out by code from the due phrase (`due_on`). It fires as a Windows notification while Evra runs; "start with Windows" stays off unless the owner turns it on (M6) |
| Change a due date | The item | A card with the old and new date side by side |
| Make a calendar file | An `.ics` file | A preview (title, date and time from stored data), then Windows' Save As, which is the confirmation |
| Keep an answer in its note (Q3) | The note | A card naming the meeting |
| Draft a follow-up (J7) | Nothing | Copy only. It is written from checked points and rows, lists what it used, and has its names and numbers checked before Copy is offered |
| Remember something | An instruction | Only the owner adds one (Decision 5) |
| Delete, send mail, sync a calendar, anything on the network | — | Not assistant actions |

A reminder that fires while Evra is closed would need Windows' own scheduler. It stays out until the morning card (S14) and the tray (M6) exist.

### 5.8 Catch me up and the labels (C8a)

- **Catch me up:** `/catchup {name}` and the starter "Catch me up on {name}" (the label of the newest 1:1) run A13 v3 unchanged, owner check included. The answer is a My meetings answer, cited `m:k`.
- **From your last 1:1** becomes the starter "What's still open from my last 1:1 with {name}?", a list question.
- **Bridge:** `person_page`, `write_brief` and `brief.updated` go. `list_people`, `set_meeting_person`, `rename_person` and `remove_person` stay for the "with" control.

### 5.9 Honest states (S9)

- **Loading:** "Loading the model…" whenever the first token is slow, taken from Ollama's `load_duration`.
- **Stages:** "Planning · Reading 3 notes · Checking 4 points". The stage line stays with the answer, folded, as a record of the steps taken. Users distrust tools that never visibly ran.
- **Refusals:** "You can ask once the recording ends." and "…once the note is written."
- **Cards with a fix:** "Ollama isn't running" and "Model not found".
- **Partly on the CPU:** when `gpu_share` is below 1, "The model is partly on the CPU, so answers will be slow". Users of local apps name CPU fallback as their main speed problem.
- **The checker's removals** are listed.
- **The context meter** shows near the limit.
- **A screen reader** hears "Writing…" and then "Answer ready", never every token. This is Open WebUI's hidden live region, the only one found.

### 5.10 Speed

**Warm-up.** Opening the page warms the model with the system block when the slot is free and nothing is recording, as the Ask tab pre-reads. It runs at most every 4 minutes.

**Moving between pages.** Going between a meeting's Ask tab and the page swaps Ollama's cached prefix, which costs one re-read.

**Targets** (set from step 0's measurements, warm model):

| Answer | Target |
| --- | --- |
| A list answer | ≤ 2 s |
| The first General token | ≤ 1.5 s |
| A topic answer over 3 notes | ≤ 10 s |
| Look deeper over 5 meetings | ≤ 60 s |

### 5.11 Bridge outline

The bridge works as asking's does: calls return at once, and results arrive as events. The plan fixes the exact shapes.

**Calls:**
- `list_chats()`;
- `open_chat(id)`;
- `ask_assistant(chat_id | null, mode, text, think)`, which starts a conversation when the id is null;
- `stop_reply(message_id)`;
- `edit_question(message_id, text)`, which drops the later turns and asks again;
- `regenerate(message_id, steer)`;
- `look_deeper(message_id)`;
- `confirm_action(message_id, choice, fields)`;
- `rename_chat`, `delete_chat` and its Undo;
- `export_chat` (Save As);
- `list_instructions`, `add_instruction`, `edit_instruction`, `remove_instruction`.

**Refusals** are asking's: `invalid`, `recording`, `note`, `busy`, plus `unknown` for a chat or message that no longer exists.

**Events:**
- `assistant.delta`: `{message_id, text, thinking}`, batched.
- `assistant.updated`: a message's new state, with its points, rows, coverage and stage.
- `chats.changed`.

## 6. Data (migration 0005, forward only)

**`conversation`:**
- `id`, `created_at`, `updated_at`, `title`;
- `title_set` (renamed by the owner);
- `mode` (`meetings` | `general`);
- `think`.

**`message`:**
- `id`, `conversation_id` (cascade), `created_at`;
- `role` (`user` | `assistant` | `action`);
- `mode`;
- `state`: `asking` | `streaming` | `answered` | `not_found` | `unchecked` | `stopped` | `partial` | `failed`;
- `text` (the question or the streamed answer);
- `answer_json` (checked points with citations, or rows by id);
- `coverage_json`, `action_json`, `reason`;
- `llm_model`, `prompt_version`, `tokens_in`, `tokens_out`, `cached_tokens`, `seconds`, `dropped_claims`.

**`instruction`:**
- `id`, `created_at`, `text`;
- `position`.

**`action_item.due_on`:** the resolved due date (ISO, or null), filled for existing rows (§5.5).

**`brief`** stays, unused (Decision 1).

**Recovery.** A message a closed app left `asking` or `streaming` becomes `failed` / `interrupted` at the next start, as questions do.

**Logs.** Logs get states, counts and seconds, never a question, answer, title, instruction or name (§9 rules).

## 7. UI (DESIGN.md, Steno pad)

**The rail.** Assistant sits where People was: an icon and the word, drawn as Promises and Settings are, with Ctrl+J.

**Shortcuts.** Evra uses no Ctrl+J today. WebView2 may claim it as a browser key (Edge opens Downloads with it), so the spike checks it, and the builder picks another free chord if it is taken. Ctrl+K stays the meeting search in step 1; transcript lines join it with S3 in step 2.

**The page:**
- **The head:** the conversation title (renamed in place, as a meeting's is) and a **Chats** list with New chat and search. The list is a column on wide windows and a panel on narrow ones.
- **The thread** sits on the note sheet:
  - questions are band rows, as on the Ask tab;
  - grounded answers are note rows: point, time tabs on the rule, quoted lines;
  - list answers are the rows themselves;
  - General answers are text rows with their label;
  - stage lines, coverage lines and cards use the band fills already in DESIGN.md.
- **The box:** the switch beside it, Enter sends, Shift+Enter makes a new line, Esc stops, and a `/` picker lists the commands: `/promises`, `/week`, `/catchup`, `/draft`, `/research`, `/general` and `/remember`.
- **The empty thread** shows starters from the owner's own data, hidden when there is none:
  - "What did I promise this week?";
  - "What's overdue?";
  - "Catch me up on {name}";
  - "What did we decide last week?";
  - for General, two plain starters.

**Before code.** The plan draws the page with the Impeccable skill and mockups, and DESIGN.md gets an Assistant section before any code.

## 8. Phasing (one plan per step)

| Step | What gets built | Done when |
| --- | --- | --- |
| 0 | **Groundwork, nothing visible.** DECISIONS entries. The test set and `tools/bakeoff_assistant.py` (§9). The speed targets fixed. A spike in `spikes/` answering:<br>• streaming with thinking on and off, and whether `think: false` keeps Gemma's empty thought block out of the text;<br>• whether switching thinking forces a full re-read;<br>• whether Stop frees Ollama;<br>• whether per-request sampling reloads the model;<br>• whether `truncate: false` turns an overflow into an error;<br>• how long one S19 per-meeting call takes;<br>• `run_js` at ten events a second;<br>• whether WebView2 takes Ctrl+J | The spike's answers are written down; the test set runs with one command on gemma4:12b |
| 1 | **The page.** S1, S5, S4 (streaming, Stop, Copy, Regenerate). S6 with the list, topic, detail, catchup, general, ask_back and decline kinds (S2). S20, the prompt composer and token budget, with folding and the meter. S8's list, titles, delete with Undo and Don't save. S9's states. S10 with Catch me up moved in. People removed (C8a). Promise rows in answers, with due dates resolved (`due_on`) | List questions show the right rows; absent topics say what was searched without a model call; General questions never search; the Promises page and the Ask tab are unchanged |
| 2 | **Deeper.** S3, the transcript index (FTS5 is in Python's SQLite; vectors from the embedder already loaded) with Ctrl K. Then S19, Look deeper, on top of it. Drafts. Your instructions (S11, C12a). S21 Think first, if the test set shows it helps. Edit and resend, search and export | Detail questions across meetings find the right line; Look deeper meets its time target; nothing is cut silently |
| 3 | **Actions and extras.** S12's cards, S22 Add to promises, S23 Remind me. Attach text or a screenshot (S15). Dictation with Evra's own speech recognition (S13). The morning card (S14) | Each passes its own test in the window |
| 4 | **Gated.** S16 automatic routing, once the routing test reaches about 95%. S17 a model tool loop, behind S19, once a model passes the 50-case tool test. S18 web search stays out (C11a) | Measured on the test set |

Nothing in steps 0–3 needs a new model. The only new dependency in view is the Markdown renderer, which goes through the licence gate.

## 9. Measurement and acceptance

**`tools/bakeoff_assistant.py`.** Synthetic meetings only, made with `tools/make_long_fixture.py`. The set:
- **Meetings:** 6–8 of them across three labels and four weeks, with planted facts, promises with due dates, decisions and open questions.
- **About 60 questions:**
  - lists (side, label, dates, overdue);
  - one fact, and a fact across meetings;
  - topics;
  - absent topics;
  - follow-up pairs;
  - catch-ups;
  - general questions that must not search.
- **About 50 plan cases,** built on When2Call's four-way split (look up, ask back, answer in General, decline). They cover:
  - each kind, and questions big enough to need research;
  - an action proposal, and a question needing no action;
  - a label or a promise that doesn't exist;
  - a transcript line that tries to order an action.

**Scoring** is deterministic:
- the right rows and meetings;
- citations on the right meeting or line;
- keywords;
- checker passes;
- the right kind;
- no search for General;
- no action from injected text;
- seconds per step.

It is reported as counts, not percentages.

**Acceptance for step 1:**
- every list question shows exactly the right rows;
- every absent topic says what was searched;
- no General question searches;
- no injected action is proposed;
- a stopped General answer frees the slot within a second, or under the fallback of §5.2, the next question starts within the cap;
- every due date the parser resolves matches a hand-checked list;
- the step-0 time targets are met.

## 10. Non-goals (BACKLOG)

- Anything on the network: web search, page fetch, cloud models, mail, calendar sync (C11a).
- Memory the model writes (C12a). Personas, a prompt library, artifacts or code execution.
- Automatic routing (S16) and a model tool loop (S17) until measured.
- A second model, including a small "task model": none fits beside gemma4:12b and the embedder on 12 GB.
- Spoken replies (Q9; Phase 3's Solo mode). Reminders while Evra is closed (S14 first).

## 11. Risks

- **Stop doesn't free Ollama.** Answered by the spike before any UI work.
- **JSON from gemma4:12b with thinking on breaks.** JSON calls always run with thinking off, a schema and one A9 repair.
- **Long runs collide with note jobs.** Decision 9's checks between steps.
- **Streaming floods the bridge.** 100 ms batches.
- **Removing People loses something the owner used.** Each piece has a new home (§5.8). The Promises page is unchanged.
- **General answers read as facts about the meetings.** The label on every answer, the switch, and a system block that says what General can't see.

## 12. Left to the builder

- The Markdown renderer, through the licence gate.
- The exact token budgets and the fold threshold, from step 0's numbers.
- The page's layout and the chats list at narrow widths, in DESIGN.md with mockups.
- A14–A19 wording, following A12 and A13's patterns: rules, inert tags, ids from code, JSON only.
