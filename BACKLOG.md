# BACKLOG.md — deliberately deferred work

Things we decided not to do yet. Move an item into `BUILD.md` when it is scheduled.

## Phases already planned (see BUILD.md §3)

- **Phase 2 — Knowledge:** built on branch `knowledge` and merged into main as PR #20 on 2026-12-28 (PROGRESS 2026-12-25); what it leaves out is under "Documents, later".
- **Phase 3 — Evra Live:** starts with **Talk** (Solo mode inside the Assistant: a voice conversation with Evra as a thinking partner, with an optional note; later: talking over Evra); then wake phrase, answers from meetings + documents + web + LLM, high-quality TTS, overlay.
- **Phase 4 — Google Meet bot:** joins only when the host admits it; speaks answers as an SME agent.

## Languages

- Hindi — Qwen3-ASR (0.6B/1.7B, Apache-2.0) is the leading candidate.
- Tamil — no plan model supports it; candidates: AI4Bharat IndicConformer 600M (MIT, gated), Whisper large-v3; cloud: Gemini 3.5 Transcribe, Sarvam.
- Hinglish (Hindi–English code-mixed) — Oriserve/Whisper-Hindi2Hinglish-Apex (Apache-2.0), Qwen3-ASR.
- Tanglish (Tamil–English code-mixed) — no open model found; cloud is the practical route.
- European languages — Parakeet v3 already covers 25.
- TTS in Indian languages — Indic Parler-TTS (Apache-2.0), Chatterbox Multilingual (Hindi), cloud (Sarvam, ElevenLabs, Gemini TTS).
- Language picker + "Auto" language detection.

## LLM

- Paid LLMs (Gemini 3.8 Flash, others) — compare quality, latency, cost; paid tier only for real meeting content.
- Bundled llama.cpp as an alternative to requiring an Ollama install. Superseded for now: setup installs Evra's own copy of Ollama (DECISIONS 2026-12-05). Worth another look only if Ollama's size, updates or runner become a problem.

## Platforms and distribution

- Installs made before 2027-01-02 keep Parakeet's November encoder, which drops more words: offer them the new one (DECISIONS 2027-01-02). Silero VAD and Evra's voices still come from GitHub release addresses that can be overwritten; a weekly check that each pinned download still matches would tell us first.
- macOS (catap / Core Audio taps, macOS 14.2+) and Linux (PipeWire/PulseAudio monitor).
- Installer, auto-update (Velopack), code signing, opt-in crash reporting. The recommended approach is in `docs/superpowers/specs/2026-12-05-first-run-setup-design.md` §6: PyInstaller one-folder, Velopack per user, Trusted Signing or OV. Phase 2 of `docs/superpowers/plans/2026-12-05-first-run-setup.md`.
- The installer's Start menu shortcut carries the taskbar ID (`APP_USER_MODEL_ID`) and `app.ico`, so a pinned Evra and its running window share one taskbar button (D27).

## Performance and quality

- GPU speech-to-text via sherpa-onnx (CUDA 12 wheel; Blackwell support unverified) or another engine.
- Accurate second transcription pass (Granite 4.0 1B Speech / Cohere Transcribe) chosen by benchmark.
- Automatic meeting-situation detection (headphones / speakers / in person / hybrid).
- Suggest a mode switch when more voices are detected than the mode expects (e.g. 1:1 → Meeting).

## Meeting bots beyond Meet

- Microsoft Teams (official route needs C#/.NET Graph media bot or ACS interop).
- Zoom (Meeting SDK + OBF token + signing service).

## M0 review follow-ups (deferred minors, 2026-09-24)

- `load_settings`: survive `OSError` (locked / permission-denied file) and keep timestamped `.bad` backups instead of overwriting.
- Refuse to open a database whose `user_version` is newer than this build's migrations ("created by a newer Evra").
- Licence gate: run pip-licenses with UTF-8 (`encoding="utf-8"`, `PYTHONIOENCODING=utf-8`); print SPDX ids in the register; count build-time CSS (Tailwind preflight) as shipped.
- CI: `uv sync --locked` to catch lock drift; pin all actions by SHA consistently.
- `.gitattributes`: `*.bat text eol=crlf`, `*.cmd text eol=crlf`.
- Bridge: isolate JS event handlers (one throwing handler must not block others); document that `EventBus.emit` blocks and must not run on the GUI thread.
- Test: assert the percent-encoded `file://` URL converts back to the same file.
- **Speech that comes back with no words:** Parakeet now and then returns nothing for a clear piece of speech (15 of 3,042 pieces on sherpa-onnx 2.0.4, 9 on 1.13.8; DECISIONS 2026-12-29), and the transcript simply lacks it. In the ten whole clips that one version or the other lost, 0.3 s of silence in front brought the words back every time, so one more try with silence added is the first thing to test.
- **Notices for libraries linked inside a wheel:** sherpa-onnx 2.x carries kissfft (BSD-3-Clause), utf8proc (MIT), kaldifst and others, but its wheel ships only its own LICENSE, so the register names only sherpa-onnx. Their notices have to be in a build we give to others.
- **Packaging milestone:** lock DEBUG/devtools off in release builds; include the built UI in the bundle; full licence texts in the register; single-instance guard (M6).
- sounddevice 0.5.6 raises a NumPy 2.5 DeprecationWarning (setting array shape) inside its callback path; watch for a sounddevice release before NumPy removes it.

## M1 review follow-ups (deferred minors, 2026-09-24)

- Capture: open the new stream outside the pipeline lock during a device swap (a slow reopen can overflow the mic ring); guard `stop()` against a reopen still in progress.
- `capture-test`: "microphone not found" should suggest `--list-devices`; make `seconds` optional with `--list-devices`; list devices per host API (WASAPI only) and clean driver strings; print safely on non-UTF-8 consoles.
- Output watcher: query `GetDefaultAudioEndpoint(...).GetId()` directly, keep COM initialised per thread, ignore a single transient `None`.
- Run PortAudio init/terminate for the loopback on one fixed thread.
- Spill: `fsync` segment files before rename; count reopen time inside the `device_change` gap; map keyring errors in `run_capture_test`.
- Loopback endpoint role: decide multimedia vs communications default (call apps may use a separate communications device) — needs a DECISIONS entry and an HC1 check.
- Multichannel outputs (5.1/7.1): downmix with proper weights instead of a plain mean.
- M2 AEC: pair mic/system frames by timeline index (the system channel can lag ~100 ms while padding).

## M1 parked items (2026-09-28)

- **HC1** (owner): `uv run evra capture-test 60` on headphones, then on laptop speakers, talking over a video; listen to mic.wav / system.wav.
- Investigate the 70 ms system-channel "dropout" gap 2.7 s into the soak (cause unknown); add an INFO log per gap (channel, cause, length, clock decision — no audio content) to diagnose future ones.
- Mic "dropout" gaps under heavy system memory pressure (0.7–1.0 GB free) — confirm they are real loss; consider surfacing low system memory as a health hint.
- Tag `p1-m1-done` once the above close.
- `CaptureSession.start`: if the output watcher factory raises after the sources start, the devices stay open; stop the sources on that path.

## M3a follow-ups (2026-09-28)

- Worker logging (forward records from worker processes to the app's log via a queue).
- Hallucination guard for phantom phrases on low-confidence segments (BUILD.md §6.2).
- Post-meeting fast pass for when the live transcript is off.
- Spill audio during `evra record` (crash recovery, retention, click-to-play).
- Choose microphones by name, not index: Windows renumbers devices when Bluetooth reconnects (seen twice).
- Bluetooth hands-free switching causes short mic dropouts; surface "use a wired/USB mic or the laptop mic" as a hint.
- Loopback endpoint role (multimedia vs communications) before real calls on speakers.
- Worker heartbeats (BUILD.md §4.2): deferred; per-request deadlines that kill and replace a hung worker are the liveness check for now.
- Model store: write the spec's SHA-256s into the `.verified` marker and compare them, and drop the marker before any fetch or extract (a changed catalogue or an interrupted re-extract is otherwise reported ready).
- Model store: treat HTTP 416 on a full-length `.part` as complete and let the checksum decide (today it fails until the file is deleted).
- Model store: lock a model's directory while downloading so two processes cannot append to the same `.part`.
- Tests: a stronger device-closed assertion in `test_interrupt_still_finishes_the_meeting`; `requires_models` tests should skip, not fail, when `spikes/test_wavs/en.wav` is missing; add tests for a Range request answered with 200 and for 416.
- ASR payload is copied 3–4 times per segment (bytes, pickle, astype); fine at the 20 s cap, revisit with shared memory if segments grow.
- Scale the ASR timeout with segment length if long segments ever time out on slow CPUs (60 s today; a 20 s segment takes about 0.6 s).

## M3b follow-ups (2026-09-28)

- Meaning check (cosine ≥ 0.55, §7.5, shipped 2026-11-26): re-measure the threshold with `tools/calibrate_semantic.py` on real meetings. On the synthetic calls, gemma4:12b's points the word check dropped scored 0.51–0.53, just under 0.55, and all were true; at 0.50, 2 of 159 mismatched pairs passed (1.3%) in a run that counted it (DECISIONS "Meaning check threshold").
- Plain bullet-list fallback note after a failed repair (§9.1), built from extraction results (M5).
- Spoken years ("twenty twenty-six") in the number check.
- Map-reduce (per-window notes, A2/A3) — needed from about 30 minutes, not only over the budget: planted facts reaching a single-pass note were 30 min 3/6, 60 min 5–6/13 (2026-11-07).
- Flaky under heavy load: `tests/unit/capture/test_session.py::test_clean_start_needs_no_drift_corrections` failed once while a 14B model ran (timing-based); make its timing tolerant.
- Final-review minors (M3b): hints for Ollama HTTP 500 (out of memory) / 400 (`--think` on a non-thinking model); pass A9's `bad_output` through `as_data`; "Ollama is not running" should also say "or install it from ollama.com"; names that are also common words ("Will", "Mark") pass the name check; `FALLBACK_MODEL` in `notes/cli.py` duplicates the `llm.model` default.

## M3c follow-ups (2026-10-02)

- Floating meeting window (always on top, never steals focus) after the M2 focus spike. pywebview 6 already has `on_top` and `focus=False` (Windows: `WS_EX_NOACTIVATE`), but a no-activate window can't take typing, and the notepad needs it: the spike's real question is "appear without taking focus, take it when clicked".
- Record while a note is still being written (today Record waits until the note is done).
- Offer WASAPI-only microphones if one is ever missing from the picker.
- Delete a meeting from the window (with its audio and keys, BUILD.md §8.2).
- Mic picker: long names are cut by the picker's width; show the full name on hover or widen it.
- Final-review minors (M3c): closing during "Stopping…" should wait for the transcript to drain before stopping the ASR worker; closing while capture opens can keep an empty meeting; add a `seq` to `recording.state` so stale events are ignored; buffer live lines that arrive before the open meeting has loaded; restore note progress after a window reload; harden the service's `emit` and start the level ticker before announcing "recording"; rename: keep edits on blur and say when a title is refused; avoid the brief "No note yet" flash after `note.ready`; check the mic name before first-use loading; catch bridge errors in Stop and Write note.
- HC3 follow-ups (2026-10-02): when "No system audio arrived", log which render endpoint each app's audio session is on (device and process names only; `spikes/audio_sessions.py`) so a repeat of the 17:35 silent-loopback call can be diagnosed; teach speech recognition the owner's and contacts' names (sherpa-onnx hotwords / contextual biasing) — "Makilesh" was heard as "Maggie"/"Magiless".

## M3 finish follow-ups (2026-11-07)

- Sorting into decisions / action items / next time is unreliable on gemma4:12b even with A1 v2 (a "maybe" filed as a decision; a promise left in Discussion; a topic for later dropped): BUILD.md's focused extraction calls (A4–A6) instead of one synthesis pass sorting everything.
- Name check over long calls: a name said more than 3 lines before the cited line drops a true point (a project named once, then "the beta"; "her first week" after "Dana starts"). Consider a longer look-back for names that are not the owner of an action item. It is most of why the 60-minute synthetic call's note misses §7.8's 97% citation validity (2026-11-27): 89–94% of its own points kept in one pass and 92% in parts, the drops mostly "Atlas", "PRs", "Slack" or "API" said away from the lines cited. Every point shown has passed the check.
- Short replies: if models keep citing only "Yeah, I can do that.", let the overlap check borrow the line just before a short reply.
- Bake-off coverage matches keywords exactly ("hardware refresh" for "laptop refresh" is a miss): allow alternative keywords per fact.

## Steno pad follow-ups (2026-11-10)

- Rail: a small who-spoke-when mark per meeting (the chosen sketch had one); needs `list_meetings` to carry a short talk summary per meeting.
- Stamp: the time the note was written; needs the note view to carry its generation time.
- Record button: show `Ctrl Alt R` once the global hotkey exists (M6); `Ctrl K` grows into the palette (M6).
- Frontend end-to-end checks (BUILD.md §9.2): the fake bridge used to look at the redesign (`window.pywebview` injected before load, synthetic fixture) can become a Playwright suite in `frontend/e2e/`.
- **The design sidecar after one green (2026-11-29):** `.impeccable/design.json` (names, OKLCH values, tonal ramps, the overview, the theme thumbnails' specimen) and the direction contract `.impeccable/surfaces/frontend-src-app-tsx.md` still describe the tan chipboard rail and navy ink. Re-record both with Impeccable's documenter from the shipped window before the next design round.

## Settings, later (2026-11-10)

Each one arrives with its feature, never before it (DECISIONS: Settings, first set).
- Note language: the most-requested setting in this category (Phase 1 is English only).
- Choosing the meetings folder, which means moving the database and audio safely.
- Retention (D13, M5). Shortening it deletes data, so it must be confirmed with the consequence named ("Delete audio older than 7 days").
  - Add **Don't keep** to the choices. Make it the default if the audio serves nothing once the note exists (no replay, no re-transcription).
  - Keep it to audio only: deleting transcripts would stop notes from being regenerated.
- In the recording flow, not in Settings:
  - A non-blocking reminder when recording starts, telling the other person they are being recorded, with notice text to copy (no bot ever tells them).
  - An automatic stop after a long silence, with no setting. Granola stops after 15 minutes, and a Meetily user's forgotten recording ran for about 24 hours.
- About: links to the licences and the repository.
- Templates (M5), hotkeys and start with Windows (M6), People (M4).
- Live transcript off for slow PCs: record now, transcribe after. `live_transcript` is already in the settings file.
- After a theme switch, WebView2's background behind a resizing window keeps the startup colour until the next start.
- The note model list leaves out only Evra's own search model (2026-12-06). Leave out every model that cannot write text, going by what Ollama says each one can do. Spike Ollama's reply before relying on it.

## Asking, later (2026-11-26)

- **Questions across meetings** (Phase 2): they need search, then a fixed plan → read-only lookups → answer flow.
- **Asking during a recording:** Evra Live (Phase 3). Refused for now.
- **Keeping an answer in the note:** turn a checked answer into a note point.
- **Saved custom questions** next to the four one-click ones.
- **Citations by time:** gemma4 once cited lines as `u:15:46` (the line's time) instead of their id, so a right answer had no valid citation. Map a `u:mm:ss` citation to the line that starts then, or say in A0 that the id is the number before the time.
- **Broad questions drop paraphrases:** "What did I promise?" lost points whose detail sat in lines they didn't cite (only the short reply "Yeah, I can do that."). The meaning check (2026-11-26) keeps a point that says what its cited line says in other words, but not a short reply whose meaning is in the line before ("Right. I'll get on that." was dropped on the 2-hour call): the short-reply rule (M3 finish follow-ups) still covers that.
- **The asking bake-off asks each question alone;** add a run with the window's three-turn history (the call too long for one prompt is measured since 2026-11-26: `--hours 2`).
- **Design sidecar:** `.impeccable/design.json` has no Ask component yet (DESIGN.md has the section).
- **Asking timeout covers the pre-read:** the 180-second asking timeout also applies to the pre-read, so a cold read of a long call on a slow GPU could time out.
- **Refused pre-read not retried:** a pre-read refused because another one is running is not retried.
- **Long calls read a full excerpt every time:** with meaning, every window scores above zero, so each question on a 2-hour call reads 8,200–9,050 tokens, against 0–8,700 by words alone. Follow-ups take a median of 7.5 s in all against 5.9 s (the windows themselves are now embedded once per meeting; DECISIONS "Long-call asking reads by meaning"). A score cut-off could let a question that words match narrowly read fewer lines.
- **A cached embedder keeps its first settings:** an asked meeting's embedder (two are kept, `services/ask.py:205–216`) keeps the provider it was made with, so a change to `ollama_url`, `keep_alive` or `timeout` in the settings file reaches that meeting only once it is evicted or Evra restarts. None of them is in the Settings UI.

## Complete notes, later (2026-11-27)

- **A note of the lists alone:** when A1's JSON fails even after its repair, the note is built from the action items, decisions and open questions (BUILD.md §9.1). `evra note` says so; the window shows the lists without saying the summary and discussion couldn't be written.
- **Digest windows while recording:** Parts take about 5 s per minute of call (623–637 s for 2 hours): digest parts while recording. Written in parts, a 60-minute note takes about 5 minutes (7 parts of 23–44 s, then A3 about 92–96 s; 304–317 s in all, measured again 2026-11-27), over three times §9.5's 1.5 minutes. So calls up to an hour stay one pass (79 s with the model loaded, 113–115 s with its load; with 12 typed notes 69–107 s, since the budget moved to 28,400), and only longer ones, or ones past the budget, use parts. Read each part once its 10 minutes are recorded, so only the last part and A3 are left after Stop; then parts could start earlier than an hour (DECISIONS "Long calls: single pass up to 60 minutes, then parts").
- **A3's note runs long:** A3 copies most digest points (45–68 kept at 45–120 min): a long call needs a combine that compresses (two rounds, or a per-section cap the model plans for), measured on a 3-hour call; a schema cap was ruled out because it cuts the note's later topics silently.
- **Combine in rounds when the digests don't fit** (calls over about four hours): A3 reads every part's digest in one prompt, so a call whose digests together pass the context budget fails `too_long`. Combine the parts in groups first, then the groups.
- **Re-tune the alignment cut-offs on the owner's own labelled lines (BUILD.md §7.2):** 0.60 with meaning and 0.65 by time and words alone were chosen on 12 synthetic lines we labelled ourselves (95% / 86% and 85% / 81%). Label 30–50 of the owner's own lines, run `tools/eval_alignment.py --sweep` on them, and choose both again (DECISIONS "Notepad alignment weights").
- **Typed notes can send a call to parts,** now only past the 28,400 budget or past 60 minutes (DECISIONS "Budget 28,400 with parts when Ollama cuts the prompt"). The 60-minute synthetic call's 12 notes take its A1 estimate from 27,738 to 28,070, which used to send it to parts under the old 28,000 (304–309 s, 46% / 69% coverage); at 28,400 it stays in one pass (69–107 s, 85–92%). Ollama counted 28,217 (28,460 when every note linked 5 lines) of the 28,672 tokens left after the reply, and when it cuts a one-pass prompt anyway, the call is read in parts after one wasted A1 call. Ideas: count the prompt's tokens exactly instead of estimating 2.7 characters a token, so the budget can sit at the room; leave short backchannel lines ("Yeah.", "Right.") out of a call near the budget; measure the estimate's error on more calls.
- **A note cited by its label:** check the point against that note alone, and keep its number so the window quotes that note (RB40 picks a line today).
- **Topics and key moments (A7):** BUILD.md §7.4's fourth list: the call's 3–10 topics with their times and salience, and at most three key moments (Appendix A's A7 is still v3's text, and the `topic` table is unused). Until then the general template's Key moments section is written by A1.
- **Agreed dates filed as tasks:** a4-v2 lists some agreed dates and times as action items. On the 60-minute synthetic call, the Atlas beta date (March 3) and the standup move (10:30) were tasks in both runs, so their decision copies were left out (RB20) and they show only as tasks with a Done box. No owner rule separates them: they carry owners Them and You, as real tasks do (RB39).
- **Items lose a name or a number:** a4-v2 wrote the laptop task as "Request a budget for a laptop refresh", without "finance" ("I'll ask finance about the laptop refresh this week"), so the bake-off's keywords miss that planted commitment. a6-v2 shortened the 4-minute call's API question to "What are the API limits from Priya's team?", without "500 requests per minute, or do we need batching". A v3 wording that keeps names and numbers fixed both, and the agreed dates above, but lost three open questions and one run's postmortem task (DECISIONS "Extraction sorts, synthesis writes").
- **Judge prompt changes on a larger synthetic set:** two rounds of A4–A6 wording on 2 fixtures traded gains for losses at temperature 0. Measure a change on more calls (and more than one run each) before keeping it.
- **A GPU that can't hold both models (BUILD.md §8.3):** inside a job the chat calls run back to back and the embedding batches after them, so Ollama never swaps models mid-way while gemma4:12b (32k) and qwen3-embedding (1,536) fit together, about 9.2 GiB here. On a smaller GPU, a long call's question swaps twice (its parts are ranked by meaning before the answer, and checked after), and a note with typed notes swaps once more (linking comes before the chats, RB35). Measure on such a GPU; link and rank by words alone there if the swaps cost too much.
- **Typed notes on a call read in parts** (since the 28,400 budget, a call over an hour or over the budget, with typed notes; RB66):
  - **Coverage.** On the 60-minute synthetic call read in parts, its 12 typed notes lowered coverage instead of raising it (2026-11-27, 2 runs each): from 62% to 46% of the facts in the note's own points, and from 100% to 69% with the records. In one pass the same notes raise it from 46% to 85–92%.
  - **TODO lines.** A4's rule 3 turns the owner's lines marked "TODO", "->" or "AI:" into action items, and the parts path's prompts, A2 and A3, have no such rule. In the real window, two TODO lines typed after that call reached every part's and A3's prompt, but neither became an item or a point. The same kind of lines on the 4-minute call, in one pass, became two action items quoting them.
  - **Next:** a prompt change (A2 and A3 handling the notes and their TODO lines), measured in its own round on a long call with notes.
- **Save the notes when the window closes:** the pad saves 400 ms after the last change and is flushed before Stop, Write note, Retry and a meeting change, but not when the window closes, so a line typed in its last 400 ms is lost. First check what pywebview still delivers while the window closes (a spike: never invent the API), then flush there.
- **Pasted notes can crowd out the call:** every prompt about a meeting carries every note, and on the parts path before, after and context notes go to every part (RB36); nothing bounds their share of A0 (`notes/user_notes.py:91`, `notes/mapreduce.py:99–108` and `241–248`, `notes/ask.py` `_parts_prompt`). About 6 pasted pages (~22k characters) send a 45-minute call to parts (about 5 minutes instead of 1.5); about 15 (~60k) put every part over the budget, so the note fails `too_long` and asking fails too, and neither message says the paste is the cause. Cap what context notes add to A0 (their first N characters, then "(… pasted text not shown)"), and give "notes too long" a reason code of its own.
- **Links stored before the note's chats:** linking saves the new links before A1 runs (`notes/job.py:250`, `store/notepad.py:149`). When the job then fails (Ollama down, so the links come from time and words alone), My notes shows links the current note was not written with, until the next note links again. Keep the links with the generation.
- **A generation's tokens and seconds miss its failed calls:** a failed list kind (`notes/extract.py:247–251`), the failed A1 of a lists-only note, which records 0 (`notes/writer.py:146–159`), and a cut A1 before its parts (`notes/job.py:161–176`) are not counted, although BUILD.md:515 and DECISIONS.md:447 say "every call". Count them, or say "every call whose reply the note used".
- **The Done carry-over should prefer the latest change:** a rewrite takes the first matching earlier item, newest note first (`store/items.py:54–60`, `143–150`), so a tick in an older note can come back when only the older note matches. Prefer the match with the latest `status_changed_at`; Plan C's Promises page shows these statuses.
- **Print the A1 estimate from the bake-off:** RB64's budget rests on an "A1 estimate" column from a wrapper that was never committed, and nothing in `tools/` prints it. Have `tools/bakeoff_notes.py` print it, so a re-run reproduces the column.
- **Measure the longest embedding inputs with typed notes:** `EMBED_NUM_CTX` (1,536) was sized on transcript windows, but a `[user]` claim's source is now the whole pad (`notes/validate.py:235`), and the meaning check cuts a longer input silently. Measure the longest inputs with typed notes, then raise the context or bound the source.
- **Claims with no content words:** such a bullet fails the word check and becomes a candidate for the meaning check, which no test covers (`notes/validate.py:245–248`, `383–389`); it still needs its numbers and names. Leave such claims out of the meaning check, or test them.
- **Pastes at the pad's limits:** the short tail of a split paste (500 characters or fewer) is stored as a typed line, so it can be linked and quoted (`frontend/src/notepad.ts:61`, `store/notepad.py:93`): cut a long paste into near-equal pieces, or keep every piece of a split paste as context. Near 2,000 lines a split paste drops what doesn't fit without a word, and a drag-and-drop skips the paste handler, so a long drop is neither marked nor split, and `maxLength` cuts it (`frontend/src/components/NotepadView.tsx:134`, `178`).
- **For M4, the shared context returns its transcript:** the note job and asking read the transcript twice, once themselves and once in `meeting_context` (`notes/job.py:250–251`, `services/ask.py:244–247`). Both take the current version, so they agree until re-transcription (M4) can add a version mid-job. Have `meeting_context` return its utterances and version.
- **For user templates (M5):** the three list sections still carry instructions that contradict a4-v2, which no model sees since A1 v4 shows only the synthesis sections (`notes/templates/one_on_one.yaml:14`, `general.yaml:10`); the extraction-section rule is built in three places (`notes/job.py:98`, `notes/writer.py:165`, `Template.synthesis_sections`); template ids are not checked against the known sections; and the long path ignores `item_kinds(template)` (`notes/mapreduce.py:168–180` against `notes/job.py:177`). Settle them when owners can write templates.

## Promises and people, later (2026-11-28)

- **A brief before the 1:1, from the calendar:** a brief is written when the owner presses Write a brief. With calendar access (a new permission and integration, local first), Evra could write it shortly before a 1:1 the calendar shows with someone named, so it is ready when the call starts.
- **A "before" agenda per person:** lines typed before a call are that meeting's `before` notes. A pad that belongs to the person, carried from one 1:1 with them to the next (what to raise next time) and read by their brief, can now hang off their page, since people exist.
- **A reminder when a due date passes:** a promise's due date is free text, as it was said ("by Friday", "next week"). A reminder needs it read as a date from the meeting's day, then a quiet notice (the rail's count, or the tray) once it has passed. Due dates read as dates come with the Assistant's step 1 (`due_on`), and reminders with S23 (step 3).
- **Deleting a meeting must reach its briefs:** deleting a meeting (BUILD.md §8.2, not built yet) must also delete or rewrite the briefs that cite it. `brief` has no foreign key to `meeting`, because a brief's meetings are a JSON list. Until then the page drops a missing meeting's link, but the point's text stays.
- **A13 v3 on more 1:1s:** v3 was measured on one synthetic person, with two 1:1s and with one (DECISIONS "Prep brief A13 v3"), and at temperature 0 its runs repeat. Check over a few weeks of real 1:1s which promises it raises (it picks the ones due soonest), and whether a promise carried over from the meeting before is raised often enough.
- **The "1:1 with " lead is cut from `withPerson("")`** (`MeetingView.tsx`): correct in English, but a language may put the name first. It needs a string of its own when the i18n layer (BUILD.md §8.4) comes.
- **`index.css` is 643 lines,** past the ~500 guide (it was 606 before the tab strip's rules). Move the meeting view's rules (the head, tabs, sheet and transcript rows) into a file of their own, keeping their order in the components layer.
- **The tab strip's two thresholds** (35rem and 33rem, `index.css`) rest on the English strings' and the bundled fonts' measured widths, with at least 11px to spare for a four-digit line count. Measure the strip again when the strings are translated (BUILD.md §8.4) or a font changes.
- **`tabular-nums` does nothing on the body font as shipped:** Libre Franklin's latin subset seems to lack the `tnum` glyphs, so digits keep their own widths (the line count, the date line, the rail's count, the meeting list's times). A build with `tnum` goes through the licence gate.

## The Assistant, later (2026-12-01)

The spec is `docs/superpowers/specs/2026-12-01-assistant-page-design.md`; the decisions are DECISIONS 2026-12-01, "The Assistant replaces People (C8a)" and those after it.
- **Drop the unused `brief` table** once a release has shipped without the person page. Nothing reads or writes it after step 1, and a forward-only migration can't bring the owner's briefs back.
- **Merge two spellings of one person.** Until then the "with" control fixes a meeting at a time, and Rename everywhere refuses a name that is taken.
- **Deleting a meeting must reach unsaved chats:** when meeting deletion is built, it must also remove the answers that cite the meeting from chats kept in memory ("Don't save this chat"). Stored chats are handled by migration 0005's trigger in step 1.
- **S16, automatic routing** between My meetings and General, once a routing test reaches about 95%.
- **S17, a model tool loop,** behind S19 and a 50-case local tool test that includes questions needing no tool and a transcript line that tries to order one.
- **Reminders while Evra is fully closed,** through Windows' own scheduler. The tray keeps Evra running for them first (`docs/superpowers/specs/2026-12-29-chat-tasks-design.md`).
- **Remind me on a promise from a recorded meeting,** from its Promises row, and repeating reminders.
- **Spoken replies** (Q9), with Phase 3's Solo mode.
- **Ask back from code too:** the plan call asked back in 5 of 8 cases (DECISIONS "The plan call (A14) measured"). Code could catch two of the misses itself: a first question whose subject is only a pronoun, and a weekday with a person when none of that person's meetings fell on it. Measure it on the same cases.
- **`truncate: false` for notes and asking too:** Ollama silently drops the oldest turns, or cuts one long message to half the context, when a prompt is too long (DECISIONS "The Assistant spike", Q5). The note job and asking count first and stay under their budget, but an undercount would be cut without a word. Send `truncate: false` there too, and read its 400 as `too_long`.
- **Done promises in list answers:** a list answer shows the rows open now, and one done or set aside since is counted in a line ("2 done or set aside since"). Showing them struck through, with Undo, needs the list to keep done rows.
- **Look deeper (S19, step 2):** the chips after a grounded answer, and the run that reads every meeting in scope, with its offer and estimate (C13a).
- **Search and export (step 2):** chats searched by their text, and a chat exported as Markdown (C10a); transcript search across meetings (S3).
- **Think first (S21, step 2):** a toggle per chat; turning it on re-reads the whole prompt once ("The Assistant spike", Q2).
- **Instructions (S11, step 2):** "Remember: …" and `/remember`, the list to edit them, and their place in both system blocks (C12a; the `instruction` table is in 0005).
- **Cards for proposed actions (S12, step 3):** step 1 records a plan's action on its answer and changes nothing; step 3 shows it as a card the owner confirms.
- **The plan's remaining misses** (DECISIONS "The Assistant, step 1 measured"): a list over a date planned as a topic; a fact planned as `general`; a fact planned as a topic rather than a detail; one meeting named of two; open questions added to a promise list (q07). The side is now read from the owner's words (final review). Code could read a date with "decided" as a list; measure it on the same cases.
- **"With {label}" widens one person's promises:** promises "with" a label and no side words become both sides of that 1:1 (`plan.side_in_words`), so a plan for Lee's own promises asked as "What did Lee promise in my 1:1 with Lee?" is widened to both sides. Read the subject before the "with".
- **A side shouldn't drop the other lookups:** `lookups.list_answer` lists promises alone for a plan with a side or overdue, so "What did I promise and what did we decide last week?" loses its decisions, with no line saying so. Better: collapse only for overdue (only a promise can be), keep decisions and open questions for a side, and re-measure "What does Priya still owe me?".
- **A rewritten note, an old chat's list:** writing a note again makes new `action_item` ids, so an older chat's promise list counts every row as "N done or set aside since" (`ListRows.tsx`). Match the rows on what they carry, or word it "no longer in the list".
- **Label words that trigger the My meetings offer:** `sounds_like_meetings` takes every word of every label, so "Al", or the "de" and "la" of "Anna de la Cruz", offer Ask My meetings instead on unrelated questions. It needs a minimum length or a stop list.
- **A15's block head:** the prompt still says a block's head is "title and date", where since RULING 14 it also says who the meeting was with (the one line that tells the model who "Them" is), and it promises "…" where lines are left out though the edges are unmarked. A version bump and a re-measure.
- **The topic bar on real meetings:** `TOPIC_MIN_SCORE` 0.85 was calibrated on the synthetic fixture alone (absent topics up to 0.81, present from 0.87), a thin margin. Recalibrate on the owner's real meetings, as `calibrate_semantic` does for the meaning check.
- **Files over about 500 lines:** `assistant/reply.py`, `services/assistant_reply.py`, `services/assistant.py`, `frontend/src/bridge.ts` and `frontend/src/index.css`. The seams: reply.py's General path and fold into their own module; assistant_reply.py's live view and seq; assistant.py's warm-up (prepare and prefill); bridge.ts's Assistant types; index.css's Assistant page rules.
- **Topics by words alone:** without the embedder the bar is 0.5, and some present questions score under it (q33 0.46, q23 0.16 on its own meeting), so they answer "nothing on this". Dropping the scope's label names lifts standalones (q33 0.30 → 0.46) but not enough; a second look at the words-only score is needed if the embedder is ever off for long.
- **Seen in the window (step 1):** due words show as said ("today", "Thursday") on old meetings' rows, here and on the Promises page, and could show their date once `due_on` has one; at 1100 px "More detail" wraps onto its own row; Ask in General stays after it is used.
- **Not planned (spec §10):** anything on the network (web search, page fetch, cloud models, mail, calendar sync; C11a), memory the model writes (C12a), personas, a prompt library, artifacts or code execution, and a second model.

## First-run setup, later (2026-12-05)

The spec is `docs/superpowers/specs/2026-12-05-first-run-setup-design.md`; the decisions are DECISIONS 2026-12-05.
- **Pin the Ollama models.** Setup pulls a model by its tag, and the Ollama library republishes tags. gemma4:12b pulled on 28 September and on 5 December are different builds: new weights and projector blobs, plus a draft model (`draft_num_predict` 3). Pin each model's manifest digest in `models.yaml`, as the engine's files are pinned, and check it after the pull.
- **Measure on real cards.** The thresholds rest on the memory each model used on the dev PC's 12 GB card. Emulating a smaller card with `OLLAMA_GPU_OVERHEAD` had no effect on Ollama 0.34.4. Needed: real 8 GB and 6 GB NVIDIA cards, an AMD card and an Intel Arc card (both through Vulkan), and a 16 GB PC without a graphics card.
- **Best partly on the card for 8–10 GB cards,** offered (not suggested) once its speed there is measured. Today those cards get Light, and can't choose Best.
- **A middle profile** for 8 GB cards, once a 7–9B model writes an hour-long note within the reply limit. qwen3.5:9b didn't (cut off past about 40 minutes in one pass, and in the combine step for an hour in parts). Tuning A1 and A3 for it is the other way.
- **ROCm for AMD cards** if it measures faster than Vulkan there (Ollama's ROCm build is a separate, larger download).
- **Arm64 PCs** get transcripts only: Ollama's Windows GPU build is x64.
- **The check's place with draft models:** `/api/ps` reports a gemma4 model with a draft as mostly off the card. Read the card's own counter where there is one.
- **Model housekeeping:** remove the models of a setup the owner left (asked first), choose the models folder, clean up partial downloads Ollama keeps (`OLLAMA_NOPRUNE`).
- **Light's Assistant and topics never discussed:** qwen3.5:4b's plan call took all six such questions as General ones or asked back (gemma4:12b: six of six searched, then "not found"). Fix it with a code rule (a My meetings question naming nothing in any list is searched before it is called General) or a plan-call prompt measured on it; also its dates (4/6) and exact lists (12/20).
- **Switch engines in Settings** (the owner's Ollama or Evra's own), and resume a stopped run after Evra restarts.
- **A setup run while recording:** a run started from Settings goes on while the owner records, so the check's model load can compete with a note for graphics memory. Hold the check until the note is written.
- **Ollama version bumps:** re-pin with `tools/pin_engine.py`, re-measure the profiles, and move the minimum for the owner's Ollama with it.

## The welcome, later (2026-12-05; a card in the main window since 2026-12-06)

The decision is DECISIONS 2026-12-06, "The welcome moves inside the main window".
- **Give the note model the owner's name.** The transcript and the note still say You. Measure first whether naming the owner in the prompts changes the notes, and how a misheard name in the transcript is handled (PROGRESS, 2026-10).
- **Tell a blocked microphone from a quiet room.** A quiet room here measured −96.5 dBFS, with no block of exact zeros. Measure what Windows sends when it keeps desktop apps from the microphone (exact zeros, or an error); if the two differ, the check can say which it is.
- **Remember where the main window was** and its size, and open it there.
- **Voice enrolment and the retention choice** belong on the welcome card when they come (BUILD.md §8.4, M4).
- **The smallest window:** shrunk to 720×480 during the welcome (a 706×443 page), the card is 658×395. Setup's bar then takes two rows and the choices scroll from their first line. Letting the bar drop the download size there (each choice shows its own) would keep it to one row.
  - The rail's fine print (where the files come from) is out of reach there. Measured in the real window: the card ends at 419px, the steps at 400, and the fine print runs from 400 to 502 in a rail that doesn't scroll. Letting the rail scroll would fix it without making the card bigger.
- **A screen shorter than the window.** The main window opens 1100×720, which is taller than the work area of a 1920×1080 screen at 150% (672 logical pixels above the taskbar). Its bottom, and the card's last few pixels, would sit under the taskbar. This predates the card, but the first run now depends on it. Shrink an oversized window to its work area when placing it, and run the welcome on such a screen. Untested: this PC's work area is 1707×1019.
- **A work account's "Last, First" name** is offered as Windows gives it, so the greeting would read "Rivera, Sam, press Record…". Skip names with a comma or brackets, or turn a lone "Last, First" around.
- **Where Windows finds the name.** On a PC joined to a work domain, Windows may ask its domain controller for the display name, and off that network the answer may take seconds. Evra sends nothing either way, but the bridge's "a local call" wording needs a spike on such a PC.
- **The review's smaller items (2026-12-06):**
  - Under `--debug`, Ctrl+J opens WebView2's downloads panel over the card: the card's guard returns before the shortcut's `preventDefault()`.
  - With no greeting (a first run on a folder that has meetings), the focus falls to the page when the welcome leaves. The greeting's own focus moved to a layout effect on 2026-12-06, after its test failed under load.
  - About ten effects still move the focus in a passive effect (Settings' and setup's headings, the meeting's tabs, the notepad, the chat list, among others). Two of that pattern failed under load, 5 runs in 72, until they became layout effects (2026-12-06): the greeting's, and the name editor's return to its button. The rest can race the same way whenever their update comes from a timer or a reply rather than a click.
  - DESIGN.md's type scale ("Cover name") still gives it as 120px; it is `clamp(5.5rem, 11vw, 7.5rem)`, as the "Welcome card" section says.
  - Untested: a saved name arriving after Windows' name replaces a draft that is still Windows' name; and the leave that ends on the scrim's own `animationend`.
  - `AssistantBox.test.tsx` timed out at 5 s in two of the reviewer's three full vitest runs ("starters show only with data"), then knocked over the next test. It passes alone, and in every `check.py` run here.

## Fix-now follow-ups (2026-12-06)
- **Coarser date groups in the rail:** day headings for the last week, then "Previous 30 days", then one heading per month ("October 2026"), as Apple Notes does. Every date outside the current year shows its year since 2026-12-06, so no two days share a heading, but a long list still has one heading per day.

## Web answers, later (2026-12-09)
- **A keyed search engine (Brave)** as an extra source for any open question, once the owner wants keys; the plan's shape (`wikipedia`, `news`, `weather`, `rates`, `pages`) would gain one field.
- **Prices and scores:** stock, crypto and product prices and live sports scores have no keyless, allowed source; the answer says so for now.
- **Open-Meteo:** Open-Meteo's free tier is for non-commercial use; commercial use needs its paid plan or another weather source.
- **Follow-up questions for the web plan:** the plan sees only the latest question, so "what about next week?" plans nothing. Give it the owner's previous one or two General questions as context (and change the README wording when built).
- **A source cache** so Regenerate, Shorter and More detail do not look the same things up again (today each plans and looks up afresh).
- **Pasted PDFs** (a link ending in `.pdf` is skipped with a note today).

## From the competitor review (2026-11-10)
The full list (100 features, with links) is in `private/research/reports/`.
- **Switch the microphone during a recording.** The picker is locked while recording, so a headset that drops can't be swapped mid-call.
- **Gaps with no plan yet** that comparable apps cover: exporting files (PDF, text, Markdown), importing an older audio file, and detecting a meeting and asking first. (One action-item list across meetings is now the Promises page, 2026-11-27.)

## Documents, later (2026-12-25)
- **OCR:** scanned pages have no text layer and are skipped; the Documents page says how many.
- **.doc and .ppt:** the old Office formats are refused.
- **Spreadsheets:** not read.
- **Folder watching:** files are added by hand, one or several at once.
- **Documents in General:** only My meetings searches them.
- **Documents with dates:** a date in a question narrows meetings only; every document is searched.
- **Drag and drop:** left out because pywebview gives a dropped file's path only after a Python-side handler, matched by file name (DECISIONS 2026-12-13).
- **Meals and similar rules go to General (x05):** the planner knows the documents' names, but "What is the daily meal allowance when travelling for work?" still went to General in ten of ten runs. No document answers it, so the harm is a general answer where "not found" is right.
- **Near-miss answers:** x02 is fixed, but a question answered nowhere can still get a true fact about something close (h21: audit log, answered with the access log; h22: desktop app, answered with the mobile app).
- **A meeting and a document together, what is left:** 4 of 10 held-out questions still miss a half (h03, h05, h07, h09; DECISIONS "Answers from a meeting and a document together"). h03 needs two facts compared. Write new questions before tuning on these.
- **Facts from a long call:** with the embedder on, 6 of 13 facts of the 60-minute call reach the model; by words alone it was 10 of 13. Find out why the embedder makes it worse there.
- **Numbers and names in the check:** "phase two, three teams" reads as the number 5; a wrong "May" is never caught, because it is also a verb. Both are older than documents.
- **Odd characters in names:** bidi and zero-width characters in a file name or title reach the prompt.
- **Two real-time tests fail when the CPU is full:** `test_gather` (failures keep tool, url and code) and `test_session` (real-time run).
- **Say when memory is short:** if Windows can't reserve about 8 GB, gemma4:12b fails to load with a CUDA error. Tell the owner to close programs instead of a plain failure.
- **Remove just as a read starts:** if the reader takes a document a moment before Remove's cancel registers, the read keeps a Word or PowerPoint file open and its copy stays until the next start's sweep. Delete the copy whenever a read ends and its row is gone, not only after a cancel (final re-review N1).
- **Reading progress for Word, Markdown and text:** they have no pages, so the row only says Reading.
- **Passage size and floor on real documents:** the made-up pages are all under 1,000 characters, so 1,600 against 1,000 is still unmeasured.

## Evra's voice, later (2026-12-29)

- Saying a sentence can't be abandoned halfway; its sound is dropped instead.
- A voice file damaged after its download can't be repaired from the window: Play fails each time and Download doesn't come back. Check the files again after a failure, and offer the download when one is wrong.
- Stop on a stalled download waits for the connection's own timeout, up to 60 s (first-run setup too).
- Said oddly, meaning still clear: "5.30pm", "UTC+5:30", "Jan 5-Jan 9", "2-for-1", "1,5 hours". Said wrong but rare: "on 3/4" is three quarters and "6/7 Jan" is six over seven. Talk's instructions should ask for month names and whole words.
- First-run setup calls two kinds of damaged archive (a broken first block, a cut-short file) "stopped unexpectedly"; the voices' download says damaged.

## Talk, later (2026-12-30)

- Kokoro as a second voice engine, with a word list whose licence is clear (DECISIONS "Kokoro is left out").
- Keep a sentence still being spoken when End talk or Record is pressed: the listener would have to hand over the unfinished stretch.
- Other voices or a radio near the microphone keep joining the question. A limit on how long a question may grow before Evra answers would help.
- "Uhh", "Ummm", "Err" and "Mm" with a full stop end a turn after 0.7 s, as finished words do.
- The player adds about a tenth of a second or more between two pieces, since each opens its own stream (`speech/player.py`); not measured yet.
- `list_mics` is empty when a sound device is busy on both tries: say that it is busy instead.
- Typed words that land between two spoken stretches of one turn can show twice until the chat is opened again.
- Two unlikely orders in `useTalk.ts` when a call goes unanswered for 18 s: a "couldn't start" line that is wrong, and a late `busy` that ends a running talk.
- `talk_end` names no talk, so a late one could end the talk after it.
- Refuse a database newer than the code, saying so, instead of opening it. A version from before Talk shows a chat holding a cut or skipped answer as if it were still being written.
- When meetings can be deleted: an answer stored by a talk just after its meeting went must be stored as removed (`talk/keeper.py`).
- A topic with several points takes a talk in My meetings 11 to 13 s: try saying the first point while the rest is written.

## Tasks and reminders, later (2027-01-02)

- Change under a task moves its reminder only. Its words, its due day and who it is for are changed by saying so in the chat.
- Take "remind" and "add a promise" out of the planner (A14), and measure the plans again.
- Once a chat is deleted, writing its note again can bring back a next step whose task was undone there (in the note only, with no reminder).
- When meetings can be deleted: a chat's note must lose the lines copied from that meeting's answers also when the chat was deleted first, and so must the answers on that note's Ask tab.
- A reminder asked for in a talk that a recording or closing Evra ends at once is found only with the next typed reply in that chat, and not at all once Evra has closed.
- A task saved in a chat that the note's model misses is not added to the chat's note. A yes given more than three turns after Evra's idea is not found.
- A Windows shutdown that another program cancels leaves Evra hidden without its icon, and so without notifications, until it is started again.
- "At midnight", "this weekend" and "the night before" are not read: Evra asks for a time.
- The installer must write its own start command (`ui/startup.py` uses this Python).

## Web searches, later (2027-01-02)
- The guard that keeps meeting words off the web compares words as written: a name written in small letters in a My meetings answer gets past it. So does a name in a General answer that repeated a My meetings answer deleted since.
- The web guard misses a name spelled another way (Søren and Soren, Müller and Mueller), and what was only in the summary of a chat continued, or in a choice clicked, before the guard existed.
- A capital at the start of a sentence makes a name of an ordinary word ("Budget is fixed."), so a harmless search for it is held back.
- A reply cut off while it is still being written keeps its words, but not its sources and searches.
- Spoken news takes up to 10 s: two searches and a long read. A smaller token budget for a talk's sources would shorten it.
