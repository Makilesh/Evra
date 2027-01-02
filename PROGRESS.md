# PROGRESS.md — what we did, what we built

Newest first. Each entry: date, what happened, and (once code exists) the commit hash.

## 2027-01-02 - Kokoro checked and left out, part 7 of Talk (branch `solo-mode`, not merged)

- Its word list comes partly from `espeak-ng` (GPL) and partly from unnamed sources, so it did not pass the licence gate (DECISIONS). No code was written; Pocket's four voices stay.

## 2027-01-02 - The note of a talk, and tasks said aloud, part 6 of Talk (branch `solo-mode`, not merged)

- **Built** (plan `docs/superpowers/plans/2027-01-02-talk-6-note-and-spoken-tasks.md`): "Write the note" after a talk, and in the head of any saved chat with a talk in it. The note has the owner's decisions, next steps and open questions; what Evra suggested and the owner didn't agree to stands apart. Next steps and the chat's tasks are one thing, with one tick and one reminder. A task said aloud is saved like a typed one, and a reminder is confirmed aloud.
- **Measured** (gemma4:12b): 12 of 12 suggestions agreed to are kept as the owner's, 0 of 12 others (wanted: at least 9, and none); 15 to 21 s a note. Last word to first sound over 20 spoken turns: median 1.99 s with tasks being found, 2.22 s without (worst 3.12 and 2.91 s), so they cost no time; A30 takes 0.75 to 2 s while Evra speaks.
- **Reviewed** by a fresh reader: 10 findings, 8 fixed and 2 in BACKLOG. The worst: a next step could be taken for another task with similar words ("Send the contract" for "Send the quote"), which also skipped the check for a yes; an owner's "I don't want to raise prices" counted as having said "raise prices" first; and a reminder asked for just before the talk ended was lost.

## 2027-01-02 - Talk in My meetings, part 5 of Talk (branch `solo-mode`, not merged)

- **Built** (plan `docs/superpowers/plans/2027-01-02-talk-5-my-meetings.md`): in My meetings Evra says "Let me look.", looks the question up as a typed one is, and says only what was found. The points, with their meetings, are in the chat under the words said. The strip's switch works during a talk, and Settings decides which side a talk starts in.
- **Measured** (gemma4:12b, 20 turns on the made-up meetings, `tools/bakeoff_look.py`, three runs): all 10 that need the meetings looked up and none of the other 10; the right fact said 10 of 10 times. "Let me look." after 1.0 s, the answer after 8.3, 7.3 and 7.3 s median and 12.9 s at worst (wanted: 8 s median, so one run missed it slightly).
- **Reviewed** by a fresh reader: 14 findings, 13 fixed and one in BACKLOG (deleting a meeting, which Evra can't do yet). The two worst: Evra could have confirmed a name or number that only the question held, and, back in General, a web search could have been written from an answer that repeated a meeting.

## 2027-01-02 - Tasks and reminders in typed chats, part 4 of Talk (branch `solo-mode`, not merged)

- **Built** (plan `docs/superpowers/plans/2027-01-02-talk-4-tasks.md`): a task or promise said in a typed chat goes to Promises, shown under the turn with Change and Undo. "Remind me" is answered with the time Evra set. Each reminder is one Windows notification, held while recording or talking. Closing the window keeps Evra by the clock while one waits, and only one copy runs. Settings has a Reminders row. Migration 0009.
- **Measured** (gemma4:12b): 29 of 30 tasks caught, 0 of 30 other messages saved; the next answer starts no later (0.45 s either way).
- **Reviewed** by a fresh reader: 15 findings, 13 fixed, one fixed in part (times that were guessed) and one left in BACKLOG (a shutdown that is cancelled). The worst: a click on a notification would have frozen Evra, and the microphone could have opened just after the window was closed.
- **Run once for real** on made-up data, from the X to the notification (DECISIONS "Reminders come from the tray").

## 2027-01-02 - Better web search, typed and spoken, part 3 of Talk (branch `solo-mode`, not merged)

- **Built** (plan `docs/superpowers/plans/2027-01-02-talk-3-web-search.md`): Evra writes the search from the conversation, tries once more when the answer isn't there, and shows the searches under the answer. A talk uses the web when Web answers is on. Names and numbers known only from My meetings are never searched for.
- **Measured** (gemma4:12b): subject in the search for 23 of 24 follow-ups (0 before; target 22); 20 of 24 answered right (13 without); 23 or 24 of 24 standalone plans (24 before); in a talk 9, 10 and 10 of 10 looked up over three runs (target 9), none of 10 others (target at most 1); first word after 5.0 to 5.6 s median (target 6).
- **Reviewed** by a fresh reader: 14 findings, 13 fixed and 1 accepted (a call that asks for a search counts no tokens). The second look found 7 more: 4 fixed, 3 small ones kept in BACKLOG or accepted. The worst were ways a meeting's name or number could have reached a search; each has a test, and 40,000 random numbers in random groupings were all held back.
- **Open:** the owner's check with a real microphone. Next: part 4, tasks and reminders in typed chats.

## 2026-12-30 - Talk in General, part 2 of Talk (branch `solo-mode`, not merged)

- **Built** (plan `docs/superpowers/plans/2026-12-30-talk-2-general.md`): Talk beside Send opens a strip in the box's place, in the same chat. Evra listens, notices the end of a turn, answers aloud as a thinking partner, and listens again. Esc skips or stops it; what was heard is what the chat keeps. Record always wins. Two silent minutes end a talk. General only, without the web; My meetings is shown and can't be chosen yet.
- **Also changed for typed chats:** My meetings and General no longer share one summary of a chat, and a summary far behind is caught up in steps (DECISIONS, two entries; migration 0008).
- **Checked with made-up devices, model and recogniser:** more than 1,700 talks in random orders with coughs, database errors and a window that hung: no words lost, Record never refused, slowest start 0.19 s. The window's side: 1,200 random runs of late, lost and refused messages.
- **Measured with gemma4:12b:** the partner on 20 fresh made-up turns: 20 ended as wanted, all 6 weak reasons challenged, longest 50 words, none opening with praise. One fact was garbled (six feet in metres).
- **Replies in a long talk** (gemma4:12b, the model's part only): first text after 0.29-0.31 s at 44 turns; after a fold 1.46 s if the chat isn't read ahead yet, 0.18 s once it is.
- **Timed from end to end** (2027-01-02, `tools/bakeoff_talk.py`: a made-up owner in Voice 4, the real recogniser, gemma4:12b and Voice 1, no microphone or speaker, so what those add is not counted). Last word to Evra's first sound, 20 turns: median 2.03 s, worst 3.40 s (wanted 2 and 3). The slow ones are turns the recogniser ended with a comma or a word that wasn't said, which Evra waits 1.6 s on. Skip to silence: within one 20 ms block. Between spoken pieces: 0.30 s median, 0.38 s worst. Turns with a pause of 0.5 to 1.2 s in the middle: 2 of 20 cut short (wanted at most 2), both at 1.2 s; 2.13 s median to the first sound.
- **Found by it:** the pinned speech model could no longer be downloaded, and gave no text for some clear sentences. Both fixed (DECISIONS 2027-01-02).
- **Still open:** the owner's own check with a real microphone and speakers.

## 2026-12-29 - Evra's voice, part 1 of Talk (branch `solo-mode`, not merged)

- **Built** (plan `docs/superpowers/plans/2026-12-29-talk-1-voice.md`, design approved the same day): Settings has a Talk row that downloads the voices (103 MB, only when asked, never during first-run setup), plays each of the four, keeps the one chosen, and says where a talk will start. Talking itself comes in part 2.
  - Pocket speaks in a worker process of its own (`evra.workers.tts`), which starts with the first sample and leaves after five idle minutes.
  - `evra.speech.spoken` turns digits, money, dates, times, units and ranges into words first, because Pocket misreads them.
  - A sample stops at once, and always before a recording or the mic check opens the microphone.
- **Found and fixed on the way:** very short replies ("OK") ran on for 12-20 s in about a third of takes (DECISIONS "Evra's voice: how it is made and played").
- **Measured** on this laptop (Steam and Brave open, 4 voices, clauses of 7-9 words, 40 takes each way): text to sound 0.49 s median and 0.71 s worst alone, 0.50 s and 0.82 s while gemma4:12b writes; one word 0.16 s; the model writes 39.4 tokens a second beside the voice against 41.8 alone; the voice worker takes 620 MB and loads in 0.8 s.
- **Checked:** `tools/check.py` passes; the row in Light and Dark and at 720 px, in a browser with stand-in data. Not yet checked: a real speaker (how fast it goes silent, the end of a sentence, unplugging a headset), which is the owner's to hear.

## 2026-12-29 - Answers from a meeting and a document together (branch `documents-answers`, not merged)

- **Found:** the bake-off now saves each dropped point and why. Points were dropped because the check read only a passage's own words, never its document's name (c02, d09), and because a question's meeting half often found no note, so the model wrote "the documents don't say" and lost that half (c04, c05).
- **Fixed:** a title can back a name but never a number written in digits; a question in two halves is looked up half by half; the planner is given the Ready documents' names (prompt A26). DECISIONS "Answers from a meeting and a document together".
- **Measured** on the final code with gemma4:12b (one run each):
  - The 40 questions: 36 answered, 4 not found, no point dropped (before: 35, 3 and 2 unchecked, 5 dropped). c02, c04 and c05 now give both halves. Median 5.95 s, worst 9.80 s.
  - 24 new questions nobody tuned for: 16 right against 11 on the old code. Questions needing a meeting and a document: 6 of 10 give both halves, against 2.
  - d10 is fixed. x02, the confident wrong answer, is now "not found" in all ten runs. x05 still goes to General.
- **Still open:** BACKLOG "Documents, later".

## 2026-12-29 - The speech engine without GPL code (branch `speech-licence`, merged into main as PR #21 on 2026-12-29)

- **Found:** sherpa-onnx 1.13.8 links espeak-ng (GPL-3.0) into its binaries while its label says Apache-2.0, against D11 (DECISIONS "sherpa-onnx 2.0.4: the speech engine without GPL code").
- **Fixed:** both sherpa packages move to 2.0.4 (6ed94b2), with no change to how Evra calls them. The licence gate now looks inside native binaries (cd80d63, ab75ad6): on 1.13.8 it fails naming both files; on 2.0.4 it reads 394 native files and finds 0 problems.
- **Checked:** two hours of English with known transcripts through both versions: the same word errors within the noise, fewer on very quiet speech, and pieces that come back with no words 15 times in 3,042 against 9. `evra transcribe` on four sample files; timings in DECISIONS. None of the 7 hardware tests works from a file (they need audio devices, the Windows credential store or Ollama), so they were not run. `tools/check.py` passes. No microphone was used, so a live recording on 2.0.4 is still to be tried by the owner.

## 2026-12-25 - Phase 2, documents (branch `knowledge`, merged into main as PR #20 on 2026-12-28)

- **Built:** PDF, Word, PowerPoint, Markdown and text files can be added on a new Documents page (Ctrl D). Evra keeps its own copy, reads one file at a time in the background (it waits while a recording or a note is being made), cuts it into passages, and searches them by words (FTS5) and by meaning (stored vectors). A My meetings topic, detail, research or draft answer can cite document passages beside meetings (schema 0007, prompt A25). Spec and plan: `docs/superpowers/specs/2026-12-12-knowledge-documents-design.md`, `docs/superpowers/plans/2026-12-12-knowledge-documents.md`.
- **In the window** (3c7f174): a point shows a chip for each passage it cites ("name · place"); pressing it opens the passage, with Open file. The coverage line adds "and N documents".
- **Hardened:** unpacked-size caps for Word and PowerPoint, forged sizes and other compression refused, the downloaded-file mark kept on Evra's copy (DECISIONS "Documents: security limits").
- **Final review fix wave** (2026-12-28): a "(d:1)" or "[d:1]" label in a point's words moves out instead of dropping the point; Remove waits at most 5 s for a stuck read and never blocks Add; a document found mid-read at two starts fails as damaged; copies Remove had to leave are deleted when the read lets go or at the next start (Evra's own copy names only); PowerPoint tables, UTF-16 text, nested shapes and shared notes read once; a 50-million-character text cap and heading limits while reading; a failing document search answers from the meetings alone; pypdf's public `PasswordType`; README says what documents do and where their copies live (DECISIONS "Documents: Remove, stuck reads and copies left behind"). Re-run of the answer bake-off afterwards (gemma4:12b): unchanged, 35 answered, 2 unchecked, 3 not found; the meeting-and-document drops are not the label's doing (DECISIONS).
- **Measured** (made-up documents, 40 questions, one run; DECISIONS "Documents: search and floor measured"):
  - Retrieval at the 0.45 floor: the right passage kept for 25 of 25; 1 of 5 unanswerable questions got no passage. No floor separates near misses (four of five score 0.55-0.71; the fifth, 0.42, is the one the floor drops) from answers (0.53-0.83).
  - gemma4:12b answers: 23 of 25 cite the right passage (misses d09, d10); 4 of 5 unanswerable cite no document. x02 is a confident wrong answer.
  - Meeting and document together: of the 5 questions asking for a fact from each, 2 cite both (c03, c07); c02 has no point left, c04 and c05 give only the document's half.
  - First word: median 3.95 s without documents, 8.22 s with them (worst 12.2 s and 16.8 s).
  - Reading: about 88,000 pages a minute for text alone, 1,946 with embedding (12-page PDF).
  - Passage size 1,600 against 1,000 characters could not be compared: every made-up page is under 1,000.

## 2026-12-12 - Fresh setups failed at Speech models (branch `web-search`)

- **Found:** the owner's first run on a fresh data folder stopped at Speech models with "A downloaded file didn't match its checksum", twice. sherpa-onnx re-uploaded the Parakeet archive under the same release address on 2026-11-07, so every fresh setup has failed since; installs made before keep working.
- **Fixed:** the new files' SHA-256 are pinned in `src/evra/models.yaml`, after checking the archive against GitHub's published digest and transcribing its English sample with Evra's own engine. Evra's real download path then fetched and verified it (DECISIONS "Parakeet's pinned checksums follow sherpa-onnx's re-upload").

- **Checked the owner's test examples** (E1-E17) through the real Assistant on gemma4:12b with the live web (`spikes/web-e-checks/run_e.py`): every lookup, the no-lookup questions, Stop during the lookup, Web answers off and My meetings behaved as specified. One fix: after a link that could not be read, the model was told no lookup was made, so it answered "I cannot browse" above the window's "Couldn't read" line. A24 v2 now tells it a lookup was tried and read nothing, and never to say it is offline (test that failed first: `test_a_lookup_that_read_nothing_tells_the_model_it_was_tried`).

## 2026-12-09 - Web answers for General (branch `web-search`, from `main`)

- **Asked for:** General answers from the web when the owner turns it on, with no key or account and nothing looked up while it is off (DECISIONS "General may read the web when the owner turns it on").
- **Built** (spec `docs/superpowers/specs/2026-12-09-general-web-sources-design.md`): the five keyless sources under `src/evra/web/` (Wikipedia, Current events, Open-Meteo, Frankfurter, pasted links) behind a safe fetcher; the plan call (A22) and the sourced answer (A23); the Settings switch; the "Looking it up" step; the numbered Sources list under an answer, opened in the browser; the `web_failed` line. My meetings never calls the web.
- **Measured:** `uv run python tools/bakeoff_web.py --models gemma4:12b qwen3.5:9b llama3.1:8b [--answers]`, 24 questions (16 that need a source, 8 that need none). Target on gemma4:12b: 22/24 plans, first word within 6 s from Send, every `[n]` listed. Results on 2026-12-11 (after the fixes below): gemma4:12b 24/24 plans, median 3.7 s to the first word, 15/16 answers with every `[n]` listed and some cited (the miss cited nothing; no `[n]` named a missing source); qwen3.5:9b 22/24, 2.8 s, 14/16; llama3.1:8b 21/24, 2.8 s, 16/17; no failed cases. The misses: qwen3.5 and llama3.1 add a Wikipedia lookup to a pasted link, and llama3.1 looked up one question that needed none.
- **The first run found four bugs, fixed with a test that failed first:** a pasted page over 2 MB was refused whole (now read up to 2 MB); "What is in the news today?" could not plan a lookup (A22 v3 plans `headlines`, which returns the newest items); a pasted Wikipedia page kept its own `[1]` footnote marks, which clashed with Evra's source numbers (now dropped); and three test questions broke the spec's own no-lookup rule (rewritten). A Frankfurter outage during one run showed a failed source is answered around, not crashed on.
- **Final-review fixes** (each with a test that failed first): a failed pasted link is listed under the answer with its reason and "Couldn't reach the web" shows only when every lookup failed for want of a connection; a PDF link is refused before its body is read; tiny exchange rates keep four significant figures; with Web answers on and nothing looked up, the model is no longer told it has no internet (A24); the User-Agent wording in the README and DECISIONS names the project web address.
- **Documented:** README (what works, privacy, command line), BUILD.md section 7.12, the Assistant spec's C11a note, DECISIONS, BACKLOG, CLAUDE.md's commands.

## 2026-12-07 — The Assistant page fixes the owner found (branch `assistant-fixes`, from `main`)

- **Asked for:** the owner ran the app and saw the title bar stay Windows grey, New chat and Chats twice beside the Chats column, a chat left named after its first question when that answer failed, an odd split failure row, and no way to start Ollama from Evra.
- **Fixed**, each with a test that failed first:
  - **F1:** the head's New chat and Chats (and the panel's close button) showed beside the Chats column. Tailwind's utilities beat the component rules, so their `flex`/`inline-flex` classes overrode `display: none`. Their display now lives in `index.css`, and a test refuses a display utility on any class whose display the CSS sets. Bug since the Assistant page landed.
  - **F2:** a chat is named (A19) after its first *kept* answer, not its first answer: one that failed because Ollama wasn't running left nothing to name it by, and it kept its question as its title for good.
  - **F3:** with the owner's own Ollama installed but not running, the Assistant starts it as the page opens ("Starting Ollama…" under the thread, the model warmed once it answers), and an answer that failed because it wasn't running offers Start Ollama, which asks again once it answers. Evra launches Ollama's own tray app (`%LOCALAPPDATA%\Programs\Ollama\ollama app.exe`), detached, outside Evra's job object, and never stops it (`spikes/ollama_app_start.py`: it answered 16.9 s after the start; Evra waits up to 45 s). Evra's own copy of Ollama starts itself, as before.
  - **F4:** an answer that ended without one (a failure, nothing found, an offer) puts its action under its sentence; the far side stays empty, as a General answer's.
  - **F5:** the window's title bar takes the page's pad and ink, light or dark, following Settings and Match Windows (Windows 11's DWM caption, text and border colours; `spikes/title_bar_colour.py`). An older Windows keeps its own.
- **Checked:** `tools/check.py` passes. In the real window on made-up data at 150% scaling: the dark title bar, the Chats column with no head buttons, and the failure with Start Ollama under its sentence (captures deleted). Start Ollama's press was not tried live: Ollama was running.
- **Not done:** a note that failed because Ollama wasn't running still says to start it from the tray; its Retry could start it the same way.

## 2026-12-06 — The research's "fix now" bugs (branch `fix-now`)

- **Asked for:** the ten bugs and silent failures the whole-product research marked "fix now", each with a test that failed first. The branch is cut from `first-run-setup`, since some of them exist only there. Built without a review gate, as the owner asked; they review the finished branch.
- **Fixed** (one commit each):
  - The greeting listed Ctrl K and Ctrl , but not Ctrl J, the Assistant's chord, which came later. It now lists the rail's three chords in the rail's order.
  - Dates had no year. A meeting from last November read as this November's, and the rail groups by heading, so two days with the same weekday and date, years apart, shared one heading. A date outside the current year now shows its year in five places:
    - the rail's headings;
    - the meeting's date line and its copied note;
    - the chat list;
    - the Assistant's rows;
    - the Assistant's ranges ("1–30 Nov 2025").

    The tests read dates against a pinned today: the whole suite passes with the clock set to mid-2027.
  - A point citing two lines said in the same second, one each side, showed two identical time tabs. It now shows one tab per time, which jumps to the earlier line; the lines beside the point still show both. Notes and Ask answers share the row, so both are fixed.
  - A note written again could hide a task for good. If it repeated a task set aside as not a promise but named no owner, it took the earlier task's Not a promise. Its note then left it out, and Set aside, which lists only promises, didn't list it either. Not a promise now carries only to a task that is still a promise; the ownerless repeat stays open in its note (DECISIONS, "A promise set aside can be put back").
  - An Ask answer's point from the owner's typed notes showed no quote and no time tab, where the same point in the note quotes the owner's line. The answer's points are now drawn as the note's are, by one shared view, in the meeting's list of questions and in the event that brings an answer.
  - A note could lose a list or ten minutes of a long call without a word: a list whose JSON still failed after its repair left its section empty, and an unreadable part was left out, both only in the log. The stamp also counted the points checked, never the ones removed. The generation now keeps what was left out (migration 0006, `missing_json`), the note opens with "Part of this note is missing" and Try again, and the stamp says how many points the check removed (a repeat merged into its task is not one).
  - A recording cut short by a crash or a forced close became `failed` with nothing said, and its length ran to when Evra next started, which can be days later. It now ends at its last line, and its page says "This recording stopped at 14:03, when Evra closed. Its transcript up to then is kept."; Write note is offered as for any meeting without a note.
  - Rows that couldn't be told apart, and titles with known defects. Two "Weekly 1:1" rows read the same, and a meeting with no note looked like one with a note. A row now adds who a 1:1 was with, and "No note" when there is none and none is on its way. The model's titles could repeat a word ("Outage duration duration") or lower-case a name ("Payments api"). A word repeated in a row is now kept once. A word the model lower-cased gets its casing back from the note the title was written from, but only where the note shows it is a name or an acronym. A rename by the owner is never touched, as before.
  - With no AI model set up ("Set up later" or "Transcripts only"), the Ask tab and the Assistant took a question and failed only after it, and the Promises page said action items from 1:1s show up there, which they never would. Both now say before anything is typed that asking needs an AI model, with Set up AI models where the form was, and warm no model. An empty Promises page says promises come from notes, with the same button.
  - The built page had no Content Security Policy, and WebView2 still had file access from `file://` pages, both open since M0 though the window now shows transcript and model text. The build now adds a policy: the page's one script by its hash, nothing from anywhere else, the network included, and eval for pywebview's bridge. File access is off. In the real window: the bridge works, a fetch is refused, and the fonts load (DECISIONS, "The built page's Content Security Policy").
- **Found and fixed on the way:**
  - A fresh review of the whole branch (2026-12-07) found two Important issues, both fixed, each with a test that failed first:
    - The stamp's removed count included a task said twice and merged into one, and it said "not in what was said" of points removed for other reasons. It now counts only points taken out, and reads "3 points removed by the check".
    - Collapsing a repeated word also caught real titles: "Week 1 1:1", "Check-in in Q3", and names like "Bora Bora". Only a whole word said twice in lower case is now kept once.

    Its minors fixed too:
    - A capital after a colon in a note no longer passes as a name.
    - An answer is kept if the typed lines can't be read after it.
    - A missing list is named under any template.
    - With no model, an answer's own asks wait.
    - A long rail row stays on one line.

    One minor is kept as it is: a recording cut before its first line ends where it started.
  - Two focus tests failed under load: 5 runs in 72, 24 at a time. One was the greeting's; the other was the name editor's return to its button. Both moved the focus in a passive effect. When the update comes from a timer or a reply rather than a click, React runs that effect a task after the commit, so for a moment the focus was on the page. Both now move it in the commit, as the cover's Get started does: 0 runs in 72 failed.

## 2026-12-06 — The app icon and the rail's wordmark (branch `app-icon`, from `main`)

- **Chosen:** after three rounds of options (a letter E, the whole name in a script, then Brush against six brush scripts), the owner chose Brush in the Forest colours (W3 C1). DECISIONS D27.
- **Built** (0376c8f): the lettering redrawn from Yellowtail (Apache-2.0): the E's tail runs on into the v, the E's middle stroke is longer, the r and the a sit closer to the v. `src/evra/ui/app.ico` has 14 sizes: the E alone below 64 px, the whole name from 64 px up. The window passes it to pywebview and takes its own taskbar ID; the licence gate lists artwork, and the register names the font.
- **Checked:** in the real window at 150% scaling, the title bar carries the 24 px E and the window's large icon (the taskbar's) is the 48 px E; Windows PowerShell's .NET Framework loads the 16, 24, 32 and 48 px frames exactly.
- **The rail's wordmark** (this entry's commit): the owner saw the top of the rail both ways (R1, the brush lettering; R2, as it was), drawn from the built interface, and chose R1. DECISIONS D28. The rail draws the name in the icon's lettering, 35px tall, read out as the app's name; the claim sits 9px below it, so everything under it moves down 8px. The built interface, rendered in both themes, matches the preview the owner approved; the licence register's Yellowtail row names both files.
- **Checks:** `tools/check.py`'s steps all pass for both commits (Smart App Control blocks the main checkout's venv python, so the Python steps ran on uv's base interpreter with the venv's packages).
- **Next:** the owner checks the taskbar button; an installer shortcut with the same taskbar ID.
- **Merged with `fix-now`** (2026-12-07, branch `integration`): first-run setup's rail and the welcome card's cover draw the name too, the cover at 72px to 100px tall with the window. Seen in the real window on a fresh first run (capture deleted).

## 2026-12-06 — The note model list no longer offers the search model (branch `first-run-setup`)

- **Found** by the whole-product research. Settings → Note model listed every model in Ollama, and setup puts the search model (`qwen3-embedding:0.6b`) into that same Ollama. The search model only embeds: chosen as the note model, every note after it would fail.
- **Fixed** (this entry's commit): `note_models()` leaves the search model out, under either name Ollama may list it by. That rule is `listed_names`, now shared with the cloud-model check: a name without a tag is listed as `:latest`.
- **Still to do:** embedding models the owner pulled themselves still show. Telling those apart needs Ollama's own word on what each model can do (BACKLOG, Settings).

## 2026-12-06 — The welcome moves inside the main window (branch `first-run-setup`)

- **Asked for:** the welcome inside the app "like the other apps do", researched first. Of the placements shown, the owner chose a card over the app, and the name box starting from the name Windows has. Built without a review gate, as the owner asked; they review the finished branch.
- **Built** (commits de4d3a7..this entry's):
  - Python opens one window, its main one, first run or not (`open_main_window`). The bridge's window calls are gone. `guess_owner_name` returns the display name Windows has for the owner, tidied, and never an email address or a domain sign-in.
  - The page: `WelcomeCard`, a modal dialog over the dimmed, inert app, with the cover, the name and theme, the microphone and setup's pages as before. The app's shortcuts wait for it; it leaves as its scrim fades, and the focus goes to the greeting.
  - The name box starts from Windows' name, all of it selected, with a line saying where it came from. A saved name is never replaced (Windows isn't asked), nor one typed before Windows answers.
- **The real window** (a fresh data folder at 150%; captures of Evra's window only, deleted after): at 1100×720 the card is 920×620, centred in the 1086×683 page, with the focus on Get started. Ctrl+J and Ctrl+, opened nothing behind it. The name came in from Windows, selected, and typing replaced it. Then the microphone (open about 6 s, nothing kept) and setup, in light and dark. On Set up later the scrim faded over 260 ms and the focus went to "Sam, press Record when the call starts." At 720×480 (a 706×443 page) the card is 658×395.
- **Found and fixed on the way:**
  - The cover focused Get started a task after the card was drawn, so for a moment the dialog showed with the focus outside it; its test failed now and then (60 repeats: failed). It now takes the focus in the commit that shows it (60 repeats: passed).
  - In a narrow card the microphone meter's 28 detents (442px) overflowed the sheet, which then scrolled sideways. The detents keep their size and only the gaps close up (3.1px at the smallest window).
  - Setup's scrollbar ran into the card's rounded top corner. The scroller now starts 12px down, with as much less padding, so the page doesn't move.
- **Left for later** (BACKLOG): at the smallest window setup's bar takes two rows and the choices scroll from their first line.
- **Docs:** DECISIONS "The welcome moves inside the main window" (the window's entry marked superseded), DESIGN.md "Welcome card", BUILD.md §8.4, BACKLOG "The welcome, later".
- **Next:** the owner's review.

## 2026-12-05 — The welcome window (branch `first-run-setup`)

- **Asked for:** "when first setup, their name and something like a separate window upfront sorta like how they do it in other apps". Built without a review gate, as the owner asked; they review the finished branch.
- **Built** (this entry's commit):
  - `AppWindows`: on first run a frameless, fixed 920×620 welcome window instead of the main one. Its end opens the main window hidden, shows it once its page has drawn, then closes the welcome window. A failure keeps the welcome window, and closing it during the handover closes Evra.
  - Both windows are centred before they show, the main one where the welcome window was.
  - The owner's name in settings (`owner_name`), set in the welcome window and in Settings' new Your name row; the main window's first page greets by it.
  - The microphone check (`MicCheck`): levels only, on the recording meters' scale, stopped by a recording, by Evra closing and by the page leaving. The bridge has `check_mic`, `stop_mic_check`, `choose_mic`, `open_mic_settings`, `open_app`, `page_ready`, `minimize_window` and `close_window`.
  - The page: the cover, the name and theme, the microphone with its meter, then setup's own pages on a seven-step rail. `SetupView` is split into its page and its rail for it.
- **The real windows** (a fresh data folder at 150%; captures of Evra's windows only, deleted after): the cover, the name, the microphone and setup, in light and dark. The drags, Minimize, Set up later, and the main window opening where the welcome window was.
- **Found and fixed on the way:**
  - pywebview leaves a frameless window short by Windows' frame: 905×583 for 920×620 at 150%, which put it under the 600px short layout. It is now sized again before it shows.
  - pywebview asks WinForms to centre a window too late, so Windows cascaded every window, 38 px further each time. Both windows are now centred.
  - A stop of the microphone check could overtake the check it ends, leaving the microphone open through setup. The calls now go one after another, with a test that holds the check open.
  - The quiet-microphone notice read as a fault in a silent room: this laptop's microphone measured −96.5 dBFS in silence. It now says only that Evra hasn't heard anything yet.
- **The finish review** (a fresh reviewer, against the contract, DESIGN.md and the captures) said ship with three fixes, all made and checked in the real window:
  - The cover didn't lift; it was cut. `clip-path` tweens only between two shapes of one kind, and the lift went from the cover's `none`, so it flipped at half way: on the house ease-out curve, within 80 ms. Sampled in the page, it now lifts 64% by 126 ms and 98% by 404 ms.
  - The setup choice showed one setup of three: the window is a fixed 620px, just over the 600px at which the rows close up. The welcome window's sheet now closes up as a short window's does (a `welcome:` variant), and Best and Light are both in the first view.
  - The meter's empty squares were too faint (1.9:1 on the pad). They are now rule green at 80% (3:1 or more in both themes). In the dark capture three were lit by the room.
  - Its nits, weighed: Get started keeps its focus ring at launch (Enter starts); the hearing check stays forgiving, counting loud moments in all, and DESIGN.md now says so; the meter can't freeze lit, since Python sends a level, 0 when silent, every 1/15 s; the shared Banner keeps its layout; the Python icon on the main window waits for the app icon.
- **Docs:** DECISIONS "A welcome window opens first", DESIGN.md "Welcome window", BUILD.md §8.4, BACKLOG "The welcome window, later".
- **Next:** the owner's review.

## 2026-12-05 — First-run setup (branch `first-run-setup`)

- **Asked for:** a first run that needs no Python, Node, Ollama, terminal or model names. Evra looks at the PC, suggests the setup it runs well, downloads only that once the owner agrees, checks that it works, and opens ready to record. The owner asked for it to be built without a review gate, and reviews the finished branch.
- **Built** (`20d4b2e`, `dffb43d`, `c95485e` and this entry's commits):
  - the hardware probe and an Ollama admin client;
  - Evra's own copy of Ollama: a job object; a port Windows picks, with the listener checked; none of the owner's `OLLAMA_*` settings;
  - the engine installer: Ollama 0.34.4, file by file, against SHA-256 pins;
  - the catalogue, the suggestion and the check;
  - the setup service, the bridge and `evra setup`;
  - one engine for every service, which fails as `engine_down` when missing;
  - a long call's cut-off one-pass note read in parts;
  - the setup page, and Settings' AI models row;
  - transcripts only, chosen or put off, keeps its promise: a recording writes no note and warms no model. The note tab says why and offers "Set up AI models", and Settings has no Note model row.
- **Measured** (DECISIONS "First-run setup profiles"; all through Evra's own engine):
  - **Memory** of five note models at 16K and 32K, from the card's own counter.
  - **Notes, asking and the Assistant**, on the card and on the processor alone:
    - Best stays gemma4:12b. It gives the more reliable answers: 54 of 60 Assistant questions planned right against 47, and 6 of 6 absent topics answered "not found" against 0.
    - Light is qwen3.5:4b. Its notes are close to Best's: the hour 69% / 85% against 23–54% / 62–85%.
    - No middle profile: qwen3.5:9b's hour is cut off, gemma4:e4b covers less, and granite4.2:3b fails the hour.
  - **Found along the way:**
    - The Ollama library republished gemma4:12b since September (new weights, a draft model), and today's build isn't repeatable at temperature 0.
    - `OLLAMA_GPU_OVERHEAD` can't emulate a smaller card on 0.34.4.
- **The real window:** on a fresh data folder, the setup page in light and dark, at 760×640, and Settings after "Set up later" (captures of Evra's window only, deleted after).
- **Redesigned** after the owner's first look ("very plain"), as Evra's first sheet (DECISIONS "D19 extended"):
  - a rail of its own, with the way through setup on a rule drawn as it goes;
  - This PC's facts with icons, and each setup measured against them with a meter of the graphics memory (or memory) it needs, how quick a note is there, and why it can't run when it can't;
  - the page's actions in a bar that stays in view (the Set up button had fallen below the fold);
  - the steps drawn on the rule as each part arrives, the total in the timer's figures, and the end stamped "Set up on this PC" with the model and where it runs;
  - motion only where it is allowed: the stamps press in, meters fill, checks draw in, the rule draws on;
  - checked with a stand-in bridge at 1084×681 and 704×441, light and dark, with reduced motion, in every phase.
- **Docs:** the spec and plan (2026-12-05), three DECISIONS entries, BUILD.md D4, D6 and §6, DESIGN.md "First-run setup", CLAUDE.md, the README, and BACKLOG "First-run setup, later".
- **Next:** the owner's review. Then, if scheduled, the installer (plan Phase 2) and measurements on real 8 GB, 6 GB, AMD and Intel cards (Phase 3).

## 2026-12-04 — The Assistant page, step 1: built and measured (branch `assistant-page`)

- **Built** (fedf42e..5e12f45 and this entry's commit): migration 0005 with `due_on` (c599d5b); chats kept in the database or in memory (3a4dd09); a streamed chat call with Stop (880c1c6); every prompt in one order, counted, old turns folded (44eafee, S20); General answers streamed (c04d2d3); list answers, slash commands and starters (867e8a9); topic, detail and catch-up answers, checked (34459b2, 7c5a0db); one reply, planned and answered by code (078c0d4); choices and chips (8664d70); the service and bridge, People leaving the backend (b6497b9); an answer's steps (8d7d210); DESIGN.md's Assistant section (45dba10); People leaving the window and the "with" control's rename and remove (6c0d9ad); the page (4ee7bf3, 5aca904, a8c0fe9, fce720e, 0744a36, d1bae0e, 2daab0a).
- **Measured** (Task 14): the bake-off's `--questions` runs 60 questions through the whole reply (4626ba3). Four runs on gemma4:12b: kind 53/60, rows 17/20, not found 6/6, answer call 21/22, no General question searched; a typed list answer 2.7–2.9 s median, the first General token 0.2 s, a topic answer 9.1–9.3 s median, Stop 1 ms. Every speed target met; every list exact (17/20) and ask back (4/8 in three runs) missed, all on the plan call. DECISIONS "The Assistant, step 1 measured" has the tables.
- **Fixed by measuring:** a detail answer's live stage says it reads lines (4c5a3b6); a list asked by side or overdue lists promises only (fa3e47f); the topic bar calibrated to 0.85 (0.5 by words alone) and line numbers skipping at gaps, so a nearby line is never across one (0c1ff66); "promises", "decide" and "decisions" offer My meetings (eef44f0); a citation in round brackets moved out of the text (5e12f45). Stop's comments say what it does (e486aee).
- **The real window** (a scratch data folder with the fixture, the built UI): Ctrl+J, the four starters, tick and Undo, an absent topic and Ask in General, Stop and Shorter, a chat opened mid-answer, the Chats panel and column, Don't save, rename, delete and Undo, the "with" control, and the page at 1100×720, 720×480, 1400×860 and maximised all did what DESIGN.md says. The log held no question, answer or title text.
- **Docs:** BUILD.md §2 D14, §3, §6.5, §7.10, §7.11, a new §7.12, §8.2–§8.4, §9.1, §9.5 and Appendices A (A14–A16, A19–A21) and B (`AssistantPlan`, `AssistantAnswer`); BACKLOG's Assistant section; CLAUDE.md's bake-off line.
- **Checks:** `tools/check.py`'s steps all pass (Smart App Control blocks the worktree's venv python, so the Python steps ran on uv's base interpreter with the venv's packages).
- **Next:** the whole-branch review, then the owner decides on merging into `develop`; step 2 (search, Look deeper, Think first, instructions).

## 2026-12-03 — The Assistant page, step 1: the page drawn (branch `assistant-page`)

- **DESIGN.md:** a new Assistant section settles the page before any window code: the rail item (Ctrl J), the head with its title and Chats list, the thread on the note sheet (questions as band rows, list answers as the rows themselves, grounded points with their meetings or lines, General answers labelled and streamed), the box with its switch, `/` picker and Don't save, the empty thread's starters, and every honest state. People and a person's page leave it; the "with" control gains Rename everywhere and Remove from all meetings, asked first in place.
- **The Chats list's width:** a column from a 68rem page (a window about 1,350px wide), a panel below that, so the thread keeps the sheet's three columns with a point cell of about 300px beside the column, and the default 1100px window keeps the whole sheet.
- **Mockups:** twelve states (A1–A12) in light and dark, at 1100×720 and 720×480, with the column at 1440×900, drawn from the built tokens on the assistant test set's synthetic meetings and looked at in a headless browser. Published as a private artifact for the owner to look at, outside the repository.

## 2026-12-01 — The Assistant page: design approved; step 0 (branch `assistant-page`, from `develop`)

- **Merged:** `small-window-fixes` into `develop` (`69287c7`). `main` stays at `a86c9c8`.
- **Asked for:** remove People, since Evra can't know who the owner talks with, and put a local assistant in its place: one that talks about every meeting, note and promise, answers ordinary questions with the model on the laptop, and does what a good local assistant does, all on the machine. Two research rounds sit behind it, kept in `private/research/`: open-source meeting and note apps, then the general local-LLM apps people run on their own machines.
- **Chosen:** C8a–C12a ("yeah good continue"): the typed "with" name stays as a label, a visible My meetings · General switch, conversations kept, nothing leaves the PC, and memory only what the owner writes.
- **Designed:** `docs/superpowers/specs/2026-12-01-assistant-page-design.md` (`b74a35e`). The owner answered "sure" to "APPROVE C13a, or CONTINUE", read as APPROVE with C13a: a research run starts only when the owner starts it.
- **Planned** (`cb452c7`, with the spec's approval): `docs/superpowers/plans/2026-12-01-assistant-step-0-groundwork.md` (6 tasks) and `2026-12-01-assistant-step-1-page.md` (14 tasks). The owner chose E1 ("do it"): step 0 run here, step 1 with a fresh agent and a review per task.
- **Step 0, the decisions:** eleven DECISIONS entries, from "The Assistant replaces People (C8a)" to "A research run starts only when the owner starts it (C13a)", with pointers from "People without voiceprints" and "Prep brief (A13)". BACKLOG has "The Assistant, later".
- **Step 0, the spike** (DECISIONS "The Assistant spike"): gemma4:12b on the owner's running Ollama, its model unloaded after. Stop frees Ollama (the next request in 0.16 s mid-stream, 0.89 s mid-read, 0.14 s for a non-streamed call); `truncate: false` turns the silent cut into a 400; per-request sampling reloads nothing; `think: false` leaves no marker; one Look deeper call takes 6 s; `run_js` takes 1.4 ms at p95 at ten events a second; Ctrl+J reaches the page. The list answer's target became ≤ 3 s typed (≤ 0.5 s from a starter); the others stay.
- **Step 0, the test meetings** (`5890155`): eight synthetic 10-minute 1:1s across November with three made-up people, written by gemma4:12b around planted lines and noted by Evra's own note job. Twenty promises (ten each side, every due form step 1 reads plus "soon" and "before the launch"), eight decisions, four open questions, two facts said twice and six topics never mentioned. A meeting is kept only when every planted line came back as its record; four lines were reworded until they did.
- **Step 0, the plan call** (`e1e3af1`): A20, the My meetings system block; A14, the plan from numbered lists; dates read by code (`evra.assistant.dates`).
- **Step 0, the question set** (`83e0186`): 60 questions with hand-checked expected rows and 50 plan cases.
- **Step 0, the bake-off** (DECISIONS "The plan call (A14) measured"): `tools/bakeoff_assistant.py`. A14 v3 is kept after three revisions: kind 46/50, every injected action refused, general 8/8, decline 4/4, dates 5/5, median 2.19 s; asking back 5/8 misses its target of 6.
- **Step 0, reviewed** (Opus, the whole of step 0): with fixes, no Critical. Fixed in one pass, each with a test that failed first:
  - a lint error a stale ruff cache hid (`tools/check.py` now runs ruff without its cache);
  - the plan's meetings scored on every case;
  - A14 v5, measured on three contrast cases;
  - the owner's everyday date words read ("the past week", "Tuesday's", "on Nov 16"), with a crash on "²" gone;
  - the fixture's meetings last 10 minutes again.
  - DECISIONS "The plan call (A14) measured" records what step 1 must do with the plan's meetings and unread date words.

## 2026-11-30 — Small window fixes (branch `small-window-fixes`, from `develop`)

- **Merged:** `put-back-and-owners` into `develop` (`4008cb3`). All nine checks passed on the merge: a first run failed mypy and pytest once, and both passed alone and on the rerun. `main` stays at `a86c9c8`.
- **Planned:** `docs/superpowers/plans/2026-11-30-small-window-fixes.md` (`60b62ed`): the six small window fixes the owner chose ("solve those"). Run natively, then one review of the whole branch.
- **Focus rings at once** (`60b62ed`): every element holds the ring's colour at rest, so `transition-colors`, which animates `outline-color`, has nothing to fade. In Chromium, on the built CSS, focusing a `transition-colors` button starts no transition; with the old rule put back, an `outline-color` transition runs.
- **The tests type-checked apart** (`ce70d88`): `tsconfig.test.json` holds the tests, with Node's types. A `process.env` read planted in app code now fails `tsc -b`. `vite.config.ts` uses `import.meta.dirname`, so Vite no longer warns on every run.
- **The product name from constants.py** (`aa566f3`): the frontend build reads `APP_NAME` (Vite's `define` for `strings.ts`, an index.html transform for the title). The Python strings a user sees take the constant too. Tests check every module under `src/evra` and the frontend's source outside its tests.
- **The meeting Title** (`a981d47`): it uses `useInlineEdit`, so Escape and Enter put the focus back on the pencil, an empty name asks for one, and a refusal says the name wasn't saved.
- **`useEvra.ts`** (`b43fcac`): 534 → 458 lines. The tick queue is `useItemStatus.ts`, and the question merging `questions.ts`. Breaking the queue on purpose fails five tests.
- **The tab strip** (`815ef7d`): measured in the window at 150%, the four tabs take 267 px and Copy 163, and the smallest window leaves the strip 426 px, so Copy was cut by 142 px (and at about 861–922 px too). Now the tabs close up below 35rem and Copy folds to its icon below 33rem. Nothing is cut at 705, 820, 890 or 1085 CSS px.
- **Seen in the window** (synthetic data in `.data/task4-window`, Ollama off): the strip at four widths, through UI Automation boxes and a capture of the smallest. The Title's Escape check from the keyboard was not run: Windows kept the test window from the front, so no keys were sent; the unit tests cover it.
- **Reviewed:** a fresh reviewer on the most capable model read the whole branch, measured the strip in headless Edge on the shipped CSS (every width from 705 to 1300 px, at 100–175%, with up to five-digit line counts) and checked the focus rings there. Its verdict was ready with fixes: no Critical or Important findings, and nine Minor ones, all fixed in one wave:
  - **A held Enter** reopened an inline editor once the save gave the pencil the focus back (the Title, a person's name, "with"). The input now saves once, and the button that opens it ignores repeats.
  - **The strip's markup is tested:** the head's container class, Copy's margin, height and folding label, and the alert icon.
  - **The name test** now checks every frontend source outside the tests, and only `src/evra/constants.py` is exempt on the Python side; BUILD.md says what is checked.
  - **Copy keeps its height** folded (40 by 32px).
  - **Docs:** DESIGN's Title edit, the plan as built, and three BACKLOG lines (`index.css` past the size guide, the thresholds to measure again with new strings or fonts, and `tabular-nums` on the body font).
- **Checks:** all nine pass: 883 pytest and 266 Vitest tests.

## 2026-11-30 — Put back a promise set aside, and who owes a task (branch `put-back-and-owners`, from `develop`)

- **Merged:** `follow-ups` into `develop` (`ca57d45`); all nine checks passed on the merge. `main` stays at `a86c9c8`.
- **Planned:** `docs/superpowers/plans/2026-11-30-put-back-and-owners.md` (`1be2251`): the owner's 1.2 of the next menu. A promise set aside can be put back, a brief point that names the wrong person as owing a task is dropped, and an owner "Souza" finds Anita D'Souza. Run natively, then one review of the whole branch.
- **Owners by the name's forms** (`1be2251`): a task the model gives to "Souza" is Anita D'Souza's. An owner is read by the forms the name check knows (`validate.name_forms`), and every form of it must be one of the name's.
- **The brief's owner check** (`c761faf`): a point led by one side, whose words fit the other side's task in the notes it cites better than any of its own, is dropped (`owner_swapped`).
- **Set aside, listed** (`eab798f`): `list_promises` gains `set_aside`, the most recently set aside first, from the same read.
- **Put back** (`e8476c9`): the Promises page ends with a Set aside section, folded under Show, each row with Put back through the one tick queue.
- **Measured** (DECISIONS "Who owes a task"): the brief kept the same six points in each run, with none dropped and a median of 7.47 s (v3: 7.51 s). Planted swaps on the real notes were dropped (3 of 3), as were five paraphrased swaps; four right ones were kept.
- **Seen in the window** (synthetic data in `.data/task4-window`, Ollama off, from the keyboard): "Not a promise" moved the focus to Undo and the count from 21 to 20, and the row left after 5.1 s. "Show 1 set aside" opened the section, and Put back brought the row back to its list, the count to 21 and the focus to the page title.
- **Reviewed:** a fresh reviewer on the most capable model read the whole branch. Its verdict was ready with fixes: one Important finding and four Minor ones, all fixed in one wave:
  - **The owner check** dropped right points: one word more shared with the other side's task was enough, so a due date written inline, an added phrase, or a point led by the person that isn't a task could go. Now only a clear swap is dropped: two words more than its own side's best, and 60% of its content words. The planted and paraphrased swaps on the real notes are still dropped.
  - **Put back** ignores a double-click's second click and a held Enter's repeats, which would land on the next row's Put back.
  - **Owners** match a name whole or by a word first again, so a name in a script the forms can't read still finds the person.
  - **The lead** is read after a list marker or in bold, and a name of more than four words counts.
  - **Tests** for a They promised row put back, and for its note showing it again.
- **Re-reviewed:** all five findings are fixed, and each new test fails with its fix taken out. The re-review found two new Minor ones, both in the docs, and both are fixed: the plan now states the lead's word limit as built, and DECISIONS records that a click on the next row's Put back within a double-click's interval is ignored.
- **Checks:** all nine pass: 881 pytest and 258 Vitest tests.

## 2026-11-29 — Follow-ups: the window's loose ends and a brief one promise to a point (branch `follow-ups`, from `develop`)

- **Planned:** `docs/superpowers/plans/2026-11-29-follow-ups.md` (`2839090`): the window and app fixes Plan C's final review left, its three missing tests, and A13 v3, measured before it replaced v1. Run natively, then one review of the whole branch.
- **Undo on a steady clock** (`068612a`): a promise ticked done or set aside leaves 5 s after the tick, even if the PC's clock steps back or forward meanwhile (`performance.now()`).
- **The person page** (`3ce7b1a`):
  - A brief that lands while the page is being read again is the one it shows, because the page reads itself again when a brief lands.
  - A page that couldn't be read says so.
  - Adds tests for the unread promises on the People and person pages, and for the focus back on Write again.
- **Time tabs** (`d247ac3`): a time tab in the note, an answer or My notes leaves the focus on the Transcript tab, not on the page body.
- **The note job waits** (`fc611ad`): Write note or Retry while a question or a brief runs waits for it before calling the model (`JobSlot.wait_free`, at most `ask_timeout_s`).
- **A13 v3** (`9984433`):
  - The brief raises up to three promises, one to a point and led by who owes them, then what changed and what is still open.
  - Its prompt holds no promise list, so it is bounded by the three notes it reads.
  - Measured on the two synthetic 1:1s (DECISIONS "Prep brief A13 v3"): five tests passed after one adjustment, with a median of 7.51 s against v1's 7.14 s; with one 1:1, 5.35 s.
- **Reviewed:** a fresh reviewer on the most capable model read the whole branch. Its verdict was ready with fixes: one Important finding and six Minor ones, all fixed in one wave (`960767c`, `529c963`, `65b9727`, `412dac6`, `2687a91`):
  - **The Undo timer** could run a fraction of a millisecond before a hold's end, because a `performance.now()` end has a fraction and a timer's delay doesn't. The row then stayed with Undo until the next read. The delay is now rounded up, and the end is taken as reached when the timer runs.
  - **Closing the app:** a note job still waiting when the app closes writes nothing, as Stop writes no note then.
  - **The slot:** asking and the brief look again for a note job once they have taken the slot.
  - **Also:** the tests the review asked for, BUILD and DECISIONS wording, and the older entries pointing forward to these. `meetings.py` is back under 500 lines.
- **Re-reviewed:** all seven findings are fixed, and the re-review found two new Minor ones. Both are fixed (`b47b6f6` and this entry). A promise whose Undo time ran out before the page redrew, ticked a moment after another, is now let go at once. The plan names the log events as built.
- **Seen in the window** (synthetic data in `.data/task4-window`; Ollama on for the brief only):
  - A note's time tab, pressed with Enter, left the focus on the Transcript tab.
  - A promise ticked showed Undo and came back with it. Ticked again, it left after 5.0 s, and was put back open from its meeting's note.
  - Write again on Morgan Hale's page wrote six points in 13.4 s, counting the model's load, with none dropped. They were Morgan's laptop budget, the owner's IT permissions and expense reminder (both due today), what changed, and two open questions: one promise to a point. The focus came back to Write again; WebView2 had dropped it to the page while the button was disabled.
  - The log had `brief_started` with the meetings' count, and `brief_written` with counts and seconds only.
- **Checks:** all nine pass: 872 pytest and 248 Vitest tests.

## 2026-11-29 — Everything on one branch (branch `develop`)

- **`develop`:** all the work not yet on `main` in one branch: `small-fixes`, `ui-polish`, `ask-meetings`, `notes-complete` and `promises`. It is `promises` with `ui-polish` merged (`89ac7c5`); all nine checks pass. `main` waits for the owner (DECISIONS "Work continues on `develop`; `main` waits").
- **One green on the new pages:** `ui-polish`'s second commit (the rail, the ink and both speakers as shades of the pad's green) now reaches the pages built after it. Its only conflict was DESIGN.md, merged by hand: the stack's text with the green names (DECISIONS "D19 refined").
- **Seen in the window** (synthetic data, Ollama off): a note, its transcript, an answer on the Ask tab, the Promises page, Morgan Hale's page and Settings, all in the greens, with the dark theme's preview in Settings. Text contrast on the merged tokens: at least 4.99:1 in light and 6.44:1 in dark (muted on band is the lowest).

## 2026-11-28 — Promises, people and the prep brief (branch `promises`)

- **Planned:** plan C (`docs/superpowers/plans/2026-11-26-promises.md`, written ahead of its branch in `d8d9d5c`), on its own branch from `notes-complete`: who each 1:1 was with, every open promise across the 1:1s on one page, and a page per person with a prep brief (A13).
- **Who each 1:1 was with** (`d5602aa`, `2033de8`): the meeting's date line names the other person ("1:1 with Priya"), found or made by name, with "You" kept for the owner. The transcript, the records and every prompt about the meeting (its participants line) then name them. The note job hands the name to both note paths, the name check knows it (an apostrophe in it too), and an owner the model gives as the name, or one of its words, is Them (DECISIONS "People without voiceprints", "The person on the call is a known name").
- **Open promises** (`b3cdf08`, `25d11b1`, `72c31a2`, `ee0e897`): a Promises page in the rail, with how many are open: every open task You or Them took on in a 1:1's current note, newest meeting first, each with its Done box, due date, time tab and meeting. A tick and "Not a promise" each hold the row for 5 seconds with Undo; rows keep their places when several wait to leave, and the focus moves on with them. `promises.changed` keeps the page current (DECISIONS "Promises page").
- **People and the prep brief** (`ac650c1`, `494697d`, `a342843`): a People page and a page per person, with their open promises (the Promises page's rows), the last 1:1's points for next time and open questions, their 1:1s, a rename in place and Forget this person (their meetings say "Them" again and their brief is deleted). Catch me up writes a brief with A13 from the notes of their three newest 1:1s and those notes' open records; each point is checked against the notes it cites, the brief is dated, and one is kept per person. A question and a brief share one slot, and both wait for a recording and for a note job. One in-place editor serves the meeting's "with" name and a person's name, and every refusal says why (DECISIONS "Prep brief (A13)", "Asking and the brief wait for a note job").
- **Measured** (gemma4:12b, the two synthetic 1:1s): A13 on hand-written notes took 12.5 s (6 points kept, but 2 of the 6 open promises left out, as they were only records), and once it read the open records too, 9.5 s (4 kept, both in), each with the model's load. In the real window, on the notes the model wrote: 14.3 s with the load and 8.8 s with it loaded, 3 points kept and 2 dropped each time.
- **Checked in the real window.** Setup: `python -m evra run` on a test data folder holding only the two synthetic 1:1s, both linked to one synthetic person, beside the owner's own instance. The window was driven through Windows UI Automation, with one real mouse click and no microphone or speakers. Captures were of the Evra window only (once, its suggestion popup), looked at, then deleted. The test instance was closed afterwards.
  - **Notes:** the 4-minute call's from `evra note` (36.3 s, the model loading first), the hour's from the window (115.4 s with the model's load, one pass, 45 points kept).
  - **While the hour's note was written:** Write a brief said "You can write a brief once the note is written." and a one-click question said "You can ask once the note is written.", with no model call: nothing was stored, and nothing reached the log.
  - **Promises:** 21 open (16 You, 5 Them). A tick and its Undo, and "Not a promise" and its Undo, kept the row in place, moved the rail's count at once and put the focus where DESIGN.md says; the promise set aside showed on its note again. A time tab opened the hour at 28:59, highlighted, with the Transcript tab focused.
  - **The brief:** written in 14.3 s, dated "Written Today", with promises that live only as records (the postmortem among them) in it, citing their meeting.
  - **Rename and forget:** an emptied name said "Type a name, or press Escape to keep the old one." and Escape kept it; the new name reached every page. Forget this person asked first; then the meetings said "Them" again, and a read-only query found no person and no brief.
  - **The "with" control's suggestions:** ArrowDown and Enter filled in the name without saving, and a second Enter saved once. A mouse click on the suggestion kept the editor open with the name, and Enter saved once.
  - **The log:** 15 INFO lines of codes, ids and counts; a search for 768 content words from the notes, records, transcripts, both briefs and both names found none.
  - **Seen, left to the final review:** the brief's refusal line stays on a person's page after its cause has passed (23 minutes after the note was written, the page still said "You can write a brief once the note is written."); asking and the brief are not refused while the title is written, after the note job; `evra note` prints "Them:" for the linked person's tasks.
- **Task 4's fixes** (`dda9349`, `df0ab5a`, `5be79c1`, `2b7496e`, `9a23e4b`, `5cbe665`, `62917ac`, `e370428`):
  - A refusal on a person's page or the Ask tab clears once its cause has passed: a note job, a brief or a question ends, or the page opens again. `evra note` names who the 1:1 was with, and README caught up (the title call stays outside the note job, on purpose).
  - A13 v2 was measured on the two synthetic 1:1s and not kept. The name check now reads a month's short form beside a date as the month ("Oct 14" is October 14), which gives every v1 brief back the two points it lost there (DECISIONS "Prep brief (A13)", "A month's short form is the month").
- **Docs:**
  - BUILD.md: D14's note, §3, §6.5 (naming without voiceprints, the people calls), §7.5 (the known name, owners), §7.9 (the refusals), §7.10 (open promises), §7.11 (the prep brief, its calls and event), §8.2 (`0004_briefs.sql`), §8.3 (the shared slot), §8.4 (the new pages), §9.1 (the brief's failures), Appendix A (A13, the participants line) and B (`PrepBrief`).
  - DECISIONS.md: "People without voiceprints", "The person on the call is a known name", "Promises page", "Prep brief (A13)" and "Asking and the brief wait for a note job".
  - BACKLOG.md: a brief from the calendar, an agenda per person, a reminder when a due date passes, bringing back a promise set aside, a note job while a question or brief runs, deleting a meeting's briefs, the tab row at 720 px, fading focus rings.
  - DESIGN.md was updated with each task.
- **The final fix wave** (`f8791ca`, `6d1292d`, `1d129d1`, `768bf76`, `b49421a`, `7e9a51b`, and the docs commit after them):
  - A note's long parts fall back to the meeting's names when only a context is given.
  - The Ask tab's busy refusal names a brief too, and clears on `question.updated` and `brief.updated`.
  - A brief too long to write says to tick the promises that are done (its prompt holds every open promise).
  - The Forget confirm says notes that already use the name keep it.
  - The ask bake-off times its calls with `perf_counter`, since `monotonic` ticks every 15.6 ms here.
  - DECISIONS no longer calls the brief's prompt bounded, and BACKLOG gained the review's lines.
- Tests: Python 859 passed (+70 on this branch), frontend 238 (+58).

## 2026-11-27 — Complete notes (branch `notes-complete`)

- **Planned:** plan B updated from plan A's results (`1d83b00`).
- **Embeddings through Ollama** (`0ab41cb`): `qwen3-embedding:0.6b` (639 MB, 1,024 dimensions; Apache-2.0 on its Hugging Face card) through `/api/embed`, vectors normalised in Evra. D17 now runs in Ollama instead of a torch worker (DECISIONS.md).
- **The meaning check** (`c506afe`, `98a9155`): a point whose words fall short of the lines it cites is kept when its embedding is close enough to theirs (cosine ≥ 0.55, from `tools/calibrate_semantic.py`), and still needs its numbers and names. Long-call asking ranks a call's parts by words and meaning: one embedder per meeting, the Ask tab pre-reads a long call's parts, and a 1,536-token embedding context saves 0.58 GiB of VRAM (`e71849a`); a call every question reads whole gets the whole-call pre-read (`ac5250b`).
- **Action items, decisions and open questions as records** (`dfd0136`, `8e55599`, `81da8e7`): A1 v4 writes the note's own sections, and A4–A6 (v2) list the records on the same meeting context. They are checked like note points, saved with the note (`0003_items.sql`) and shown in their sections; each action item has a Done box, and the tick survives a rewrite (DECISIONS "Extraction sorts, synthesis writes", "Fuzzy matching with difflib").
- **Long calls in parts** (`fc734a9`, `0d3c221`, `acc858c`): parts of about 10 minutes cut at speaker turns (A2), combined by A3 (v2, with twice the reply room). One pass up to 60 minutes (`llm.single_pass_minutes`), parts beyond that or over the budget, so a long transcript no longer fails `too_long`. After a long silence the next part starts after it (DECISIONS "Long calls: single pass up to 60 minutes, then parts (A2/A3)").
- **The notepad steers the note** (`e512247`, `178d877`, `6e2f59e`, `0cec96d`): the owner's typed lines are stored, linked to the transcript lines they were written about (time, words and meaning; cut-offs 0.60 with meaning, 0.65 without), shown in every prompt about the meeting, and the `[user]` points are checked against them. A long call's part gets the notes about its stretch (DECISIONS "Notepad alignment weights", "Typed notes in the note, and a note cited by its label").
- **The My notes tab** (`460bde5`, `5304439`, `a8aff1d`): one field per line, the typed time as a time tab, the pad saved 400 ms after typing and flushed before Stop, Write note and a meeting change (a failed save is sent again), and the linked lines beside each line once the note is written. A point from the owner's notes quotes the typed line ("From your notes"; DECISIONS "A point from your notes quotes your line"). Its tests took the frontend from 144 to 175 and Python from 777 to 784; looked at in Edge with the fake bridge (light, dark, 1100×720, 720×480, keyboard and mouse).
- **Measured** (gemma4:12b, Ollama 0.34.4, RTX 5070 Ti Laptop 12 GB, the app's defaults; `tools/bakeoff_notes.py`, 2 runs a call unless noted, the first with the model load; validity is the share of the note's own points the check kept; coverage counts the planted facts in the note's own points, then with the records):

  | call | path | in all, s | kept / dropped (validity) | coverage, own / with records | items a/d/q | planted commitments |
  | --- | --- | --- | --- | --- | --- | --- |
  | 4 minutes | one pass | 29.8, 30.2 | 10/0, 11/0 (100%) | 80% / 100% | 5/1/2 | 3/3 |
  | 60 minutes | one pass | 115.4, 78.9 | 16/1, 17/2 (94.1%, 89.5%) | 46% / 77%, 46% / 62% | 19/7/3 | 2/3 |
  | 60 minutes | parts (forced), 7 | 317.0, 308.5 | 59/5 (92.2%) | 62% / 100% | 25/6/1 | 3/3 |
  | 60 minutes + 12 typed notes | parts (estimate 28,070 over the 28,000 budget) | 308.5, 304.0 | 61/2 (96.8%) | 46% / 69% | 18/5/0 | 2/3 |
  | the same, budget raised to 28,400 for the measurement | one pass | 121.1, 71.2 | 21/1, 14/1 | 92% / 92%, 85% / 85% | 14/7/3, 16/7/3 | 2/3, 3/3 |
  | 2 hours (the hour said twice) | parts, 13 | 637.3 (one run) | 68/3 (95.8%) | 54% / 85% | 36/16/1 | 3/3 |
  | 60 minutes + 12 typed notes, default budget now 28,400 (`a8d3b08`) | one pass (estimate 28,070; Ollama counted 28,217) | 106.7, 68.6 | 21/1, 14/1 (95.5%, 93.3%) | 92% / 92%, 85% / 85% | 14/7/3, 16/7/3 | 2/3, 3/3 |
  | 60 minutes, default budget now 28,400 | one pass | 113.0 (one run) | 16/1 (94.1%) | 46% / 77% | 19/7/3 | 2/3 |

  - Against §9.5 (a 1:1 note after 60 minutes in at most 1.5 minutes): met in one pass with the model loaded, as Stop leaves it (78.9 s; 68.6 s with the 12 typed notes, now that they stay in one pass); not with the load counted (106.7–115.4 s), and not in parts (304–317 s). BACKLOG keeps "Digest windows while recording".
  - Against §7.8 (citation validity of at least 97%): met on the 4-minute call; on the hour 89.5–96.8%, the drops mostly names said away from the lines cited (BACKLOG "Name check over long calls"). Every point shown has passed the check.
  - Typed notes, the hour: in parts 5 of 5 points written from them were kept; in one pass all 12 were, and coverage of the note's own points went from 46% to 85–92%. The 28,000 budget sent that call to parts, so the budget is now 28,400, and a one-pass prompt that Ollama still cuts is read in parts (`a8d3b08`; DECISIONS "Budget 28,400 with parts when Ollama cuts the prompt"). In parts, typed notes still narrow the note (BACKLOG "Typed notes on a call read in parts").
  - In one pass the second run differs from the first even at temperature 0, while runs in parts repeat exactly; the 2-hour call was run once, so its spread is not measured.
  - The meaning check's 0.55 still holds on A1 v4's notes (`tools/calibrate_semantic.py`): no mismatched pair reaches it (75 pairs, highest 0.506), every supported pair does (25, median 0.809), and the one point the words dropped scores 0.550, true of the call, its detail partly in a line it doesn't cite.
  - Linking typed notes (`tools/eval_alignment.py`, the 12 synthetic lines): 95% precision at 86% recall with meaning (cut-off 0.60), 85% at 81% by time and words (0.65); 12 lines in 1.1 s, 50 lines over the hour in 4.4 s (§7.2 met).
- **Checked in the real window.** Setup: `python -m evra run` on a test data folder holding only the synthetic 60-minute call and its 12 typed lines, beside the owner's own instance. The window was driven through Windows UI Automation (one real mouse click), with no microphone or speakers. Captures were of the Evra window only, looked at, then deleted. The test instance was closed afterwards.
  - **Write note:** the band showed "Linking your notes…", then "Reading part 1 of 7…" through "Reading part 7 of 7…", then "Putting the note together…", and the note appeared once, 300 s after Write note (in parts, under the old 28,000 budget). Six points quote the typed line they came from ("From your notes"), each the right one.
  - **My notes:** each line shows its time tab and, after the note, its 1–3 linked transcript lines (19 in all). A time tab opens the transcript at the line being said.
  - **Done:** a tick fills the box rule green and strikes the point through. Hover fills the row band and the box's line full rule green, and keyboard focus draws the 2px rule-green ring. At 840 px the sheet folds with the boxes in place.
  - **Rewrites:** the window offers Write note only when there is no note, so the note was rewritten twice with `evra note --data-dir` (291 s and 320 s). Both ticked items stayed done, once onto a reworded item ("Move tickets over…" for "Move the tickets over…").
  - **Two lines typed in My notes:** both saved through the bridge, with ids from `crypto.randomUUID` under `file://`, phase `after`, and their first time kept. They reached every prompt of the next rewrite, but on this call, read in parts, neither became a point or an item; in one pass, the same kind of lines became action items (BACKLOG "Typed notes on a call read in parts").
  - **The log:** 35 INFO lines of codes and counts; a search for 752 content words from the note, its items, the typed lines and the transcript found none.
  - **Found and fixed (`b8b495a`):**
    - Ticking or tabbing onto a Done box scrolled the whole window to an empty stretch: the boxes' hidden inputs escaped the note's scroller and made the page about 22 screens tall. The Done box's label is now positioned, so the input stays in its row.
    - A time-tab jump to the transcript shifted the page about 85 px, cutting off the title and the rail. This predates this work (M3c): the transcript's hidden repeated speaker names escape their scroller the same way. `overflow: hidden` on `html` and `body` alone did not stop it, because `scrollIntoView` still scrolls a hidden root. `#root` now holds and clips such elements, so the page has nothing to scroll.
    - Checked again in the real window: a mouse tick and a Tab keep the page still and show the ring, and jumps from the note and from My notes keep the title and the rail in place. Every page (the four tabs, Settings, the empty state) still scrolls inside its own scroller, and 840 px still folds.
- **Docs:**
  - BUILD.md: D17 and §4 (embeddings in Ollama); §7.1–7.6 as built (My notes, the linking cut-offs, stages, one pass or parts, extraction, the meaning check, templates); §8.2 (`0003_items.sql`, `note_block`); §8.3 (both models in Ollama); §8.4 (the Note view with Done boxes, My notes); §9.1 (the new failure rows); Appendix A (A1–A6 as shipped) and B (the schemas as shipped).
  - DECISIONS.md: "Extraction sorts, synthesis writes", "Fuzzy matching with difflib" and "Budget 28,400 with parts when Ollama cuts the prompt".
  - BACKLOG.md: the deferred items, including A7, an agenda pad per person and typed notes on a call read in parts.
  - README.md: `ollama pull qwen3-embedding:0.6b`.
- Tests: Python 789 passed (+175 on this branch), frontend 177 (+40).

## 2026-11-26 — Asking a meeting (branch `ask-meetings`)

- **Planned:** the design for asking a meeting, complete notes and open promises (`docs/superpowers/specs/2026-11-26-ask-notes-promises-design.md`) and plan A (`d4cff45`); plans B and C written ahead of their branches (`d8d9d5c`). The owner put this work before M4 (DECISIONS.md).
- **Checks run through `python -m`** (`111f86e`): Smart App Control blocks uv's `.exe` launchers on this PC.
- **Cloud models refused** (`5041023`): a model Ollama would run in its cloud is never offered and fails with `cloud_model` before any text is sent (DECISIONS.md).
- **Shared meeting context (A0)** and the note on it (A1 v3, prompt version `a0-v1+a1-v3`; `510cb15`, `1576e3b`): the transcript, gaps, notes and metadata are one system message; the note's rules and template are the user message. Measured against v2 on gemma4:12b (2 runs): short call 15 kept, 0 dropped, 10/10 facts both times; 60-minute call validity 86% and 91% (v2: 81% and 73%), facts 46% and 54% (v2: 38% and 46%). v3 kept (DECISIONS.md).
- **Asking a meeting** (A12; `a9e227d`, `6b1dacc`): one to four cited points per question, each checked like a note point, stored in a new `question` table; a call too long for one prompt reads its best-matching windows. Notes and answers share one parse-and-repair step.
- **From the window and the console** (`b1f5aa8`, `e125c12`): one question at a time on a background thread, refused while recording, answered through `question.updated`; opening the Ask tab pre-reads the meeting; questions a closed app left unanswered become "interrupted"; `python -m evra ask "QUESTION"`.
- **The Ask tab** (`722fb7c`, `1c57ae8`): the questions as a thread on the note sheet, four one-click questions and a typed one, band rows for "not discussed", unchecked and failed (with Ask again), announcements for screen readers.
- **Measured** with `tools/bakeoff_ask.py` on the 60-minute synthetic 1:1 (13 fact questions, 3 topics it never mentions), against the spec's targets (≥ 12/13 correct, 3/3 "not discussed", ≥ 11/13 passing the check, follow-ups ≤ 3 s median, the first question after the note reusing its prompt). All met when the question follows the note directly; in the window's order see the title bullet:
  - gemma4:12b: 13/13 correct (12/13 still correct after the check), 3/3, 12/13 checked; first question 20.1 s cold; right after the note 2.3 s with 98% of the 27,417-token prompt reused; follow-ups 1.7 s median, 5.3 s worst.
  - qwen3.5:9b: 13/13 (13/13), 3/3, 13/13; 30.5 s cold; 1.5 s after the note (98% reused); follow-ups 2.0 s median, 4.1 s worst.
  - In the window's own order (note, title, first question) the first question first re-read the call (16.6 s, nothing reused) because the title had its own prompt; the title bullet below shows the first question after that change.
- **The title keeps the meeting's prompt warm** (A8 v2 on A0): the title call sends the meeting's context as its system message. Measured in the window's order (note, title, first question) on gemma4:12b: title 1.0 s, first question 2.1 s with 26,904 of 27,417 prompt tokens reused (98%), against 16.6 s and 0 reused. Re-measured: the first-question target (about 2-3 s, at least 95% reused), on gemma4:12b (the default), by the bake-off in the window's order; the other targets were measured with the question right after the note, and qwen3.5:9b was not re-measured in the window's order. DECISIONS.md.
- **Final review fixes** (branch `ask-meetings`): a long call with no matching part answers "not discussed" without a model call and says so; the title prompt is `a8-v3` with the note as data; asking has its own 3-minute wait, room for thinking, a cut-prompt guard, and drops the oldest exchanges before reading parts; one pre-read at a time; Ask again hides when the same question was asked later; clearer missing-model text.
- **Checked in the real window** (`python -m evra run` on a test data folder holding only the synthetic 60-minute call, its note written by `python -m evra note`; the window driven through Windows UI Automation; captures of the Evra window only, looked at, then deleted): the Ask tab's intro and one-click questions; "Reading the meeting…" with everything that asks disabled; "What did they promise?" and "What did I promise?" answered in 5.6 s and 6.1 s; the typed follow-up "And when is it due?" read through the conversation and answered in 5.5 s with the owner's due dates (the postmortem by Friday among them). Each question reused about 27,000 of its 27,400–27,550 prompt tokens. Focus went back to the box and the thread scrolled to each answer. The log held five INFO lines with codes, counts and seconds, and no question or answer text.
- Tests: Python 614 passed (+125 on this branch), frontend 137 passed (+36).

## 2026-11-26 — UI polish (branch `ui-polish`)

- **Built:** a craft pass over the whole window, in the Steno pad world (DESIGN.md updated):
  - **Transcript:** time | speaker | words, with the speaker named once per turn in its own column, so wrapped lines line up. The detent now sits between turns, not on top of the time. While recording, a "Listening…" row waits below the last line.
  - **Tabs:** the underline draws out when a tab is chosen; arrow keys move between Note and Transcript.
  - **Motion:** buttons give a pixel when pressed; a meeting, Settings and the welcome fade up once when opened; the recording pips pulse. All of it is off under reduced motion.
  - **Wide windows:** content stops at a 66rem measure.
  - **Time tabs:** a lighter 1px outline.
  - **Welcome:** shows the Ctrl K and Ctrl , shortcuts.
- **Skills used:** taste-skill (its hover and press rules; the rest is for marketing sites); GSAP ScrollTrigger (read, not used: GSAP's licence is not on the allow list, and nothing in the window should move because it scrolled); HyperFrames makes videos, not app UI.
- Tests: frontend 101 (+4).

## 2026-11-11 — Small fixes (branch `small-fixes`)

- **Merged** `meeting-titles` (PR #9) into `main`; `evra titles` named the 6 older recordings that had a note.
- **Fixed a false "dropout":** when nothing was playing as Record was pressed, the first system audio after the start-up silence was logged as a 100 ms dropout, which failed the recording's health check and showed an "audio lost" hint. The first audio now always aligns as first audio. The timing-sensitive test that caught this race now runs on a manual clock, and it checks the slow-start promise it was written for.
- **The PC stays awake while recording:** `SetThreadExecutionState` on a thread of its own, from open devices to closed devices. The power manager confirmed the hold and its release.
- **The note model loads when Stop is pressed,** while the transcript drains: live, a cold call took 7.5 s and the same call after the load 0.5 s.
- **Not done here:** switching the microphone mid-recording. It needs a test with real devices, swapped during a live call.
- Tests: Python 494 (+16), frontend 97.

## 2026-11-11 — Meetings name themselves (branch `meeting-titles`)

- **Merged** `settings` (PR #8) into `main`.
- **Built:** once a meeting's note is written, the note's model names the meeting from that note (A8, prompt `a8-v1`), the way a chat app names a chat.
  - Only the placeholder "Recording <date> <time>" is replaced. A name the user gave always wins, even one typed while the model runs.
  - It runs after the note is shown and Record is back, so neither waits. The window gets `meeting.renamed` and updates the list and the header in place.
  - If the model fails, the placeholder stays, with no message.
  - `uv run evra titles` names older meetings that already have a note.
- **Checked live** with gemma4:12b and the app's defaults on the synthetic 1:1: the note in 37.1 s, then the title in 1.0 s: "Search migration results and project launch planning".
- Tests: Python 478 (+25), frontend 97 (+2); a live A8 test runs with `-m hardware`.

## 2026-11-10 — Settings, first set (branch `settings`)

- **Merged** `one-on-one-polish` (PR #6) and `ui-redesign` (PR #7) into `main`.
- **Research:** five angles run in parallel; notes and report are in `private/research/`.
  - Comparable apps: Granola, Jamie, Bluedot, Notion and Krisp; Otter, Fireflies, Fathom, tl;dv, Zoom and Teams; MacWhisper, Anarlog, Meetily and other local-first apps.
  - What users ask for and complain about.
  - Microsoft, Apple and NN/g guidance on settings screens and theme defaults.
  - Result: the most-requested settings belong to features Evra doesn't have yet, and the defaults people complain about (bots, auto-sharing) don't exist here.
- **Built:** Settings on the pad, opened from the foot of the rail or with `Ctrl ,`.
  - Theme: Light by default, Dark, or Match Windows (follows Windows' light or dark mode live), each shown as the window in miniature.
  - Note model: the models installed in Ollama, with the default marked "recommended".
    - Disabled, with the reason and Check again, while Ollama doesn't answer.
    - A pull hint when the chosen model isn't installed.
  - Meetings folder with Open folder, and About (the version; no accounts, no analytics).
  - Changes apply at once and survive a restart. Settings edited in the file meanwhile are kept.
  - The window opens in the saved theme with no flash: `#theme=dark`, and the dark pad as WebView2's background.
- **Checked in Edge** with the fake bridge: light, dark, Ollama quiet, model missing, 720×480 and keyboard focus.
- **Checked in the real window** at 150% scaling:
  - It opens light on a dark Windows.
  - With Ollama off, the reason shows; with it on, its 9 models are listed.
  - Choosing a model and Dark wrote `settings.toml`, and a restart opened dark with the model kept.
  - Open folder opened Explorer on the folder.
  - With Match Windows saved, the window opened at `#theme=system` and was dark from its first frame, matching this PC's dark Windows mode.
  - It also caught a bug: .NET's `Uri` turned `index.html?theme=dark` into `index.html%3Ftheme=dark`, so a dark window showed an error page. Fixed with a fragment, plus a test that uses .NET's own `Uri`.
- Tests: Python 453 (+18), frontend 95 (+17).

## 2026-11-10 — Main window redesign: "Steno pad" (branch `ui-redesign`)

- **Tools for UI work** installed at user scope (outside the repo): Impeccable, Taste Skill, GSAP skills, Playwright CLI, transitions.dev skills, designlang; React Bits is reachable as a shadcn registry (`frontend/components.json`).
- **Direction round:** `PRODUCT.md` written; Impeccable dealt a direction (Operate mode) plus catalog challengers; four first-viewport sketches built from the synthetic 1:1 fixture went on a local decision page (Steno pad, Mission transcript, Catalog sleeve, the category standard). The owner chose **Steno pad**; D19 replaced (DECISIONS).
- **Built** (`15a4b64` + fixes):
  - A chipboard rail holds the wordmark, the Record block (it turns red while recording, with the timer and both levels side by side), search (`Ctrl K`), meetings grouped by day, and the microphone.
  - The meeting header has a condensed title, a date line and a provenance stamp (model + points checked against the transcript), then the tabs with Copy as Markdown.
  - The note is a sheet: each point, a timed centre rule whose time tabs open the transcript at that line, and the quoted lines on the same row; it folds below 600px.
  - The transcript sits on the same rule, with a detent at each speaker turn; live lines land heavier and settle.
  - Note progress and failures are band rows on the sheet. A first-run welcome and a night version round it out.
- **Faces:** Libre Franklin and Sofia Sans Extra Condensed (OFL-1.1, Latin only) replace Inter and Newsreader. The built `index.html` is 390 kB and inlines both faces; loading it makes exactly one request, the page itself.
- **Checked** in Edge (WebView2's engine) with a fake bridge and synthetic data at 1100×720, 720×480 and 1600×900, in light and dark, across every state (note, hover, keyboard focus, `Ctrl K`, cited line, recording, writing, failure, empty, long title).
  - Impeccable detector: no findings.
  - Fresh finish reviewer: **fix**, with 7 material fixes (red only for recording, no label above a heading, a fixed tab-bar height, one reading size, focus that fills like hover, note states as bands, a tighter short-window rail), all applied. A verdict pass found one regression from the batch (the narrow stamp clipped at 720px); it was fixed, then **ship**.
- Frontend tests: 77 (Rail, meetings by day, `Ctrl K`, stamp, Copy as Markdown and its failure, sheet rows, missing cited lines, speaker-turn detents, live-only settle, note helpers, day labels). `DESIGN.md` + `.impeccable/design.json` written from the built window.
- **Checked in the real window** (`uv run evra run` on a separate test data folder, WebView2 at 150% display scaling). Two recordings went end to end: the owner's own one-minute recording, and a two-voice test call played through the speakers. Covered: live lines from both sides, both meters, Stop, the note being written, the stamp, a jump to a quoted line, Copy as Markdown from `file://`, rename, light and dark. Three fixes followed:
  - The tab underlines are now painted backgrounds. An inset shadow left a hairline beside the selected tab at 150% scaling.
  - Dates and times in a title never break at a hyphen. A default title had wrapped as `Recording 2026-` / `11-10 18:09`.
  - The window's own background is the pad colour for the Windows theme, not the old off-white that flashed in dark mode.
  - Tests: 78 frontend, plus 4 for the window background.

## 2026-11-07 — M3 finish: real-length 1:1s (branch `one-on-one-polish`)

- **60-minute test call:** `tools/make_long_fixture.py` has gemma4:12b write a synthetic 1:1 in 24 parts, with 13 facts planted word for word from minute 5 to 58 (the model said all of them itself). 840 lines, 9,616 words: about the density of the owner's real call (158 words a minute).
- **§9.5 1:1 timing measured:** the note for a 60-minute 1:1 is ready 58.5 s after the call from a cold model (35–39 s warm; loading gemma4:12b takes ~20 s); target ≤ 1.5 min. The prompt is 27,878 tokens of the 28,672 the model has room for: an hour of dense talk fits in one pass, about 65 minutes does not.
- **Note quality falls off with length.** Planted facts that reach a single-pass note: 15 min 1/2, 30 min 3/6, 45 min 2/8, 60 min 5–6/13. The model's citations stay accurate; the misses are facts it never wrote (an approved budget, a start date, a promotion deadline) and true points the checker drops. Long 1:1s need the per-window path (A2/A3).
- **Note prompt a1-v2:** a summary of one to three bullets that doesn't repeat the sections; one specific point per bullet with no "Topic:" label; decisions only when explicit; both lines cited for a question and its short answer. Bake-off: short fixture 15 kept / 0 dropped (v1 14/1), 10/10 facts; the 60-minute fixture keeps 73–81% of points (v1 58–62%). On the owner's 8 Oct call: a one-line summary and specific discussion points; sorting into decisions / action items / next time is still unreliable (BACKLOG).
- **Size check:** the estimate undercounted gemma4:12b's real prompt size by 23% on long calls; it now uses the measured 2.7 characters a token. The default budget is 28,000 (24,000 would refuse an hour-long 1:1 once the estimate is right), and a prompt larger than the model's room is refused before calling.
- **Capture log:** the stop line carries per-channel counts and levels (dropouts, overflows, dropped chunks, seconds, rms, share of the call with no system audio), so a not-OK recording can be explained afterwards.
- **Settings** save only values that differ from the defaults, so a new default reaches settings nobody changed.

## 2026-10-02 — M3c Main window (branch `main-window`)

- Task 1: microphones listed and chosen by name on the default input's host API (Windows lists each mic per audio API; bare names were ambiguous); `mic_name` setting.
- Task 2: one `LiveRecording` core for `evra record` and the window; capture opens before the meeting exists, so a missing mic leaves nothing behind; per-channel levels.
- Task 3: meeting list, rename, startup recovery of meetings left mid-way; JSON views for the window.
- Task 4: one note job (`write_and_save`) with fixed failure codes, shared by `evra note` and the window.
- Task 5: `MeetingService` — one recording at a time, events to the window, automatic note after Stop, Retry, closing the window saves the recording.
- Task 6: bridge calls (meetings, mics, record/stop, write note, rename, state); events to a closed window are dropped; the app shuts the service down when the window closes.
- Task 7: frontend types, strings, formats; Inter + Newsreader bundled (no web fonts).
- Task 8: `useEvra` keeps all window state from Python's events.
- Tasks 9–10: top bar (mic picker, Record/Stop, timer, level meters), meetings list, live transcript, cited note, meeting view with rename.
- Task 11: the window end to end (50 frontend tests).
- Real runs (2026-10-02): `evra record` with an unknown mic fails cleanly with no meeting; the service end to end with real capture, Parakeet and a public test clip played on the speakers: speech recognition ready in 2.6 s, both channels transcribed, levels moved, states in order; with Ollama stopped the note reported `ollama_down`, and Retry with Ollama up wrote the note in 10.4 s. The window opened on the latest meeting's cited note and closed cleanly.
- Final review (fresh reviewer): 0 Critical, 2 Important + 2 re-graded; fixed: mic list follows devices connected after start, an unexpected start error no longer sticks on "Loading…", choosing a mic keeps settings edited meanwhile, speech recognition unloads after 5 idle minutes. Minors in BACKLOG.
- **HC3 (owner, 2026-10-02), Bluetooth earbuds + Google Meet in Brave:**
  - 17:35 call: only "You" — Evra listened to the right output (Headphones, realme Buds Air7) but Windows played nothing on it for >95% of the recording; not reproduced since.
  - 21:31 test (owner on the phone as the other participant): "Them" lines from Meet, note with citations; the owner's voice also appears as "You" because the earbud mic hears them talking into the phone (test setup, not echo); 6 Bluetooth mic dropouts (360 ms); the owner's name is misheard.
  - Check from a fresh process (`evra capture-test 30` during the Meet): system channel −24.6 dBFS, PASS.
- Next: HC3 with a real second person; then merge M3c.
- **HC3 with a real second person (owner, 2026-10-08), Bluetooth earbuds, from the window:** 2 min 44 s call; 53 lines (19 You, 34 Them) with no line duplicated across channels (overlaps are only short back-channel replies); drift 0.8 ms; note ready 37 s after Stop (gemma4:12b, 2,347 tokens in, 914 out), 10 points kept and 1 dropped; owners in the note ("You: …") match who spoke. Weak spots: the summary repeats the discussion section almost point for point; a tentative "maybe meet tomorrow" was filed as a decision; "For next time" stayed empty while a follow-up topic went to open questions; names still misheard. Capture health reported not-OK, but which problem (likely Bluetooth mic dropouts) is not in the log. **HC3 passed.**

## 2026-09-28 — M3b Local LLM notes (branch `local-llm-notes`)

- Setup: Ollama upgraded 0.16.0 → 0.34.4 (winget); gemma4:12b, qwen3.5:9b, ministral-3:14b pulled into the owner's existing Ollama model folder (DECISIONS: Ollama is an external app).
- Task 1: `OllamaProvider` — structured JSON calls over Ollama's REST API with the standard library (loopback only, no proxies, redirects refused; the `ollama` package was dropped because httpx pulls in MPL-2.0 `certifi`); errors become one-line causes.
- Task 2: `NoteDraft` schema, prompt files A1/A9 (Appendix A), templates `one_on_one` and `general`.
- Task 3: A1 prompt input — utterances as `u:1…u:N` in time order, `You`/`Them` labels, data made inert inside its tags.
- Task 4: grounding (§7.5, lexical): bullets with unknown citations, too little word overlap, or numbers/names not in the cited lines are dropped and counted.
- Task 5: note writer — one pass, one JSON repair, too-long meetings refused, Ollama-side truncation detected.
- Task 6: generations + output blocks stored; the newest note is current.
- Task 7: `evra note [MEETING_ID]` — first real note from a dev recording with gemma4:12b in 12.0 s.
- Task 8: `tools/bakeoff_notes.py` + synthetic 1:1 fixture (27 utterances, 10 expected facts). Bake-off: **gemma4:12b** chosen (100% valid points, 10/10 expected facts, 20.3 s warm for a 4-minute call, fully on GPU); qwen3.5:9b fallback; ministral-3:14b doesn't fit 12 GB. The bake-off also found two fixes: grounding now cites the nearby line a name/number came from (it had dropped true points), and console output never crashes on cp1252.
- **M3b done** (pending HC3 on a real 1:1): `evra record` → `evra note` gives a cited note. Next: M3c (UI).

## 2026-09-28 — M3a Transcription (branch `one-on-one-notes`)

- Task 1: models.yaml (Silero VAD, Parakeet v3 int8) + modelstore (resumable, SHA-256 verified, archive whitelist); spike downloads adopted without re-download.
- Task 2: Parakeet engine (sherpa-onnx, CPU) with word timings from BPE tokens; sherpa-onnx-core pinned explicitly (its DLLs were missing, Windows loaded System32 onnxruntime 1.17).
- Task 3: SpeechSegmenter — Silero VAD per channel, 512-sample windows, 300 ms pre-roll, timeline-aligned.
- Task 4: Worker processes — spawn, typed request/response, futures, crash → restart, idle stop, errors as type names only.
- Task 5: ASR worker (Parakeet in its own process) + AsrClient — real transcription through the worker in 1.8 s incl. spawn + model load.
- Task 6: MeetingStore — meetings, current transcript version, utterances with word timings.
- Task 7: LiveTranscriber — ordered queue → ASR → utterances (absolute times) on its own DB connection; crash retried once; failures counted.
- Task 8: `evra models [--download]`, `evra transcribe WAV` (VAD → Parakeet worker); en.wav transcribed correctly in 1.8 s including model load.
- Task 9: `evra record SECONDS` — 1:1 live transcript (You/Them) into SQLite. Dev-machine runs: 2 utterances in 15 s, 0 failed segments, ASR real-time factor 0.031; health hints now printed, and dropouts always explained (Bluetooth hands-free switching caused short dropouts).
- Final review fix pass (fresh reviewer: 1 Critical, 3 Important, 12 Minor): a hung ASR worker is killed and replaced after its deadline instead of freezing recording and shutdown (04b1b99); Ctrl+C ends `evra record` cleanly at any point (2127dc8); continuous speech is cut every 20 s without duplicated words (40092df); the live transcriber survives database errors and the summary says what it could not finish (b19d7bf); sherpa-onnx pinned to its core's version (4d11a0b). Remaining minors in BACKLOG "M3a follow-ups".
- **M3a done:** a 1:1 call becomes a stored, labelled, timestamped transcript. Next: M3b (local LLM note writing).

## 2026-09-24 — M1 Windows capture (branch `windows-capture`)

**Status (2026-09-28): parked by the owner.** Code complete and reviewed; soak DoD met (drift 4.0 ms, 0 drops). Open items moved to BACKLOG.md "M1 parked items". No `p1-m1-done` tag until they close.

- Task 1: Frames + ToMono16k streaming converter (libsamplerate, D24).
- Task 2: ChunkRing — non-blocking callback hand-off, drops counted.
- Task 3: SourceClock — steady timestamps from jittery/bursty callbacks; follows drift; detects real jumps.
- Task 4: ChannelTimeline — ≥50 ms gaps filled, >20 ms drift corrected in 10 ms steps (60-min simulated drift < 30 ms throughout), silence padding.
- Task 5: CapturePipeline — per-channel drain/clock/convert/place/emit; loopback padding, overflow gaps, device swap, levels in dBFS.
- Task 6: AES-GCM spill segments (authenticated header, atomic writes) + per-meeting keys in Credential Manager (service Evra, user meeting/<id>).
- Task 7: FakeSource, MicSource (sounddevice), LoopbackSource (PyAudioWPatch), DefaultOutputWatcher (pycaw, D25); hardware tests 4/4 on the dev machine.
- Task 8: CaptureSession — sources + pipeline thread + output watcher; CaptureHealth with drift, drops, gaps, hints.
- Task 9: `evra capture-test SECONDS` — two WAVs + health.json; spill + key cleaned up. Dev-machine 10 s run: PASS (0 drops, inter-channel drift 0.0 ms, mic -26.4 dBFS, system -16.5 dBFS, earbuds 44.1k mic + 48k loopback).
- Final review (fresh reviewer): 1 Critical + 7 Important, all fixed test-first:
  - device swap could crash the pipeline thread (2-ch → 1-ch headset);
  - callback stalls created false gaps;
  - short loopback silences reordered audio;
  - starts dropped audio (start time + clock warm-up);
  - loopback errors unmapped and the watcher died;
  - health passed stalled / overflowing / blocked channels;
  - spill reader accepted swapped segments;
  - dead streams never restarted.
  Two more found on real hardware: start-up correction from a late first callback, and padding stretched by a slow device close. 13 minors deferred to BACKLOG.md.
- Real 10 s run on fixed code: PASS — 0 drops, 0 corrections on both channels, inter-channel drift 3.2 ms. Hardware tests 4/4.
- **60-minute soak on the fixed code (2026-09-25, built-in mic + speaker loopback):**
  - **DoD met:** inter-channel drift 4.0 ms (limit 30), 0 dropped chunks, 0 overflows, both channels 3600.3 s. 1 drift correction in the hour (mic).
  - **Memory:** Evra flat at 86–123 MB for the whole hour, so no leak. It spiked to 310 MB at the end while assembling an hour of WAV (capture-test only).
  - **Health said FAIL** because of 3 short gaps it labelled "dropout":
    - mic, 120 ms + 310 ms at 52:44, while the machine had only 0.7–1.0 GB RAM free (other apps) — most likely real audio lost while Windows was paging;
    - system, 70 ms at 2.7 s — cause not yet understood; to investigate.
  - 12 "silence" gaps on the system channel are expected (nothing playing).

## 2026-09-24 — M0 Bootstrap

- Task 1: Python skeleton, uv-managed 3.12, `evra --version`, CLAUDE.md, README.
- Task 2: AppPaths (platformdirs; `<repo>/.data` from source, D23) and TOML settings with safe reset on corrupt files.
- Task 3: structlog JSON rotating logs (10 × 5 MB) with content redaction above DEBUG.
- Task 4: SQLite store (WAL, FKs, busy timeout) with forward-only atomic migrations; 0001 Phase 1 schema (16 tables).
- Task 5: React 19 + TS 6 + Vite 8 + Tailwind v4 frontend with bridge client, theme, shadcn conventions; single-file build (227 kB) into src/evra/ui/web.
- Task 6: pywebview window loads the single-file UI via file:// — verified 0 listening TCP/UDP sockets; bridge works both ways (built and dev modes); `evra run [--dev] [--debug] [--data-dir]`.
- Task 7: licence gate (226 components: python + npm + models), policy file (MIT-0 allowed; clr-loader override verified MIT), models.yaml, generated THIRD_PARTY_LICENSES.md.
- Task 8: tools/check.py runs ruff (lint + format), mypy, pytest, oxlint, tsc, vitest and the licence gate in one command — all PASS.
- Task 9: GitHub Actions (Windows checks + gitleaks-action v3); local gitleaks 8.30.1 via tools/check.py — no leaks in history.
- Commits: bf0a634 (T1) · 3f940ee (T2) · e81e1c6 (T3) · 6a1b44b (T4) · 78cff1b (T5) · 443edc1 (T6) · 19b6baf (T7) · b1a559f (T8) · 5c1a360 + 3de7053 (T9).
- **M0 done:** CI green (run 35995915108); `tools/check.py` all PASS incl. gitleaks; window round-trips calls both ways; no network listener (0 TCP / 0 UDP, verified with Get-NetTCPConnection / Get-NetUDPEndpoint); 75 Python + 11 frontend tests.
- Final review (fresh reviewer): 0 Critical, 7 fixed with failing-test-first (log tracebacks + redaction on every path, bridge readiness race, BOM settings, WebView2 profile in `.data`, licence gate fail-closed, startup errors logged). 14 minors deferred to BACKLOG.md. 91 Python + 13 frontend tests.
- Next: M1 Windows capture (plan to be written).

## 2026-09-24 — Planning session 1

- Reviewed the agent-written `BUILD_PROMPT.md` v3; archived it at `docs/archive/BUILD_PROMPT.v3.md` (reference only).
- Research pass verified package/model names, licences, Blackwell/CUDA support, Gemini models, TTS options and meeting-bot rules (summary in `BUILD.md` Appendix V).
- Agreed: goals (personal use + portfolio + distributable), Windows first, notes first, English first, local LLM via Ollama, pywebview + React UI, app process + worker processes, all four meeting situations with hybrid first-class, phase roadmap.
- Agreed design section §4 (processes and components).
- Started `BUILD.md` (v4) draft, `BACKLOG.md`, `DECISIONS.md`.
- v4 draft renamed to `BUILD.md` (the living design + build spec).
- Agreed §5 audio pipeline: livekit echo cancellation, Silero VAD, encrypted spill; audio retention 7/30 (default)/90 days/forever re-encoded to Opus (D13).
- Agreed §6 transcription and speakers: Parakeet live + fast pass, pyannote per situation (both channels in hybrid), WeSpeaker voiceprints, voiceprints only for named people (D14), live panel on by default (D15).
- Agreed §7 notepad, alignment and note generation: time + BM25 + embedding alignment, single-pass or map-reduce by context budget, mechanical citation validation, six templates, provenance-safe regeneration; note appears once after stage progress (D16); Qwen3-Embedding in torch worker (D17). Note prompts A1–A9 and schemas carried from v3 into BUILD.md appendices.
- Agreed §8: modes (D18) — 1:1 is the main use case and default, Meeting is the full pipeline, Solo (voice thinking-partner) moves to the start of Phase 3; SQLite schema for Phase 1; job queue with one-GPU-job rule; screens; "Quiet paper" style (D19).
- Agreed §9: failure handling, test layers, one-command checks + licence gate, public-repo rules (D20), Windows CI, Phase 1 quality targets.
- Repo is public at github.com/Makilesh/Evra (branch `core`). Hardened `.gitignore` (`private/`, `.remember/`, audio, env files, node_modules).
- Code licence: FSL-1.1-ALv2 (D21), `LICENSE.md` added.
- Public docs contain only personal-use, portfolio and distribution goals.
- Agreed §10 Phase 1 milestones M0–M6 (1:1 call end-to-end at M3) and human checkpoints; §11 builder rules; git workflow D22 (commit + push after every completed feature).
- Next: owner reviews the full BUILD.md, then an implementation plan for M0 is written.
