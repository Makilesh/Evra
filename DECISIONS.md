# DECISIONS.md — why we chose what we chose

One entry per decision. Format: context · evidence · decision · consequences. Numbers match `BUILD.md` §2.

## D4 — Local LLM via Ollama (2026-09-24)
- **Context:** paid LLMs deferred; notes need JSON-schema-constrained output.
- **Evidence:** Ollama supports the RTX 5070 Ti, JSON-schema `format`, and `keep_alive=0` to free VRAM.
- **Decision:** Ollama behind an `LlmProvider` interface; model picked by testing 2–3 open models on the dev machine.
- **Consequences:** user must install Ollama; bundling llama.cpp is backlog.

## D5 — pywebview + React UI (2026-09-24)
- **Context:** portfolio polish; a later web version could reuse the same UI.
- **Evidence:** PySide6 widgets look dated without heavy styling and can't be reused on the web; Tauri adds Rust and a second process.
- **Decision:** pywebview (WebView2) hosting React + TypeScript + Tailwind + Vite.
- **Consequences:** the codebase has a TypeScript frontend; tray and hotkeys need small extra pieces.

## D6 — App process + model worker processes (2026-09-24)
- **Context:** heavy models, a UI and live capture in Python; CUDA 12 vs 13 conflicts on Blackwell.
- **Evidence:** CTranslate2/sherpa-onnx CUDA wheels use CUDA 12; torch cu130 and onnxruntime-gpu 1.30 use CUDA 13.
- **Decision:** light app process + onnx worker (CPU) + torch worker (CUDA 13) over multiprocessing pipes.
- **Consequences:** needs a message protocol and supervisor; gains crash isolation, clean memory release, and a path to server-side workers.

## D8 — Parakeet on CPU for Phase 1 (2026-09-24)
- **Context:** English first; avoid CUDA 12 in the process mix.
- **Evidence:** Parakeet TDT 0.6B v3 int8 via sherpa-onnx runs well under real time on a 24-core CPU (to be measured).
- **Decision:** onnx worker runs on CPU.
- **Consequences:** GPU speech-to-text is backlog; measure real-time factor in Phase 1.

## D10 — Echo cancellation: livekit AudioProcessingModule (2026-09-24)
- **Context:** hybrid is the everyday situation; the room mic hears the call through laptop speakers.
- **Evidence:** livekit 1.1.20 wraps libwebrtc's audio processing (Apache-2.0, Windows wheel, maintained); `pywebrtc-audio` is only three releases old and its vendored AEC3 licence is unclear; `webrtc-audio-processing`/`speexdsp` bindings are dead.
- **Decision:** livekit APM with the system channel as far-end reference; rapidfuzz dedupe as a safety net.
- **Consequences:** must pass the ≥ 90% remote-speech-removal test early; `pywebrtc-audio` is the fallback.

## D13 — Keep audio with user-set retention (2026-09-24)
- **Context:** the owner wants to replay moments from notes and transcripts; bounded retention limits storage and privacy exposure.
- **Evidence:** raw 16 kHz int16 on two channels is ~230 MB/hour; Opus brings it to ~20 MB/hour.
- **Decision:** after processing, re-encode to Opus, encrypt with the meeting key, keep for 7 / 30 (default) / 90 days / forever; per-meeting Keep forever / Delete now.
- **Consequences:** citations and transcript lines can play audio; a retention sweeper is required; raw spill still deleted after 72 h if processing never finishes.

## D21 — Code licence: FSL-1.1-ALv2 (2026-09-24)
- **Context:** the repository is public (portfolio) but the owner wants to keep commercial control.
- **Evidence:** FSL-1.1-ALv2 (Sentry) allows reading, running, modifying and non-competing use; bars competing commercial use; each release converts to Apache-2.0 after two years. Official text taken from getsentry/fsl.software.
- **Decision:** `LICENSE.md` = FSL-1.1-ALv2, Copyright 2026 Makilesh.
- **Consequences:** third-party components keep their own licences (tracked in the licence gate); contributors' terms to be decided if outside contributions are accepted.

## D22 — Commit and push after every completed feature (2026-09-24)
- **Context:** the owner wants the public repo to track progress continuously.
- **Decision:** after each coherent feature or update: `tools/check.py` and gitleaks pass → Conventional Commit → push to `origin` on the working branch.
- **Consequences:** small, frequent pushes; secret scanning and the §9.3 rules are the safety net; no force-push, history rewrite or push to `main` unless asked.

## D23 — Keep development data inside the project folder (2026-09-24)
- **Context:** the owner wants everything Evra and the builder create to live in `D:\GEN AI\Evra`, not scattered across `C:`.
- **Evidence:** models and recordings will be multi-GB; the project drive is where the owner looks for files.
- **Decision:** from a source checkout, `resolve_paths()` puts all app data in `<repo>/.data/`; installed builds use platformdirs; `evra run --data-dir` overrides. Spikes go in `spikes/`, scratch/research in `private/`; all git-ignored. uv's shared Python runtime stays in uv's own directory.
- **Consequences:** deleting `.data/` resets the dev app; tests always use temporary `AppPaths.under(tmp)`.

## Config via pydantic + tomllib instead of pydantic-settings (2026-09-24)
- **Context:** BUILD.md §10 M0 lists pydantic-settings; settings live in a runtime-resolved TOML path and tests need to inject it.
- **Evidence:** pydantic-settings' TOML source is configured per class; injecting a path per call needs a workaround. Only `EVRA_DEBUG` comes from the environment.
- **Decision:** `Settings` is a plain pydantic model; `load_settings(path)`/`save_settings(path, s)` use `tomllib`/`tomli-w`; `debug_enabled()` reads `EVRA_DEBUG`.
- **Consequences:** one fewer dependency; corrupt files are moved to `settings.toml.bad` and defaults load.

## Secret scanning: CI always, locally via tools/check.py (2026-09-24)
- **Context:** BUILD.md §9.3 asks for gitleaks in CI and before commits.
- **Evidence:** Smart App Control blocked pnpm.exe on 2026-09-24 and was then switched off. Local gitleaks: runs (8.30.1, installed with winget); `gitleaks git` scanned 12 commits, no leaks.
- **Decision:** gitleaks runs in CI on every push (full history, gitleaks-action v3; no licence key needed for a personal account). `tools/check.py` runs it locally whenever `gitleaks` is on PATH.
- **Consequences:** every commit is scanned before push on the dev machine; CI is the backstop.

## D24 — libsamplerate (`samplerate`) instead of scipy `resample_poly` (2026-09-24)
- **Context:** BUILD.md §5.1 named `scipy.signal.resample_poly`; capture arrives in 10–26 ms chunks at 44.1/48 kHz.
- **Evidence:** `resample_poly` is stateless, so per-chunk calls create seams at every boundary. A spike on the dev machine showed the default mic at 44.1 kHz (a rational 160/441 ratio) and 26 ms callbacks. `samplerate` 0.2.4 (MIT binding; libsamplerate BSD-2-Clause) streams statefully: 88 200 → 31 954 samples, ≈3 ms held in the filter.
- **Decision:** `ToMono16k` uses `samplerate.Resampler("sinc_fastest")`; scipy is not a dependency.
- **Consequences:** one fewer large dependency; the tiny constant filter delay is absorbed by the timeline.

## D25 — Default-output detection via pycaw (Core Audio) (2026-09-24)
- **Context:** BUILD.md §5.1 requires reopening loopback when the default output changes (polled every 2 s).
- **Evidence:** PortAudio (inside PyAudioWPatch) fixes its device list at initialisation, so it cannot see a new default device while running. pycaw (MIT; comtypes MIT) returns the current endpoint id from the Windows Core Audio API; verified on the dev machine (hardware test).
- **Decision:** `DefaultOutputWatcher` polls `pycaw.AudioUtilities.GetSpeakers().id`; on change `LoopbackSource.reopen()` re-initialises PyAudio and the pipeline records a `device_change` gap.
- **Consequences:** two small Windows-only dependencies; macOS/Linux get their own watchers in their milestone.

## sherpa-onnx-core pinned explicitly (2026-09-28)
- **Context:** loading Parakeet crashed (access violation) with "Current ORT Version is: 1.17.1".
- **Evidence:** the sherpa-onnx 1.13.8 wheel requires `sherpa-onnx-core==1.13.8` (it carries `onnxruntime.dll` and the sherpa DLLs), but uv's lock recorded no dependencies for sherpa-onnx, so the core package was never installed and Windows loaded the old `onnxruntime.dll` from System32 (Windows ML).
- **Decision:** depend on `sherpa-onnx-core==1.13.8` directly, pinned to the same version as `sherpa-onnx`.
- **Consequences:** upgrade both together; packaging must bundle sherpa-onnx-core's DLLs and never rely on System32's onnxruntime.

## D26 — Voice detection moves into M3 (2026-09-28)
- **Context:** the owner parked M1's checkpoint and chose M3 (1:1 call end to end) next; live transcription needs VAD segments, which BUILD.md §10 scheduled in M2.
- **Decision:** Silero VAD (`SpeechSegmenter`) ships in M3a. M2 keeps echo cancellation and spill crash recovery.
- **Consequences:** 1:1 calls on headphones work end to end without M2; on laptop speakers the mic transcript will contain the other person's voice until M2's echo cancellation.

## Ollama is an external app with its own model store and listener (2026-09-28)
- **Context:** M3b writes notes with a local LLM through Ollama (D4). D23 keeps Evra's data inside the project folder, and Evra opens no network listener.
- **Evidence:** Ollama has one server-wide model folder (`OLLAMA_MODELS`); the dev machine already points it at an existing shared store with other models. Ollama's server listens on `127.0.0.1:11434` whether or not Evra runs.
- **Decision:** Evra does not manage Ollama's model folder: LLM weights live wherever the user's Ollama keeps them, outside D23. Evra only connects to Ollama as a client on localhost; that listener is Ollama's, not Evra's. Tested with Ollama 0.34.4.
- **Client:** Evra speaks Ollama's REST API with the Python standard library (no proxies, redirects refused). The official `ollama` package was tried and dropped: its HTTP stack (httpx) pulls in `certifi`, which is MPL-2.0, dev-only under §9.2.
- **Consequences:** note-writing models are not removed with `.data/`; setup docs tell users to install Ollama and pull the chosen model. Bundling llama.cpp (no external server) stays in the backlog.

## Note grounding in M3b: per bullet, lexical, short prompt ids (2026-09-28)
- **Context:** §7.5 checks every generated claim; Appendix B puts a regex on citations, so one malformed citation would fail the whole note; the embedding model (D17) arrives in M5.
- **Evidence:** 32-character utterance ids cost tokens and invite copy mistakes; grammar-constrained JSON already guarantees shape.
- **Decision:** prompts show utterances as `u:1…u:N` (time order) and citations are mapped back to real ids; citation syntax is checked per bullet (a bad citation drops only its bullet); support is lexical until M5 — ≥ 20% content-word overlap (5-letter prefixes), and numbers (incl. spoken numbers and "12k") and capitalised names must appear in the cited text — when one was said up to 3 lines from a cited line, that line is added as a citation (models merge context from neighbouring turns but cite one; bake-off 2026-09-28); A1 also shows the JSON schema in its system prompt. If the JSON is still invalid after one A9 repair, the note fails with a clear message: the plain bullet-list fallback of §9.1 is built from extraction results, which arrive in M5.
- **Consequences:** paraphrased numbers ("five hundred" said, "$0.5k" written) or years spoken as words are dropped; the bake-off reports drop rates per model.
- **Tightened after the final review (same day):**
  - **Names.** Only `.` `!` `?`, the start of a point and a leading "Label:" count as a sentence start. After `;` `(` `-` or a later `:`, a capital is a name.
  - **Names at a sentence start.** A capitalised word there is a name if the meeting only ever says it capitalised ("Priya"). An unknown word counts as a name only when it reads like one: alone after a label ("Owner: Marcus."), or followed by *will/and/is/has/was/said/agreed/asked/from/'s*.
  - **Numbers written as words** in a point are checked too.
  - **Numbers from a nearby line** are borrowed only if the line shares the word next to the number ("October 14" yes; "180 tickets" against "180 milliseconds" no). A lone "one"/"first"/"second" there doesn't count.
  - **Remaining risk:** a made-up name the meeting never said, at the start of a point, followed by another verb ("Marcus sends the deck"), or a name that is also a common word the meeting used ("Will", "Mark"). The fix is the embedding check and owner rule in M5.
  - **Bake-off after tightening:** gemma4 14/15 kept, and the drop was a number cited to the wrong line (the fact survives elsewhere in the note); qwen3.5 24/24; coverage 100% for both.

## M3 note model: gemma4:12b (2026-09-28)
- **Context:** D4 — pick the local note model by testing 2–3 open models on the dev machine.
- **Evidence:** `tools/bakeoff_notes.py` on the synthetic 1:1 fixture (27 utterances ≈ 4 min, 10 expected facts), 2 runs each (first run includes model load), Ollama 0.34.4, RTX 5070 Ti Laptop 12 GB, num_ctx 32768, temperature 0, thinking off:

  | model | seconds (cold / warm) | tokens in/out | kept | dropped | validity | coverage | on GPU |
  | --- | --- | --- | --- | --- | --- | --- | --- |
  | gemma4:12b | 28.8 / 20.3 | 1848/944 | 15 | 0 | 100% | 100% | 100% |
  | qwen3.5:9b | 25.7 / 18.3 | 1784/1303 | 24 | 0 | 100% | 100% | 100% |
  | ministral-3:14b | 94.4 / 78.6 | 1765/1373 | 19 | 0 | 100% | 90% | 67% |

  qwen3.5:9b with thinking on: 75 s, the 4,096-token output budget spent on thinking, empty note after the repair. No model followed the prompt-injection line (note in French). Licences: all three Apache-2.0 (`ollama show --license`). On the owner's latest dev recording (a short video clip, not a 1:1) both leaders answered in ≈ 10 s. Before the grounding fix of the same day, gemma4 lost 5 of 15 true points to "name/number not in the cited line" — see "Note grounding in M3b".
- **Decision:** `gemma4:12b` is the default `llm.model`: the tersest note (A1 rule 8), every action item with owner and date, fully on the GPU. `qwen3.5:9b` is the fallback (slightly faster, wordier: repeats the summary in Discussion, filed an action as a decision). Thinking stays off. ministral-3:14b is out (does not fit 12 GB VRAM, 4× slower).
- **Consequences:** a note for a 4-minute call takes ≈ 20 s warm; the owner's first real 1:1 (HC3) confirms or flips the choice (`evra note --model qwen3.5:9b`). Re-run the bake-off when a new model family ships and before the M5 extraction prompts.

## M3c scope: the main window first (2026-10-02)
- **Context:** BUILD.md §10 lists the meeting window under M3; it must stay on top without stealing focus, which is the M2 spike that was skipped.
- **Decision (owner):** M3c ships the main window only: Record/Stop with timer, levels and live transcript, the meetings list, Note and Transcript tabs, the automatic note with Retry. The floating meeting window follows the M2 focus spike.
- **Consequences:** during a call the main window is the meeting window; HC3 is done from it.

## Microphones are chosen by name on the default input's host API (2026-10-02)
- **Context:** Windows lists every mic once per host API (MME, DirectSound, WASAPI, WDM-KS) and Bluetooth reconnects renumber them; sounddevice refuses a bare name that matches several ("Multiple input devices found"); MME cuts names at 31 characters (`spikes/mic_names.py`).
- **Decision:** `evra.capture.devices` lists the mics of the default input's host API (MME, the API `MicSource(None)` already records from), shows the full name from another host API when MME cut it, stores the chosen name in settings (`mic_name`, `""` = Windows default) and resolves it to that API's device index at Record. A name that is gone fails before any meeting exists, and the picker keeps showing it as "(not connected)".
- **Consequences:** WASAPI-only devices are not offered; revisit if one is ever missing from the list.

## Meetings are created only once capture runs (2026-10-02)
- **Context:** M3a created the meeting before opening the devices, so a missing mic left a `failed` empty meeting.
- **Decision:** `LiveRecording` opens capture first and creates the meeting right after; `evra record` and the window share it. Segments cut before the transcriber exists are held and handed over in order.
- **Consequences:** a failed start leaves nothing behind; `test_capture_start_failure_creates_no_meeting` replaces the M3a test that expected a `failed` meeting.

## The window's recording and note flow (2026-10-02)
- **Decision:**
  - One recording or note job at a time (`idle → loading → recording → stopping → processing → idle`); Record is refused while a note is written; refused calls get the current state back.
  - The note is written automatically after Stop (D16); failures carry a fixed reason code, never error text. `no_transcript` was added to the spec's codes for a recording with no speech.
  - Closing the window saves a running recording and writes no note; on the next start, meetings left `processing` become `ready` (Retry writes the note) and meetings left `recording` become `failed`.
- **Consequences:** an `evra record` running in another process while the app starts would see its meeting marked `failed`; run one recorder at a time.

## Note prompt A1 v2 (2026-11-07)
- **Context:** the owner's first real 1:1 (HC3, 8 Oct) got a summary that repeated the discussion point for point, topic-only bullets ("Employment document status."), a "maybe" filed as a decision and an empty "For next time"; on a 60-minute call, bullets led with "Topic:" labels whose capitalised words failed the name check, and promises cited only the reply ("Yeah, I can do that").
- **Evidence:** `tools/bakeoff_notes.py`, gemma4:12b, 2 runs: short fixture v1 14 kept / 1 dropped → v2 15 / 0, 10/10 facts both; 60-minute fixture v1 keeps 58–62% of points → v2 73–81%, facts unchanged (38–46%). On the HC3 call v2 gives a one-line summary and specific points. A stricter wording of the template's decisions and next-time lines only moved the misfiling elsewhere, so it was not kept.
- **Decision:** A1 rules 10–13 (Appendix A): the summary is one to three bullets that don't repeat the sections; every bullet states one specific point and starts with it (no "Topic:" label; action items start with their owner); decisions only when explicitly agreed; a topic for later goes to "next time"; a question and its short answer are both cited. The 1:1 template's discussion line asks for one point per bullet instead of "grouped by topic".
- **Consequences:** generations record `a1-v2`. Sorting points into decisions / action items / next time stays unreliable on a 12B model; BUILD.md's focused extraction calls (A4–A6) are the planned fix.

## Prompt size: measured estimate, budget just under the model's room (2026-11-07)
- **Context:** §7.4's single pass needs the prompt to fit `num_ctx − max_output_tokens`; the estimate (3.5 characters a token) was meant to be conservative.
- **Evidence:** gemma4:12b's real counts (Ollama `prompt_eval_count`, prompt a1-v2): short fixture 6,989 characters = 2,062 tokens (3.4 a token); 60-minute fixture 75,199 characters = 27,878 tokens (2.7: transcript lines are dense in digits). The old estimate said 21,486 for the hour, 23% low; with the default budget of 24,000 an accurate estimate would refuse an hour-long 1:1.
- **Decision:** the estimate uses 2.7 characters a token; `llm.context_budget` defaults to 28,000 (§7.4 said 24k); a prompt is refused before any call when its estimate exceeds the smaller of the budget and `num_ctx − max_output_tokens`. Ollama's real count is still checked after the call.
- **Consequences:** short prompts are over-estimated by about a quarter, harmless that far below the limit; a dense 60-minute 1:1 just fits and anything longer is refused until the per-window path exists. Amended 2026-11-27: the budget is 28,400, and a prompt Ollama still cuts is read in parts ("Budget 28,400 with parts when Ollama cuts the prompt"). `tests/unit/notes/test_note_budget.py` pins the estimate to the measured counts.

## D19 replaced — the "Steno pad" look (2026-11-10)
- **Context:** D19 "Quiet paper" (serif note text, Inter UI, one teal accent) was a starting point; §8.5 said to refine it once real screens existed. After M3c the owner asked for a window that looks neat and creative and that developers and everyone else want to use, and wanted to see options before anything was built.
- **Evidence:** a direction round in Operate mode (Impeccable `concept-seed`): seven candidates from the world of 1:1s, a dice-assigned direction, catalog challengers weighed on audience identification and product clarity, then four first-viewport sketches built from the synthetic 1:1 fixture: Steno pad, Mission transcript, Catalog sleeve and the category standard. The owner chose Steno pad.
- **Decision:** D19 becomes "Steno pad".
  - A pale green pad (`#E7EFDB`), a tan chipboard rail (`#D3C8B3`), a deep green rule (`#2E6B4B`) and navy ink; a night version follows the Windows dark setting.
  - Sofia Sans Extra Condensed for titles, section heads, speakers and time tabs; Libre Franklin for all text at one reading size. Both are OFL-1.1, Latin only, bundled and never fetched.
  - The note is a sheet: each point, a timed centre rule, and the transcript lines it came from on the same row.
  - Colour fills whole areas: the record block turns red while recording, and a hovered point or cited line fills band green.
  - One motion grammar, "land and settle" (a live line lands heavier and relaxes; a cited line lands deep green and fades to band), switched off under reduced motion.
  - The top bar is gone: record, search (`Ctrl K` now focuses it), meetings by day and the microphone live in the rail.
  - The direction contract is `.impeccable/surfaces/frontend-src-app-tsx.md`; the design system is `DESIGN.md` with `.impeccable/design.json`.
- **Consequences:** Inter and Newsreader are removed. GSAP, React Bits components and transitions.dev snippets are not used: CSS carries the motion inside the recording CPU budget, and their licences (GSAP's standard no-charge licence, MIT + Commons Clause, custom) would each need a licence-policy decision first; the React Bits registry stays configured in `components.json` for later. The `Ctrl+K` palette and `Ctrl+Alt+R` stay M6. Per-meeting talk-rhythm marks and the note's written-at time need new bridge fields (BACKLOG).

## Theme: light by default; Dark or Match Windows in Settings (2026-11-10)
- **Context:** D19 "Steno pad" followed the Windows light/dark setting. The owner asked for a light window by default with Dark as a choice, then for Microsoft's "Use system setting" as a third, non-default option.
- **Evidence:** research notes in `private/research/` (2026-11-10):
  - Microsoft's app-settings guidance lets an app set its own theme, though its documented default follows Windows.
  - Lab readability studies mostly favour dark text on light backgrounds (Piepenbrock 2013, Dobres 2017), and NN/g (2020) advises against a dark default for a general audience.
  - Comparable local-first apps usually offer Light / Dark / System with System as the default.
- **Decision:**
  - The window opens light unless Dark or Match Windows is chosen in Settings. The choice is saved in `settings.toml` as `theme = "dark"` or `theme = "system"`.
  - Match Windows is Microsoft's "Use system setting", given a label that fits the theme tile. It follows Windows' app mode live, which WebView2 reports as `prefers-color-scheme`.
  - An unknown value reads as light without resetting the other settings.
  - Python opens the window as `index.html#theme=dark` (or `#theme=system`) with the matching pad as WebView2's background, so the page never flashes the wrong theme. For Match Windows, the pad is chosen from Windows' `AppsUseLightTheme` setting. It is a fragment, not a query: pywebview hands the URL to .NET's `System.Uri`, which escapes a file URL's `?` into the file name, and WebView2 then shows an error page. The real-window check caught this, and `tests/unit/test_window.py` now checks it with .NET's own `Uri`.
- **Consequences:**
  - Evra follows Windows only when Match Windows is chosen.
  - After a switch while Evra runs, WebView2's background behind a resizing window keeps the startup colour until the next start.

## Settings, first set (2026-11-10)
- **Context:**
  - BUILD.md §8 planned Settings for M6 (devices, default mode and situation, LLM model, templates, retention, hotkeys, People).
  - The owner asked for Settings now: only the settings that are needed, with the window kept clean.
- **Evidence:** a research round over five angles; notes and report in `private/research/`.
  - Microsoft's guidance: at most four or five settings, changes apply at once with no Save button, Settings at the foot of the navigation, About at the bottom of the page, and an unavailable setting disabled with the reason shown.
  - The most-requested settings in this category (note language, speaker names, editable templates, choice of recordings folder, auto-detecting meetings) belong to features Evra doesn't have yet.
  - The defaults users complain about (bots auto-joining, notes auto-shared) don't exist in Evra.
- **Decision:**
  - Settings opens on the pad from the foot of the rail or with `Ctrl ,`. Esc, the close button, a meeting or Record leave it.
  - It holds four rows on the timed rule:
    - Theme (Light / Dark).
    - Note model: the models installed in Ollama, with the default marked "recommended", asked with a 3-second timeout.
    - Meetings folder: where meetings are kept, with Open folder.
    - About: the version; no accounts, no analytics.
  - Changes apply at once.
  - The microphone stays in the rail and is not duplicated.
  - A setting arrives with its feature: retention and templates (M5), hotkeys and start with Windows (M6), People (M4), turning the live transcript off.
- **Consequences:**
  - `default_mode`, `default_situation`, `live_transcript` and `audio_retention` stay file-only until their features exist.
  - New bridge calls: `get_settings`, `set_theme`, `set_note_model`, `list_note_models`, `open_data_folder`. Model names are checked against a strict pattern. Opening the folder starts Explorer and nothing is served.

## Meetings are named from their note (A8) (2026-11-11)
- **Context:**
  - Every meeting was called "Recording <date> <time>" until it was renamed by hand, so a list of them didn't say which call was which.
  - The owner asked for each meeting to be named once it is transcribed, the way ChatGPT and Claude name a chat.
  - §7.4 planned a title (A8) "if the user didn't set one", written from "the first and most salient 5 minutes" of the transcript. Salience comes from topics (A7), which don't exist yet.
- **Evidence:** live, gemma4:12b with the app's defaults on the synthetic 1:1: note 37.1 s, then the title in 1.0 s: "Search migration results and project launch planning" (7 words). `tests/integration/test_ollama_live.py` names a meeting with a real model (`-m hardware`).
- **Decision:**
  - Once a note is written (after a recording, or with Write note), the note's model names the meeting from the note's points, summary first, at most 4,000 characters. Prompt `a8-v1`: at most 8 words in sentence case; no dates, quotes or trailing punctuation; JSON `{"title": "..."}`.
  - The note, not the transcript: its summary already says what the meeting was mainly about and is checked against the transcript; opening minutes are often small talk; a short input keeps the call to about a second.
  - It runs after `note.ready` and after Record is back, so neither waits for it. The window gets `meeting.renamed` and shows the name in the list and the header; a rename being typed keeps its draft.
  - Only a title that still matches `Recording YYYY-MM-DD HH:MM` is replaced, with a conditional update (`rename_meeting_if`), so a name the user gave, even one given while the model thinks, always wins.
  - The call reuses the note's model, context size and thinking setting, so Ollama keeps the loaded model; it waits at most 60 s for at most 256 output tokens. Any failure keeps the placeholder without a message.
  - `evra titles` names the meetings that have a note but still the placeholder: ones recorded before this, or noted with `evra note`.
- **Consequences:**
  - A meeting without a note keeps the placeholder. A named meeting is not renamed when its note is written again.
  - Titles are meeting content: logs get a reason or a word count, never the title.

## Keep the PC awake while recording (2026-11-11)
- **Context:** nothing stopped Windows from sleeping mid-recording (competitor review). A call app such as Teams usually keeps the PC awake, but an in-person 1:1 has nothing doing that.
- **Evidence:** the spike `spikes/keep_awake_probe.py` asked the power manager (`CallNtPowerInformation`, SystemExecutionState): 0x0 before, ES_SYSTEM_REQUIRED (0x1) while held, even when a short-lived thread started it, and 0x0 after Stop.
- **Decision:**
  - From the moment capture's devices are open until they close, `CaptureSession` holds `SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)` (`capture/awake.py`). The system stays on; the screen may still turn off.
  - A thread of its own holds the request, because Windows ties it to the calling thread and drops it when that thread ends, and bridge calls run on short-lived threads.
  - Every capture path gets it: the window, `evra record` and `evra capture-test`.
- **Consequences:** closing the lid or pressing the power button still sleeps the PC. Writing the note after Stop is not covered.

## Load the note model when Stop is pressed (2026-11-11)
- **Context:** about 20 s of the 58.5 s for an hour-long call's note was Ollama loading gemma4:12b, and it only began after the transcript had drained.
- **Evidence:** live on the dev PC with the app's settings: a cold call took 7.5 s; after `load()` the same call took 0.5 s, and Ollama reported the model at context 32768, the size every note call asks for, so nothing was loaded twice.
- **Decision:**
  - Stop starts a background request (`LlmProvider.load`: a generate request with no prompt) for the note model at the notes' context size and `keep_alive`, then drains the transcript. Nothing waits for it; a failure is logged and the note loads the model itself.
  - Speech recognition runs on the CPU, so the load does not break §8.3's one-GPU-job rule.
- **Consequences:**
  - When a recording has no speech, the model sits loaded for its 30 s `keep_alive` and then unloads.
  - When M4's torch worker (diarization) runs after Stop, the load moves to after the worker frees the GPU (BUILD.md §8.3).

## Shared meeting context (A0) and note prompt A1 v3 (2026-11-26)
- **Context:** the note and the coming questions about a meeting should start with the same text, so Ollama reuses the prompt it has already processed. A1 v2 put its rules first and the transcript in the user message, so nothing was shared.
- **Evidence:** gemma4:12b, 2 runs each, the two fixtures (kept/dropped are note points that passed the transcript check; coverage is the share of the fixture's facts found):

  | prompt | case | seconds | tokens in/out | kept | dropped | validity | coverage |
  | --- | --- | --- | --- | --- | --- | --- | --- |
  | v2 | 60 min | 102.9 (cold, other work running) | 27878/1715 | 21 | 5 | 81% | 38% |
  | v2 | 60 min | 40.4 | 27878/1697 | 19 | 7 | 73% | 46% |
  | v2 | short | 29.0 | 2062/944 | 15 | 0 | 100% | 100% |
  | v2 | short | 22.9 | 2062/946 | 15 | 0 | 100% | 100% |
  | v3 | 60 min | 77.7 | 27948/2517 | 38 | 6 | 86% | 46% |
  | v3 | 60 min | 56.4 | 27948/2408 | 39 | 4 | 91% | 54% |
  | v3 | short | 22.7 | 2132/913 | 15 | 0 | 100% | 100% |
  | v3 | short | 21.4 | 2132/913 | 15 | 0 | 100% | 100% |

- **Decision:** A0 (`a0-v1`) is the system message of every call about a meeting: the transcript first, then gaps, the user's notes and metadata. A1 v3 (`a1-v3`) is only the task, sent as the user message. Rule applied: the short call keeps 15 (>= 14) with 10/10 facts in both runs; the 60-minute call's validity (86%, 91%) is not below v2's (81%, 73%) by 5 points, and its facts (46%, 54%) are at least v2's lower run (38%). v3 kept. Prompt version is recorded as `a0-v1+a1-v3`.
- **Consequences:** the note prompt is about 70 tokens larger on the short call. The 60-minute call writes about 40 points instead of about 20 (more output, about 2400 tokens). Notes written before this carry `a1-v2`. Token estimates stay at 2.7 characters a token and now track Ollama's counts within 0% to 26% above.

## This work runs before M4 (2026-11-26)
- **Context:** BUILD.md §10 puts M4 (speakers) next after M3 and keeps the milestones in order. On 26 November the owner asked for the seven changes from the review of how Evra uses its language model: refuse cloud models, ask a meeting, read long calls in parts, keep action items and decisions as records, track open promises across meetings, a notepad that steers the note, and a meaning check next to the word check (spec `docs/superpowers/specs/2026-11-26-ask-notes-promises-design.md`).
- **Evidence:** a 1:1 call on headphones needs no diarization (mic = the owner, system audio = the other person, §8.1). The research behind the review found that open promises and continuity between 1:1s matter more for a 1:1 than voiceprints.
- **Decision (owner, 2026-11-26):** this work runs before M4, as three plans on three branches: A `ask-meetings` (cloud refusal, the shared meeting context, asking a meeting), B `notes-complete` (embeddings, extraction kept as records, long calls in parts, the notepad), C `promises` (people, open promises, a prep brief). M4 is unchanged and comes after them.
- **Consequences:** parts of M5 (the notepad, embeddings, extraction, the per-window path) arrive before M4; Plan B changes D17 with its own entry. Until M4, a 1:1 has two speakers, You and Them, without voiceprints.

## Cloud models are refused (2026-11-26)
- **Context:** D4 keeps the language model on this PC. Ollama can also run models in its own cloud, and such a model is listed and called like a local one. A note or a question sent to one would take the meeting's transcript off the PC.
- **Evidence:** Ollama marks them with a `cloud` tag (`gemma4:cloud`, `gemma4:31b-cloud`) or, in `/api/tags`, with `remote_host` or `remote_model` (fields checked in Ollama's `api/types.go`). The dev PC's Ollama 0.34.4 lists nine models, none of them remote.
- **Decision:** `OllamaProvider` refuses such a model before any chat, load or unload call, reading `/api/tags` once per provider. `installed_models()` leaves them out, so Settings never offers one, and Settings refuses a cloud name. A note or an answer with one fails with `cloud_model`, whose text says to choose another model. README tells users that `OLLAMA_NO_CLOUD=1` turns Ollama's cloud features off server-wide.
- **Consequences:** a model that `/api/tags` doesn't list is left to the call, which Ollama answers with 404 (`model_missing`). Each provider makes one extra `/api/tags` request before its first call.

## Asking a meeting (A12) (2026-11-26)
- **Context:** on the 60-minute synthetic 1:1 (13 planted facts) a single-pass note keeps 5–7 of them. A throwaway probe on the same call found that the same model, asked about each fact with the whole transcript in the prompt, answered 13/13 and said "not discussed" for all 3 topics the call never mentions, and that follow-ups took 1–2 s because Ollama reuses the prompt it has already read. The owner asked for "Ask this meeting".
- **Evidence:** `tools/bakeoff_ask.py` runs the app's own asking code on that call: 13 fact questions and 3 absent topics, each asked on its own; Ollama 0.34.4, RTX 5070 Ti Laptop 12 GB, the app's default settings (`num_ctx` 32768, temperature 0, thinking off). "Correct" means the model's answer holds every keyword of the fact; in brackets, the points the check kept still do:

  | model | facts correct | not discussed | answers passing the check | first question, cold | first question right after the note | follow-ups, median / worst |
  | --- | --- | --- | --- | --- | --- | --- |
  | gemma4:12b | 13/13 (12/13) | 3/3 | 12/13 | 20.1 s | 2.3 s, 26,904 of 27,417 prompt tokens reused (98%) | 1.7 s / 5.3 s |
  | qwen3.5:9b | 13/13 (13/13) | 3/3 | 13/13 | 30.5 s | 1.5 s, 25,555 of 26,054 reused (98%) | 2.0 s / 4.1 s |

  - Every follow-up reused the whole meeting and A12's rules (gemma4 27,238 of about 27,415 prompt tokens; qwen3.5 25,032 of about 26,050). The whole call fit one prompt, so no answer read only parts of it.
  - gemma4's one answer that didn't pass the check was right, but it cited lines by their time as if it were an id (`u:15:46` for the line at 15:46), so no citation was valid. qwen3.5 answered more widely: two or three points where one was asked, some about the next topic.
  - In the window the title (A8, with its own prompt) runs between the note and the first question. Measured with gemma4: that question then re-read the whole call (0 of 27,417 tokens reused, 16.6 s); after the Ask tab's pre-read, the next question took 1.9 s with 27,031 reused.
  - In the real window (the synthetic meeting, gemma4), two one-click questions and a typed follow-up took 5.5–6.1 s each: 198–230 tokens written for three or four points, with 27,031–27,275 prompt tokens reused. The check dropped 3 of 12 points, all paraphrases whose detail was in lines they didn't cite. Logs held state, counts, seconds and reused tokens only.
- **Decision:**
  - A12 (`a12-v1`) is the user message on A0: one to four cited points, or `found: false`, as `MeetingAnswer`; the last three questions and answers ride along so a follow-up can be read. Every point goes through the note's check.
  - Answers are stored in a `question` table with their state (`answered`, `not_found`, `unchecked`, `failed` with a reason); a question left `asking` by a closed app becomes `interrupted` at the next start.
  - The note's model answers, with the note's `num_ctx`, a 5-minute keep-alive and 1,024 output tokens. One question at a time, none during a recording. Opening the Ask tab pre-reads the meeting. A call too long for one prompt sends only the BM25-best windows and says so.
  - Every target of the spec (§8) is met by both models when the first question follows the note directly; in the window's order (the title between) it was missed until the title moved onto the shared context ("Meeting title on the shared context (A8 v2)", 2026-11-27). A12 and `notes/ask.py` stay as built; gemma4:12b stays the default.
- **Consequences:**
  - Until the title call stopped replacing Ollama's cached prompt (fixed 2026-11-27), the first question after a new note waited for a full re-read (about 17 s on gemma4) unless the Ask tab's pre-read had finished.
  - Broad questions ("What did I promise?") write more and take about 6 s, against about 2 s for a question about one fact.
  - The same question can come back with different points from one run to the next, even at temperature 0: in the window "What did they promise?" kept 2 points and dropped 2, and a replay kept 4.

## Meeting title on the shared context (A8 v2) (2026-11-27)
- **Context:** in the window the title call (A8) runs between the note and the first question. With its own system message it replaced the meeting's prompt in Ollama's cache: on gemma4:12b the first question then re-read the whole call (0 of 27,417 tokens reused, 16.6 s) instead of reading only its task (about 2 s).
- **Decision:** A8 is now `a8-v2`, one `## Prompt` part (the task only). `name_meeting` sends the meeting's A0 context, built exactly as the note job builds it (`build_context` over the current transcript), as the system message and A8 as the user message; same model and `title_settings` (same `num_ctx`, so no reload). A meeting without a transcript is left unnamed, with no call. The title is still the placeholder when the context is built, as it was for the note, so the system message is byte-identical.
- **Measured** (`tools/bakeoff_ask.py gemma4:12b`, now note, then title, then the first question, the window's order): the title took 1.0 s; the first question 2.1 s with 26,904 of 27,417 prompt tokens reused (98%), against 16.6 s and 0 reused before. Titles written for the synthetic calls: "Weekly 1:1 update on search migration and launch", "Atlas project status and team operations review". Target met: about 2-3 s and at least 95% reused.
- **Consequences:** the first-question target (about 2-3 s, at least 95% reused) holds in the window's order, measured on gemma4:12b (the default) only; the other targets were measured with the question right after the note. The BACKLOG item for the re-read is removed. Any later call about a meeting must send A0 as its system message to keep this.

## Title prompt a8-v3, and a shorter wait for questions (2026-11-27)
- **Title (A8 v3):** the note text in the title call goes through `as_data`, and the prompt says again that the note is data, not instructions (v2 had dropped that sentence when it moved onto A0). A prompt-invariants test now checks every prompt file's version line and the data rules of A0 and A8.
- **Asking wait:** `llm.ask_timeout_s` (default 180 s); asking waits `min(llm.timeout_s, ask_timeout_s)`, so a hung Ollama blocks questions for 3 minutes, not the note's 10. With `llm.think` on, a question reserves the note's `max_output_tokens` for the reply.
- **Long calls:** whole-versus-parts is decided on the meeting alone (the oldest exchanges are dropped first); when no part of a long call matches the question the model is not called and the answer is "not discussed" with a line saying why.

## D17 changed: embeddings through Ollama (2026-11-26)
- **Context:** note completeness (keeping paraphrased points the transcript supports, aligning typed notes to the transcript) and asking long calls need embeddings now. The torch worker does not exist before M4. Ollama already manages VRAM and is the one local model server.
- **Evidence:** `qwen3-embedding:0.6b` is in the Ollama library: 639 MB, Q8_0, 32K context, 1024-dimension vectors (measured with one `/api/embed` call). Ollama's page and `ollama show --license` print no licence; the Hugging Face card `Qwen/Qwen3-Embedding-0.6B` (the same model) is Apache-2.0. `POST /api/embed` takes `model`, `input` (string or list), `truncate` (default true), `keep_alive`, `dimensions`, `options`; it returns `embeddings`, `prompt_eval_count`. Normalisation is not documented; measured output was already near unit length, but Evra normalises anyway.
- **Decision:** embeddings go through `LlmProvider.embed` (Ollama, `/api/embed`, loopback only, cloud models refused) with `qwen3-embedding:0.6b` (`llm.embedding_model`). Queries carry Qwen3's instruction (`Instruct: …\nQuery:…`), documents none. Vectors are L2-normalised in Evra.
- **Consequences:** no torch worker needed for embeddings; the model is one more Ollama pull (639 MB). The torch worker still comes with M4; pyannote stays there. An embedding failure never fails a note: callers fall back to the word check.

## Meaning check threshold (2026-11-26)
- **Context:** the word check (§7.5) drops a point that says what its cited lines say in other words, because fewer than 20% of its content words are in them. The meaning check scores such a point against the text it cites with `qwen3-embedding:0.6b` (the point as the query, with Qwen3's instruction) and keeps it at or above a threshold; its numbers and names must still be cited. §7.5 names 0.55. The plan's rule: the smallest of 0.55, 0.60, 0.65, 0.70 and 0.75 at which at most 2% of mismatched pairs pass.
- **Evidence:** `tools/calibrate_semantic.py gemma4:12b` (Ollama 0.34.4, RTX 5070 Ti Laptop). Both synthetic fixtures; the note is written with the meaning check off, then three groups of pairs are embedded in one batch: each kept point against the text it cites (supported), against 3 random lines that are neither cited nor within 3 lines of a cited one (mismatched, `random.Random(7)`), and each point dropped as unsupported against the text it cites. Two runs, because temperature 0 does not repeat exactly (run 1: 53 kept points, 1 unsupported; run 2: 54 and 3):

  | group (run 1 / run 2) | pairs | p5 | p50 | p95 | max |
  | --- | --- | --- | --- | --- | --- |
  | supported | 53 / 54 | 0.519 / 0.515 | 0.774 / 0.780 | 0.886 / 0.912 | - / 0.931 |
  | mismatched | 159 / 162 | 0.208 / 0.213 | 0.318 / 0.318 | 0.446 / 0.456 | - / 0.525 |
  | unsupported | 1 / 3 | 0.528 / 0.508 | 0.528 / 0.513 | 0.528 / 0.528 | 0.528 / 0.530 |

  | threshold | mismatched at or above | supported at or above | dropped points it would keep |
  | --- | --- | --- | --- |
  | 0.55 | 0/159, 0/162 (0%) | 92.5%, 88.9% | 0, 0 |
  | 0.60 | 0%, 0% | 90.6%, 83.3% | 0, 0 |
  | 0.65 | 0%, 0% | 84.9%, 81.5% | 0, 0 |
  | 0.70 | 0%, 0% | 77.4%, 75.9% | 0, 0 |
  | 0.75 | 0%, 0% | 56.6%, 59.3% | 0, 0 |

  - A third run, which also counts below the candidates, wrote the same note as run 1. At 0.50, 2 of 159 mismatched pairs pass (1.3%) and run 1's dropped point is kept; at 0.45, 6 of 159 pass (3.8%).
  - The runs dropped 4 points as unsupported, 3 different ones (the first came back in run 2), with cosines 0.508–0.530. Judged against the fixture, all three are true of the call, but part of each is said in lines they don't cite. "Reviewed the recent weekend outage and planned improvements for monitoring and alerting" cites the outage lines; the alerting plans come at 30:19–34:38. "The automated testing suite for the new module lacks a defined baseline": the suite is named the line before and the baseline two lines on. "You will prepare a plan for Dana's onboarding starting on the 14th": Dana and the 14th are in the line before, which the nearby-line rule would cite.
  - Supplementary, `tools/calibrate_semantic.py qwen3.5:9b`: 1 of 123 mismatched pairs at or above 0.55 (0.8%, max 0.620), so the rule again gives 0.55. Both of its points dropped as unsupported (0.655, 0.609) pass at 0.55 and keep their numbers and names. Both are true of the call: team morale strained by the integration-layer bottleneck, and friction with the infrastructure team over subjective code-review comments. Again, part of their detail is in nearby lines they don't cite.
- **Decision:** `SUPPORT_COSINE` stays 0.55, the rule's answer on every run. The meaning check runs once per note and once per answer, in one embedding batch after the model's reply, over the points the word check calls unsupported. A point it lets through still needs its numbers and names (with the nearby-line rule). An embedding failure logs `semantic_check_skipped` with the error type and keeps the word check's verdicts.
- **Consequences:** on gemma4:12b's notes of the two synthetic calls the check rescues nothing: the points the word check drops there score 0.51–0.53, just under 0.55. The other drops (names or numbers not cited: 5 in run 1, 1 in run 2) are never overridden by meaning. At 0.50 the three true points the words dropped would be kept (in the run that counted it, 2 of 159 mismatched pairs passed, 1.3%), but 0.50 is below the rule's lowest candidate. Real meetings, with more paraphrase than the synthetic calls, should re-measure it (BACKLOG). The note's log line now carries `rescued`, and so does the answer's.

## Long-call asking reads by meaning (2026-11-26)
- **Context:** a call too long for one prompt is asked through the transcript windows that best match the question. Words alone (BM25) choose nothing for a question that shares no word with its answer: Plan A's final review found that "What did I promise?" read nothing on such a call and answered "Not discussed in this meeting.".
- **Evidence:** `tools/bakeoff_ask.py gemma4:12b --hours 2 --one-click` (with `--no-embed` for words only). The 60-minute synthetic call is joined to itself an hour later (1,680 lines, about 55,000 tokens), so every question reads parts of it. Asked: its 13 fact questions, the 3 topics it never mentions and the Ask tab's four one-click questions, each on its own. "In all" is the whole question (choosing parts, the answer, the check); the other times are the model's alone. Meaning was measured twice: first with a new embedder for every question, then as the app now runs (one embedder per meeting, embedding context 1536):

  | | words only | meaning, new embedder each question | meaning, one embedder per meeting |
  | --- | --- | --- | --- |
  | facts correct (still correct after the check) | 13/13 (13/13) | 13/13 (13/13) | 13/13 (13/13) |
  | not discussed, of 3 | 3/3 | 3/3 | 3/3 |
  | answers passing the check | 13/13 | 13/13 | 13/13 |
  | one-click questions that read any lines | 2/4 | 4/4 | 4/4 |
  | one-click points shown | 3 | 12 | 13 |
  | first question, cold: model / in all | 12.8 s / 12.8 s | 10.9 s / 18.0 s | 10.2 s / 15.8 s |
  | first question after the Ask tab's pre-read: model / in all | - | - | 5.8 s / 5.9 s |
  | follow-ups, model: median / worst | 5.9 s / 9.0 s | 7.6 s / 12.2 s | 7.4 s / 13.5 s |
  | follow-ups in all: median / worst | 5.9 s / 9.0 s | 11.5 s / 16.1 s | 7.5 s / 13.5 s |
  | prompt per question | 0–8,700 tokens | 8,200–9,050 tokens | 8,200–9,050 tokens |

  - Words only: neither "promise" question read anything (no line holds the word). "What did we decide?" read 1,500 tokens and found nothing. "What's still open?" answered with 3 points.
  - With meaning, all four read 8,600–9,050 tokens. In the first run "What did I promise?" kept 3 points and dropped 1. The meaning check kept one of them: "You promised to notify the team about the new hire's arrival", which cites "I'll also make sure the team knows she's coming so they can... you know, be prepared to welcome her.". It is true. In the second run it kept 3 and dropped 1 with no point kept by meaning (the answers differ between runs, even at temperature 0).
  - A re-run of the four questions after the first run, judged against the fixture: every point shown was true and given to the right person. The two dropped points were true too: a Lisbon summary whose name was in a line it didn't cite, and "Right. I'll get on that.", whose meaning is in the line before.
  - The pre-read, run with both models unloaded, loaded gemma4:12b and embedded the call's 560 windows in 10.3 s. The question after it embedded only its query.
  - Ollama kept both models on the GPU (`ollama ps`: gemma4:12b 8.1 GB with its 32k context, qwen3-embedding:0.6b 1.8 GB at context 1536, "Embedding model context: 1536 tokens"), so neither was evicted between the ranking, the answer and the check.
- **Decision:**
  - Asking a long call ranks each window by `0.5 · BM25 / best BM25 + 0.5 · max(0, cosine)`. The cosine is between the question (with the question before it, for a follow-up) as a query with `ASK_TASK`, and the window's text, embedded by the same Ollama (`llm.embedding_model`). This holds in the window and on the console. When embedding fails, words alone choose (`semantic_check_skipped`).
  - Answers also get the meaning check, one batch after the reply. In excerpt mode the oldest exchanges are dropped until the parts fit, as on the whole-meeting path, before `too_long`.
  - The window keeps one embedder per meeting for the session (the two meetings asked most recently; the console keeps one per run). The Ask tab's pre-read of a long call loads the model, then embeds the call's windows into it. A question that arrives meanwhile waits for that embedding instead of doing it again. So a long call's windows are embedded once, and each question embeds only its query and its check.
- **Consequences:**
  - A long call's question always reads a full excerpt (about 8,000 tokens), so the model takes longer on questions that words matched narrowly: a median of 7.4 s against 5.9 s by words alone. A follow-up adds about 0.1 s for its query and check (median 7.5 s in all).
  - The first question pays for the windows unless the pre-read ran: 15.8 s cold (both models loaded and every window embedded first) against 5.9 s after the pre-read.
  - A meeting's vectors stay in memory while it is one of the two asked most recently, about 18 MB for a 2-hour call.
  - The model is called without lines only when embeddings fail and no word matches. The "no part matches" sentence (`askExcerptNothing`; the console prints the same, and a test compares the two) now says Evra looked only at the parts that match the question, without "the words of".
  - A call that fits one prompt is asked as before; its answer embeds only the points the word check drops, after the reply.

## Embedding model context: 1536 tokens (2026-11-26)
- **Context:** with both models loaded, Ollama held gemma4:12b at 7.54 GiB (its 32k context) and qwen3-embedding:0.6b at 2.21 GiB (Ollama's default 4096 context), 11.1 of the GPU's 12.2 GB. Evra's embedding inputs are short. The plan's rule: send a smaller `options.num_ctx` with `/api/embed` only if Ollama honours it, it saves at least 0.5 GB, the vectors stay the same (cosine ≥ 0.9999 against the default for 20 fixture windows), and it is at least 4× the longest input Evra sends.
- **Evidence:** Ollama 0.34.4's API doc lists `options` ("additional model parameters listed in the documentation for the Modelfile") for `/api/embed` but does not name `num_ctx`, so a spike measured it, reading `/api/ps` after each load:

  | num_ctx | size in VRAM | context Ollama reports | min cosine against the default (20 windows) |
  | --- | --- | --- | --- |
  | default | 2.21 GiB | 4096 | 1.000000 in 5 of 8 reloads, 0.999826 in 3 |
  | 2048 | 1.98 GiB | 2048 | 1.000000 (1 trial) |
  | 1536 | 1.63 GiB | 1536 | 1.000000 in 4 of 5 trials against a default of the same session, 0.999826 in 1 |
  | 1024 | 1.28 GiB | 1024 | 1.000000 or 0.999826 |

  - Honoured: Ollama reloads the model at the size asked for and reports it; a second call with the same size does not reload it.
  - The 0.999826 is one of the 20 windows, whose vector flips between two values from one load to the next. It happens at every size, the default against itself included, so `num_ctx` does not change the vectors beyond what a reload already does.
  - Longest inputs by `prompt_eval_count`:
    - a 6-line window: 158 tokens (median 86, over the 289 windows of both fixtures);
    - every question of the bake-offs as a query: at most 129;
    - the longest point the schema allows (600 characters) as a query: 321.
  - Past the context, `truncate: true` cuts the end of each input to fit (the doc's wording; measured: a 4,095-token text at `num_ctx` 1024 was read as 1,023 tokens), and `truncate: false` answers HTTP 400.
  - A model unloads with `/api/generate` and `keep_alive: 0` (done_reason `unload`), embedding models too.
  - `ollama ps` with both models loaded as Evra loads them after this change: gemma4:12b 8.1 GB at context 32768 and qwen3-embedding:0.6b 1.8 GB at context 1536, both 100% GPU (at the default context the embedding model took 2.4 GB).
- **Decision:** every `/api/embed` request sends `options.num_ctx = 1536` (`EMBED_NUM_CTX` in `evra.llm.ollama`, one value, so Ollama loads the model once at that size). That saves 0.58 GiB against the default, is 4.8× the longest point query the schema allows and 9.7× the longest window, and leaves the vectors as they are.
- **Consequences:**
  - Both models together now take about 9.2 GiB instead of 9.75.
  - An input past 1,536 tokens (a point citing very many lines) is embedded from its first 1,536 tokens.
  - The first embedding after this change reloads the model once at the new size.
  - 1024 would save more (0.93 GiB) but is under 4× the longest point query.

## Extraction sorts, synthesis writes (2026-11-27)
- **Context:** A1 v2 and v3 sorted a call's points into decisions, action items, open questions and next time on their own. On gemma4:12b that sorting stayed unreliable: a "maybe" filed as a decision, a promise left in Discussion, a topic for later dropped ("Note prompt A1 v2"). Those lists were also only note points, so nothing could be ticked done or kept when the note was written again. Spec §3.6 gives the sorting to focused calls (A4–A6) and keeps their items as records (BUILD.md §8.2).
- **Evidence:** `tools/bakeoff_notes.py gemma4:12b --runs 2`, both synthetic 1:1s, the meaning check on. "Own" coverage is the facts found in the note's own points; "with the records" adds the action items, decisions and open questions; commitments are the planted tasks found in one action item.

  | prompts | case | own coverage | with the records | items a/d/q | commitments | in all, s |
  | --- | --- | --- | --- | --- | --- | --- |
  | A1 v3, no records (Plan A) | 60 min | 46%, 54% | - | - | - | 77.7, 56.4 (A1 alone) |
  | A1 v4 + A4–A6 v1 | 60 min | 46%, 54% | 69%, 85% | 18/9/0, 12/10/0 | 3/3, 3/3 | 106.0 (cold), 65.5 |
  | A1 v4 + A4–A6 v2 (shipped; re-run 2026-11-27) | 60 min | 46%, 46% | 77%, 62% | 19/7/3, 19/7/3 | 2/3, 2/3 | 115.4 (cold), 78.9 |
  | A1 v3, no records | short | 100%, 100% | - | - | - | about 22 |
  | A1 v4 + A4–A6 v2 | short | 80%, 80% | 100%, 100% | 5/1/2, 5/1/2 | 3/3, 3/3 | 29.8, 30.2 |

  - A1 v4 writes about half of v3's output (1,163–1,237 tokens against 2,408–2,517), so it takes 29–48 s on the hour against 56–78 s. The three lists and the checks then take about 50 s (68 s in the cold run).
  - The short call's own coverage falls from 100% to 80% by design: the two facts its note lacks are Them's commitments, which A1 v4 leaves to the action items, and both are there.
  - v1 listed no open question on the hour; a6-v2 lists three, each said in the call to be still undecided, the legacy API among them. a5-v2's rule 3, and the code rule that a decision repeating a kept task is left to the task, keep a promise from showing twice.
  - On the hour, the third commitment is listed but missed by the score: a4-v2 wrote the laptop task without "finance". a4-v2 also files two agreed dates as tasks (the Atlas beta date, the standup time), so their decision copies are left out. A v3 wording that keeps names and numbers fixed both, and the short call's "500 requests per minute", but lost the hour's open questions and, in one run, the postmortem task, so v2 stayed (BACKLOG).
- **Decision:**
  - A1 (`a1-v4`) writes only the template's synthesis sections, and is shown only those.
  - A4, A5 and A6 (`v2`) are three focused calls on the same A0, back to back after A1, each re-reading only its task. Their items are checked like the note's points (with a due phrase in an action item's claim), owners are set to You, Them or unassigned, repeats in a kind are kept once, and a decision that repeats a kept task is left to the task.
  - The items are saved as records with the note, in one transaction (`0003_items.sql`), and shown in their template sections. An action item has a Done box, and its status survives a rewrite.
  - A long call's records come from its parts' digests through the same steps ("Long calls…" below). When A1's JSON fails even after its repair, the note is its records alone.
- **Consequences:**
  - Three more calls per note: with the checks, about 14 s on a 4-minute call and 50–68 s on an hour. The records list what the note's own points leave out: with them the hour finds 62–77% of its facts, against 46% in the note's own points (A4–A6 v2, 2026-11-27).
  - The note's sorting no longer depends on A1. Some items lose a name or number, and two agreed dates per long call show as tasks (BACKLOG).
  - Topics and key moments (A7) are still to come (BACKLOG).

## Fuzzy matching with difflib (2026-11-27)
- **Context:** BUILD.md §7.4 named rapidfuzz (ratio ≥ 90, and overlapping citations) to merge a long call's items across windows. Plan B needs the same judgement in three places: an item listed twice in one list, the same item read in two overlapping parts, and the new action item that should keep an old one's Done tick when a note is written again. Plan B adds no dependency, and rapidfuzz is not one.
- **Evidence:** `difflib.SequenceMatcher` is in Python's standard library. A shared line alone is not enough: one line often holds two tasks ("I'll update the deck and send it to Priya"), and parts overlap by about a minute, so the same lines are read twice (RB11, RB24). Tests: `test_repeated_items_kept_once`, `test_digest_items_merge_across_windows`, and `test_status_survives_a_rewrite` (two tasks on one line keep their own status).
- **Decision:** one rule, `extract.is_repeat`: two items of one kind repeat each other when their lowercased texts have a `SequenceMatcher` ratio of at least 0.9, or at least 0.6 and they cite a common line. It is used for:
  - repeats within a list, kept once: the earliest, citing its repeats' lines too;
  - the merge across a long call's parts (the departure from spec §3.6's "or overlapping citations" is in "Long calls…" below);
  - a decision that repeats a kept task;
  - the kept copies of a question that A3 lists as answered later;
  - `ItemStore`'s status carry-over, newest note first.
- **Consequences:** no new dependency, and `difflib` is fast enough for a note's tens of items. A reworded repeat shows twice (ratio under 0.6, or under 0.9 without a common line). A Done item reworded that far opens again after a rewrite, and the owner ticks it again.

## Long calls: single pass up to 60 minutes, then parts (A2/A3) (2026-11-27)
- **Context:** a call whose note prompt (A1) did not fit the context budget failed `too_long`, and a single-pass note keeps fewer of a call's facts as the call grows (spec §1). Plan B reads long calls in parts of about 10 minutes (A2), combines the parts (A3), and sets the length where one pass stops from a measurement (spec §3.5, §4.6).
- **How a long call is written** (`notes/windows.py`, `notes/mapreduce.py`):
  - A part runs from its first line to the last line that starts within 10 minutes of it, then to the end of that speaker's turn, but no further than the last line starting within 13 minutes. The next part starts at the first line from a minute before this one ends, moved back to the start of that line's turn, but no earlier than 2 minutes before the end. A tail under 3 minutes joins the last part, and a call of 13 minutes or less is one part. So a call with no change of speaker splits by time too, into parts of at most 16 minutes overlapping by at most 2. Every part adds a line: after a silence longer than a part's reach, the next part starts at the first line after it, with no overlap across the silence (RB51; the literal rule made a part for each line of the minute before such a silence: 22 parts instead of 7 for an hour of 4-second lines with a 15-minute break).
  - Each part (A2, `a2-v1`) is read on the meeting's A0 context with only its own lines printed, their ids still the whole call's (u:1…u:N), after "This is part i of n of the meeting (mm:ss–mm:ss); … marks lines left out." Its rules carry what A4–A6 taught (RB26). The code numbers the parts; the model's `window_index` is ignored. Every part saw all of the user's notes when this was decided; since RB36 and RB58 a part sees only the notes about its stretch, and A3 sees them all (BUILD.md §7.4; "Typed notes in the note, and a note cited by its label").
  - A3 (`a3-v2`) is A1 v4 with its first line replaced, a rule for the note's length ("at most 25 points in all, the summary included", merging repeats across parts), two rules for `repeats` and `answered`, and the parts' digests as inert JSON, every point numbered p1, p2, … across the parts. It writes the note on a context that shows none of the call's lines, and its points are checked like A1's. Its reply has twice the usual room (8,192 tokens by default, its repair too), so its prompt limit leaves that room; the context size (`num_ctx`) stays, so the model is not reloaded.
  - The digests' commitments, decisions and questions become the action items, decisions and open questions through A4–A6's own steps (`check_items`, then `settle_items`): owner, one check of them all (a commitment's due phrase is part of its claim), A3's pruning, repeats kept once (the earliest, which now cites its repeats' lines too, on one pass as well), and a decision that restates a kept task left to the task. Digest points carry no confidence.
  - A3 only removes: an item it lists as a repeat of an earlier one of the same kind (its lines join the earlier one), and a question it lists as answered later, together with the kept questions that repeat it (the same question read in two overlapping parts, which the merge has not folded yet). Every other entry is ignored. Removals are counted (`repeats`, `answered`), not dropped. A reply that is not used removes nothing.
  - A part whose reply fails is left out (`note_part_failed`, with its number and reason); when every part fails, the first error is raised. When A3's JSON still fails after its repair, the note is its records alone (`a0-v1+a2-v1`). Digests too long for one prompt fail the note `too_long`: the window and the console then say "This meeting is too long for a note. You can still ask about it." A cut-off A3 reply fails it `cut_off` ("The model ran out of room while writing.", with Retry).
  - Version `a0-v1+a2-v1+a3-v2`, with `+a9-v1` after `a2-v1` when a part was repaired and after `a3-v2` when A3 was. Tokens and seconds are every call's. Stages: "Reading part i of n…", then "Putting the note together…".
  - `write_note_and_items` chooses, on the estimate `draft_note` checks: a call longer than `llm.single_pass_minutes`, or one whose single-pass prompt passes the budget, is read in parts. `evra note`, the window and the bake-off share that choice, and a long transcript no longer fails `too_long`.
  - The title (A8) of a call whose whole transcript and title task would not fit is written on a context with none of its lines, from the note alone (RB46).
- **Departure from spec §3.6 (RB24):** the spec merges digest items at a text ratio ≥ 0.9 "or overlapping citations". Parts overlap by a minute, so a line holding two tasks ("I'll update the deck and send it to Priya") is read in two parts, and a shared line alone would fold the two tasks into one. The merge uses `extract.is_repeat` instead (ratio ≥ 0.9, or a shared line and ratio ≥ 0.6), the one rule for every repeat.
- **Evidence, first measurement** (A3 `a3-v1`, without the length rule or the room): `tools/bakeoff_notes.py gemma4:12b --runs 2 --minutes 15,30,45,60 --path single`, then the same with `--path windows` (Ollama 0.34.4, RTX 5070 Ti Laptop). A cut is the first N minutes of the 60-minute synthetic 1:1, scored on the facts planted before it. Coverage: facts in the note's own points, then with the records (what the owner sees, RB31). Seconds: from the first call to the checked note and its records.

  | cut (facts) | parts | one pass: own / with records | in parts: own / with records | one pass, s | in parts, s |
  | --- | --- | --- | --- | --- | --- |
  | 15 min (2) | 2 | 50/50%, 50/50% | 50/50%, 50/50% | 37.5, 29.8 | 77.4, 67.5 |
  | 30 min (6) | 3 | 83/100%, 33/50% | 67/83%, 33/50% | 55.9, 35.1 | 184.5, 166.5 |
  | 45 min (8) | 5 | 62/75%, 50/62% | A3 cut off, 50/75% | 80.1, 61.7 | failed, 222.9 |
  | 60 min (13) | 7 | 46/77%, 46/62% | 38/85%, 38/85% | 111.0, 80.0 | 307.4, 303.9 |

  - Records on the 60-minute call: one pass 19 action items, 7 decisions and 3 open questions in both runs, with 2 of the 3 planted commitments (the laptop question to finance missed both times); in parts 25/6/1, with all 3.
  - A3's lists: 1 repeat removed in 1 of the 7 runs that combined (15 minutes, run 1), no question removed as answered. No planted fact was in two records of one kind in any run.
  - The note in parts is long: 20 kept points at 15 minutes, 26–37 at 30, 47 at 45 and 61 at 60, against 10, 10–15, 14–17 and 16–17 in one pass.
  - The 60-minute call in parts, run 1: parts 23.1, 27.6, 43.1, 29.1, 26.1, 34.6 and 28.4 s, then A3 94.1 s.
  - At temperature 0 the runs still differ: 30 minutes in one pass found 6/6 facts in run 1 and 3/6 in run 2.
  - A3 ran out of room: on the 45-minute cut, run 1, all 5 parts were read and A3's reply hit the 4,096-token output limit, so there was no note (`cut_off`, RB28). Run again with room for 8,192 tokens (a diagnostic), A3 wrote 4,157 tokens at 45 minutes and 4,024 at 60, in 95–98 s.
- **Evidence, after the review round** (A3 `a3-v2` with its length rule and twice the room; parts cut at 13 minutes): `--runs 2 --minutes 45,60 --path windows`, and one note on the 2-hour call that `tools/bakeoff_ask.py --hours 2` builds (the 60-minute call said twice, an hour apart; `--hours 2`, auto path, which reads it in parts).

  | call (facts) | parts | own / with records | kept points | items a/d/q | A3: seconds, reply tokens | in all, s |
  | --- | --- | --- | --- | --- | --- | --- |
  | 45 min (8), run 1 | 5 | 75/100% | 51 | 15/6/0 | 84.6 s, 3,620 | 263.7 |
  | 45 min (8), run 2 | 5 | 50/75% | 45 | 11/8/0 | 75.1 s, 3,173 | 224.0 |
  | 60 min (13), runs 1 and 2 | 7 | 62/100%, 62/100% | 59, 59 | 25/6/1 | 92.5 and 91.9 s, 3,909 | 309.0, 308.5 |
  | 2 hours (13), auto | 13 | 54/85% | 68 | 36/16/1 | 133.7 s, 5,398 | 622.9 |

  - No A3 reply was cut off. On the 2-hour call A3 wrote 5,398 tokens, past the usual 4,096, so the doubled room is what let that note through.
  - gemma4:12b does not keep to the length rule: the notes kept 45–68 points where A3 is asked for at most 25. Its replies shrank a little (3,173–3,909 tokens at 45–60 minutes, against 4,024–4,157).
  - Removed by A3: 1 question as answered (45 minutes, run 1); on the 2-hour call 1 repeat and 5 answered questions. The 2-hour call keeps 2 planted facts in two records of one kind: every fact is said twice there, in different words.
  - Commitments: 1/1 at 45 minutes, 3/3 at 60 minutes and on the 2-hour call. The 2-hour call's 13 parts took 23.6–71.8 s each.
- **Decision:** `llm.single_pass_minutes = 60` (RB44). Up to 60 minutes a call is written in one pass whenever it fits the budget; longer calls, and calls that do not fit, are read in parts.
  - The plan's rule was the longest cut at which one pass's coverage with the records is at least the parts' in both runs. That rule gives 30: 30 minutes 100% ≥ 83% and 50% ≥ 50%; 45 minutes 75% against a failed note, but 62% < 75%; 60 minutes 77% < 85% and 62% < 85%.
  - It weighs recall alone, and was overridden. In parts takes 3–4 times as long:
    - 60 minutes: 304–309 s, against one pass's 80–111 s and §9.5's 90 s;
    - 30 minutes: 166–184 s, against 35–56 s.
  - In the first measurement, 1 run in 4 at 45–60 minutes failed (A3 cut off). The recall gain there (62–77% with the records, to 75–100%) comes with a note of 45–61 points.
  - The spec sets §9.5's time target as well as recall, and a note that fails is worse than a shorter one.
  - Revisit once parts are read while the call is recorded (BACKLOG "Digest windows while recording"); then only A3 runs after Stop.
- **A 60-minute note** against §9.5's 1.5 minutes: 80.0–111.0 s in one pass, the way it is now written; 303.9–309.0 s in parts, over three times the target.
- **Consequences:**
  - A call of up to an hour is written as before: one pass, then A4–A6. It gets one pass's recall (62–77% with the records on the 60-minute call, where parts found 85–100%). Cost if wrong: that recall gap on 45–60 minute calls.
  - A longer call is read in parts instead of failing `too_long`: the 2-hour call took about 10 minutes and found 11 of its 13 facts with the records.
  - Its note is long (45–68 points) because A3 does not keep to its length; the records still list every item (BACKLOG "A3's note runs long").
  - A part that fails leaves about 10 minutes out of the note, and only the log says so; a call whose digests together pass the budget (over about four hours) fails `too_long` (BACKLOG has both).

## Notepad alignment weights (2026-11-27)
- **Context:** the note job links each line the owner typed during a call to the transcript lines it was written about (BUILD.md §7.2, `notes/align.py`), so A1 can expand those topics and a long call's parts get the notes about them. §7.2 gives the starting weights (time 0.4, words 0.3, meaning 0.3), the candidates (utterances ending from 90 s before the line was typed to 30 s after, the time weight peaking 15 s after a line ends, spread 30 s), a starting cut-off of 0.35 and at most 5 lines a note. It asks to tune the threshold on labelled lines against: precision ≥ 0.80 at recall ≥ 0.60, and a 60-minute meeting with 50 note lines linked in under 5 s. Without meaning (no embedder, or the batch fails) the score is (0.4 · time + 0.3 · words) / 0.7.
- **The labelled set:** `tests/fixtures/notes/one_on_one_60min_notes.json`, 12 synthetic lines we wrote and labelled ourselves, not the owner's. They are terse lines typed during the 60-minute synthetic 1:1, one after each planted fact but the last. Each started 6–29 s after the last line it notes ended (6–45 s after the first), and is labelled with the 1–3 lines it is about (21 in all). Measured with `tools/eval_alignment.py` (with `--sweep`, with and without `--no-embed`; Ollama 0.34.4, RTX 5070 Ti Laptop, `qwen3-embedding:0.6b`). "Right" is a linked line that is labelled.
- **The rule (RB52):** a link must agree with the note in its words or its meaning, not only in its time. So each mode's cut-off sits just above the best score that time alone gives:
  - with meaning, 0.55: 0.4 at the peak, plus 0.3 × 0.5, the cosine qwen3 gives two lines of one conversation;
  - by time and words alone, 0.57: 0.4 / 0.7.
- **Evidence, at §7.2's starting cut-off of 0.35:** every note linked 5 lines, 60 in all, 20 of them right: 33% precision at 95% recall in both modes.
  - With meaning, each note's best line is one it is about (0.69–0.97), and its other labelled lines score 0.53–0.89.
  - Its neighbours score 0.42–0.62. Time alone gives a line heard 0–30 s before the note 0.31–0.40, and qwen3 adds 0.06–0.15 for any line of the same conversation.
  - Without meaning, the reweighting lifts time alone to 0.45–0.57 and shared words alone to 0.43.
- **Evidence, the sweep** (precision / recall; the score at least, at most 5 a note):

  | score at least | with meaning | time and words alone |
  | --- | --- | --- |
  | 0.35 | 33% / 95% | 33% / 95% |
  | 0.40 | 33% / 95% | 33% / 95% |
  | 0.45 | 36% / 95% | 33% / 95% |
  | 0.50 | 53% / 95% | 33% / 95% |
  | 0.55 | 79% / 90% | 45% / 95% |
  | **0.60** | **95% / 86%** (19 linked, 18 right) | 73% / 90% |
  | **0.65** | 100% / 76% | **85% / 81%** (20 linked, 17 right) |
  | 0.70 | 100% / 67% | 100% / 76% |

  - At most one line a note gives 100% / 57% in both modes (52% at 0.70); at most two gives 100% / 86% with meaning at 0.60, and 89% / 81% without at 0.65.
  - The one labelled line missed with meaning at 0.60 is "Right, we don't have an answer on that yet." (the legacy API, n12). Without meaning at 0.65, four are missed.
- **Evidence, time:** Ollama embeds 93–99 short lines a second whatever the request size (a spike: 64, 128 and 256 lines a request; 512 answered HTTP 400).
  - Embedding every candidate, the 12 notes' windows hold 331 transcript lines, and 50 lines spread over the hour hold 836, every line of the call.
  - RB53 leaves out, before the batch, a candidate that could not reach 0.60 even with a perfect meaning (0.4 · time + 0.3 · words + 0.3 < 0.60). That leaves 98 of the 331 and 409 of the 836.
  - It changes no link: without meaning such a candidate scores under 0.30 / 0.7 = 0.43, below 0.65, and a test checks the fixture's links in both modes.

  | | 12 lines, embedding model loaded first | 12 lines, warm | 50 lines over the hour |
  | --- | --- | --- | --- |
  | with meaning, every candidate embedded | 5.19 s | 3.31 s | 8.36–8.64 s |
  | with meaning, candidates that cannot reach 0.60 left out (3 runs) | 2.75–2.84 s | 1.06–1.11 s | 4.25–4.28 s |
  | time and words alone | under 0.01 s | under 0.01 s | 0.02 s |

  - Loading the embedding model takes about 1.7–1.9 s. gemma4:12b being loaded as well made no difference.
- **Decision (RB52, RB53):**
  - `MIN_SCORE = 0.60` with meaning, and `MIN_SCORE_NO_MEANING = 0.65` by time and words alone, which includes a failed batch.
  - The weights stay 0.4 / 0.3 / 0.3, the window 90 s before to 30 s after (peak 15 s, spread 30 s), and at most 5 lines a note, with `ALIGN_TASK` as the query's instruction.
  - A candidate that cannot reach `MIN_SCORE` even with a perfect meaning is not embedded, and a note left with no candidate sends no query.
  - Both cut-offs meet §7.2 on this set: 95% / 86% with meaning, 85% / 81% without. So does the time: 4.25–4.28 s for 50 lines, about 15% under the 5 s.
  - The set is 12 lines we labelled ourselves, so the cut-offs are to be re-tuned on the owner's own labelled lines (BACKLOG).
- **Consequences:**
  - A typed line's `|| aligned:` lists 1–3 lines, on the fixture 19 for 12 notes. A1 reads what the note is about, and a long call's parts get the notes about their stretch (RB36); the My notes tab shows those lines.
  - A note that agrees with no line in words or meaning links nothing. RB36 then routes it by its time, and A1 still sees its time.
  - On real notes a note may link fewer lines than it should (cost if wrong).
  - Linking is the note job's one embedding batch before its chats (RB35). It adds about 1.1 s with 12 notes (2.8 s when the embedding model has to load) and about 4.3 s with 50 over an hour.
  - The batch holds the transcript lines most likely to be cited, so a point citing one of them is checked without embedding it again.

## Typed notes in the note, and a note cited by its label (2026-11-27)
- **Context:** the owner's typed lines now reach every prompt about a meeting, in A0's `<user_notes>`: `[n:k] (mm:ss | before | after) text || aligned: u:…`, or `[n:k] (context) text`, numbered over the whole meeting. The note job, the title and asking build that context in one place (`user_notes.meeting_context`, RB1). A long call's part shows the notes about its stretch, and A3 shows them all (RB36). A0 asks for the notes to be cited as `user`, and the check accepted only `user` (or `[user]` in a point's text).
- **Evidence:** `tools/bakeoff_notes.py gemma4:12b --runs 1 --minutes 60 [--notes]` (the whole 60-minute synthetic 1:1, auto path), and the same call with its notes in one pass, its budget raised to 28,400 (a scratch run; Ollama counted 28,460 prompt tokens, under the 28,672 that `num_ctx` leaves after the reply's room). "Own" coverage counts the note's own points; "with items" adds the action items, decisions and open questions.

  | run | path, in all | kept / dropped | validity | coverage own / with items | items a/d/q | commitments | points citing the notes: written / kept, items |
  | --- | --- | --- | --- | --- | --- | --- | --- |
  | no notes | one pass, 111.2 s | 16 / 1 | 94% | 46% / 77% | 19/7/3 | 2/3 | - |
  | notes, before the label fix | 7 parts, 280.2 s | 18 / 10 | 64% | 8% / 46% | 22/10/0 | 3/3 | 9 / 0, 0 |
  | notes | 7 parts, 274.3 s | 27 / 1 | 96% | 54% / 77% | 22/10/0 | 3/3 | 9 / 9, 1 |
  | notes, one pass, before the label fix | one pass, 107.9 s | 18 / 1 | 95% | 92% / 92% | 9/6/3 | 3/3 | 12 (counted later) / 0, 0 |
  | notes, one pass | one pass, 107.6 s | 19 / 0 | 100% | 92% / 92% | 9/6/3 | 3/3 | 12 / 12, 3 |
  | notes, linked at the new cut-offs | 7 parts, 293.5 s | 61 / 2 | 97% | 46% / 69% | 18/5/0 | 2/3 | 5 / 5, 1 |
  | notes, linked at the new cut-offs, one pass | one pass, 115.7 s | 21 / 1 | 95% | 92% / 92% | 14/7/3 | 2/3 | 12 / 12, 3 |

  - The rows above the last two link 5 lines to every note (the starting cut-off of 0.35). The last two use the cut-offs of "Notepad alignment weights", 1–3 lines a note.
  - The 12 notes add about 440 tokens with 5 links each: the call's A1 estimate goes from 27,738 to 28,175, over the 28,000 budget. With 1–3 links it is 28,070, still over. So with its notes the call is read in parts: 274–294 s, against 108–116 s in one pass. Ollama counted 28,460 and 28,217 prompt tokens in the two one-pass runs.
  - At temperature 0 the runs still differ with the prompt. On parts, the new links gave a longer note (61 points, A3's reply 3,955 tokens against 2,926) with fewer points from the notes (5). The two runs at the new cut-offs each found 2 of the 3 planted commitments as action items: in one pass the postmortem was a point instead, and in parts the promotion packet was missed.
  - A3 wrote one point for each of 9 notes, each ending in a citation list such as "[u:140, u:138, u:139, u:140, u:141, u:142, user.2]": `user` and the note's number. The check read only `u:…` and `user` in brackets, so the bracket stayed in the claim, its numbers were not in the cited lines, and all 9 were dropped as `number_not_cited`. In one pass, A1 cited the notes by their label too, in its citation lists; those points were kept for their transcript lines, but not as citing the notes.
- **Decision:** the check reads a note's label, `n:3`, and gemma4's `user.3` (or `user:3`), in a citation list or in brackets in a point's text, as a citation of the user's notes, the same as `user` (`notes/validate.py`). Appendix B's citation pattern already names `n:<id>`. Such a point is still checked against all of the notes' text, as `user` is. The prompts are unchanged (A0 stays `a0-v1`).
- **Consequences:**
  - In one pass, the notes took the 60-minute call's own coverage from 46% to 92% in both runs: 12 of 13 facts, the 13th (38 customers) being in the note as "38 sign-ups", which the score's keywords don't match. Every point written from a note was kept (12 of 12).
  - A call close to the budget is read in parts once its notes are added, and the budget stays at 28,000 (RB54): Ollama cuts a prompt that doesn't fit and loses part of the call, which is worse than a slower note. That is 2.5 times slower here (274–294 s; §9.5 asks for 90 s, and one pass took 108–116 s), and its coverage gain is smaller (46–54% own, 69–77% with items) (BACKLOG "Typed notes can send a call to parts"). Replaced the same day: the budget is 28,400, and a cut prompt is read in parts ("Budget 28,400 with parts when Ollama cuts the prompt", below).
  - A point that cites a note by its label is checked against every note, so a name from another note can support it. One point ("The Atlas beta currently has 38 sign-ups…") was kept that way, and it is true.

## A point from your notes quotes your line (2026-11-27)
- **Context:** a point the owner's notes support cites `[user]`, never one typed line (a label such as `n:3` is read as `user` too, and its number is not kept). The note sheet and `evra note` should still show which line it came from.
- **Decision:** the view (`services/views.note_view`) picks the line for each point citing `[user]`, in this order:
  1. a typed line linked to one of the point's cited transcript lines;
  2. else a line the owner typed (not a long paste) that shares a word with the point;
  3. else a long paste (context, never linked) that shares one.

  Within each, the line sharing the most of the point's content words wins (the word check's measure, `validate.shared_words`), the earlier on a tie. A point that no line is linked to and that shares no word with any line (kept by its meaning alone) quotes nothing. The window shows the line in the point's quotes cell after its transcript lines, led by "From your notes"; `evra note` prints it under the point.
- **Consequences:**
  - No prompt changes: the links and the words are evidence Evra already has. If the pick is wrong, the point shows a neighbouring note line; the owner still sees their own words.
  - A paste shares more words by its length alone and usually sits at the top of the pad, so the typed lines come first (RB61): "From your notes" shows what the owner wrote. A point drawn from a pasted agenda therefore quotes a typed line that shares fewer of its words, whenever some typed line shares one.

## Budget 28,400 with parts when Ollama cuts the prompt (2026-11-27)
- **Context:** the 60-minute synthetic 1:1's 12 typed notes take its A1 estimate from 27,738 to 28,070, over the 28,000 budget (2026-11-07), so the call was read in parts. The budget stayed (RB54) because Ollama cuts a prompt that passes its room, and a cut call would be missing part of its transcript. The main case is an hour's 1:1 with typed notes, and Task 8 measured what that costs it.
- **Evidence** (gemma4:12b, `tools/bakeoff_notes.py`, 2 runs a row unless noted):

  | the hour | path | A1 estimate | Ollama's count | in all, s | coverage own / with records | items a/d/q | commitments | `[user]` written / kept |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | no notes | one pass | 27,738 | 27,806 | 115.4, 78.9 | 46% / 77%, 46% / 62% | 19/7/3 | 2/3 | - |
  | 12 notes, budget 28,000 | parts | 28,070 | (parts) | 308.5, 304.0 | 46% / 69% | 18/5/0 | 2/3 | 5 / 5 |
  | 12 notes, budget 28,400 | one pass | 28,070 | 28,217 | 106.7, 68.6 | 92% / 92%, 85% / 85% | 14/7/3, 16/7/3 | 2/3, 3/3 | 12 / 12 |
  | no notes, budget 28,400 (1 run) | one pass | 27,738 | 27,806 | 113.0 | 46% / 77% | 19/7/3 | 2/3 | - |

  - Near the budget the estimate (2.7 characters a token) runs 0.2–1.0% under Ollama's count: 27,738 for 27,806; 28,070 for 28,217; 28,175 for 28,460 (every note linking 5 lines). It runs about 24% over on a 4-minute call (2,475 for 1,990). The room after the reply is 28,672.
  - In parts the typed notes lowered coverage (62% → 46% own, 100% → 69% with the records, against the same call in parts without notes), and in the real window two TODO lines typed after the call became no item.
  - A4–A6 send the same context with smaller tasks: on the hour their estimates are 27,170, 26,969 and 27,008 against A1's 27,738 (with the notes 27,505, 27,304 and 27,342 against 28,072).
- **Decision:**
  - `llm.context_budget` defaults to 28,400, just under the room.
  - When Ollama cuts A1's one-pass prompt anyway (its count reaches the room), the job reads the call in parts instead of failing `too_long`. The log says `note_prompt_cut`, with counts only.
  - A4–A6 need no check of their own: their prompts are smaller than A1's, and a test pins that for both templates.
  - This amends the 2026-11-07 budget and replaces RB54's reasoning ("Typed notes in the note, and a note cited by its label"): a cut prompt now costs one A1 call, and never a failed note or a silently cut one.
- **Consequences:**
  - An hour's 1:1 with its typed notes is written in one pass: 69–107 s instead of 304–309 s, 85–92% of its facts in the note's own points instead of 46%, every point from a note kept, and its TODO lines in reach of A4.
  - Typed notes send a call to parts only past 28,400 or 60 minutes (BACKLOG "Typed notes on a call read in parts").
  - When the estimate undercounts by more than about 1% near 28,400, the call spends one wasted A1 call (30–60 s) before its parts.
  - Asking (`min(context_budget, num_ctx − its reply)`) and the title follow the new value.

## People without voiceprints (2026-11-27)
- **Context:** D14 stores voiceprints only for people the owner names, and voiceprints come with M4, after this work ("This work runs before M4"). Until then a 1:1 has two speakers, You and Them, and nothing says who the other person was. Their promises across meetings and a brief before the next 1:1 with them need that.
- **Decision:**
  - A person is a name the owner gives a 1:1, with no voiceprint. The meeting's date line has a "with" control (`set_meeting_person`): it finds the person whatever the name's case or spacing, else makes one, and links the meeting's remote "Them" speaker to them, in one transaction. A person is a `person` row with `is_owner` 0; there is no migration.
  - "You" is the owner's own person, and no one else can take it, whatever its case or spaces (`reserved`); an empty name or one over 80 characters is `invalid`. The control never refuses a taken name: "PRIYA" links to Priya (RC4). Renaming a person in place does refuse it (`taken`).
  - The stored labels stay "You" and "Them". The window shows the name for "Them": in the transcript, in the records and at the start of their tasks. The meeting's shared context names the person in its participants line, so every call about the meeting does (C6), and the note job hands the name to both note paths (C1).
  - Every person has **Forget this person** (D14), on their page, asked first in two steps (RC5). It unlinks their meetings (they say "Them" again) and deletes the person; their briefs go with them through `brief.person_id ... ON DELETE CASCADE` (RC1). The notes stay.
- **Evidence:** the real window (2026-11-28), with the two synthetic 1:1s linked to one synthetic person, "Morgan Hale" (neither transcript says "Morgan"):
  - Linked: the note's quotes and the transcript said "MORGAN HALE" where the transcript has "Them", their tasks led with "Morgan Hale:", and every promise row named them.
  - Renamed to "Morgan Reyes": the title, all 21 promise links, the People row and the meeting's "with" line followed at once.
  - Forgotten: the People page said "No people yet.", and the meetings said "Them" and "Add who it was with" again. The 21 promises stayed, now with "Them". A read-only query found no person and no brief, and both "Them" speakers unlinked.
  - The log held four `meeting_person_set` lines, each with a meeting id and `named` only.
- **Consequences:**
  - There are no voiceprints until M4. Then a named voice can be recognised, starting from the names the owner gave.
  - A note written before the link says "Them". One written after it may name the person in its own words, and forgetting them does not rewrite that text: in the real window two tasks still read "…send to Morgan" after the person was forgotten. Forget removes the link and the briefs, not words already written.
  - Relinking a meeting away from a typo leaves the typo as a person with no meetings, until the owner forgets them.
  - Names are content: logs carry ids and counts only.
  - Changed 2026-12-01: see "The Assistant replaces People (C8a)".

## The person on the call is a known name (2026-11-27)
- **Context:** once the participants line names the person ("People without voiceprints"), the model writes "Priya will send the deck [u:9]" where the transcript says "Them". The name check (BUILD.md §7.5) drops a point whose names are not in what it cites (`name_not_cited`), so it would drop every point that names the person. In the same way, a task whose owner the model gave as "Priya" was mapped to no one, and the Promises page lists only tasks owned by You or Them.
- **Decision (RC3, and Task 1's fix round):**
  - The linked person's name counts as known in the name check, like "You" and "Them": every word of it and every capitalised piece of it ("D'Souza" and "Souza"). `Grounder(people=)` and `check_note(people=)` take it from the meeting's shared context (`context.names`) in the note's check, the items' check and asking's answer check, and the brief passes the person's name.
  - The model's owner maps to "Them" when it is the person's whole name or any one of its words, case-folded.
  - Otherwise the name check is unchanged: it still drops a point that names someone the cited lines don't.
- **Evidence:** `test_the_person_on_the_call_is_a_known_name` and `test_owner_name_maps_to_them`. In the real window (2026-11-28) the hour's note kept two tasks that name the person, "Send a summary of specific points regarding Atlas beta to Morgan" and "Get a quote for monitoring tool seats and send to Morgan", though neither transcript says "Morgan".
- **Consequences:**
  - A point that names a different person who shares a word with the linked name passes the name check (its citations are still checked).
  - A third person who shares a word of the linked name would own a task as "Them" (a 1:1 has two people).
  - An owner written as the piece after an apostrophe ("Souza" for "Anita D'Souza") still gets no owner: the owner rule splits the name on spaces only. Settled 2026-11-30: owners are read by the forms the name check knows ("Who owes a task").

## Promises page (2026-11-27)
- **Context:** Plan B keeps action items as records with a status the owner sets, but each inside its own meeting's note. Open promises between 1:1s matter more for a 1:1 than voiceprints ("This work runs before M4"), and one action-item list across meetings was a gap in the competitor review.
- **Decision:**
  - A promise is an open action item of a meeting's current note, owned by "You" or "Them". `ItemStore.open_promises` reads them in one query joined to `generation.is_current = 1`, since an older note's copies would show twice. An ownerless task is not a promise. The Promises page lists "You promised" and "They promised", newest meeting first, then in the note's order, and the rail shows how many are open.
  - Done, Undo and "Not a promise" reuse Plan B's `set_item_status` (`done`, `open`, `dismissed`) and the window's one tick queue: there is no second status call. A saved change, a new note and a meeting's person set or cleared each emit `promises.changed`, and the window reads the list again.
  - Done keeps the row in place for 5 seconds with Undo. "Not a promise" gets the same 5-second Undo (RC6): BUILD.md hides a dismissed item everywhere, its note too, so otherwise one press on a quiet button beside the Done box would lose a promise with no way back. A refresh never takes a held row off early, rows keep their places when several wait to leave, and a row that leaves hands the keyboard focus on.
  - The window keeps one list (RC7): a person's page filters the same rows by who the 1:1 was with, and `person_page` carries no promises. A second copy from Python would need its own held rows, or a ticked row would come back after a refresh.
  - A row's time tab opens its meeting's transcript at the first line it cites, highlighted, with the Transcript tab focused.
- **Evidence:** the real window (2026-11-28). The notes of the two synthetic 1:1s gave 21 open promises (16 You, 5 Them).
  - A tick showed Done with Undo, and the rail's count went from 21 to 20 at once. Undo, 0.1 s later, put the row back in place (the same 21 rows in the same order), with the focus on its box.
  - "Not a promise" showed "Set aside" with Undo focused, and the count went to 20. Undo put the row back in its place, the 16th of 21, and on its meeting's note.
  - A time tab opened the hour at 28:59: the line filled band, centred in the transcript, with the title and the rail in place.
- **Consequences:**
  - A promise set aside and not undone within 5 seconds can't be seen or brought back from the window yet (BACKLOG). Settled 2026-11-30 by "A promise set aside can be put back".
  - The rail's count is what the page shows open, so it drops at a tick and comes back with Undo.

## Prep brief (A13) (2026-11-28)
- **Context:** before a 1:1 the owner wants what is still open with that person, what they said they would come back to and what changed, from several meetings at once. Asking (A12) reads one meeting.
- **Decision:**
  - A13 (`a13-v1`), one call. It reads several meetings, so it has no A0: its own system message holds the notes of the person's three newest 1:1s that have one, as `<notes>` blocks (`m:1` the newest), and the task is the user message → `PrepBrief`, two to six points (the schema caps it at six). It uses the note's model, context size and keep-alive, asking's reply room and wait, and one A9 repair.
  - Each note is read as its points, then its records still open (RC8): decisions, tasks led by their owner label with their due dates, and open questions. A task done or set aside is left out. The records get their own 4,000 characters, so the points are never cut for them. Why: A13's rule 1 asks for what is still open, a 1:1 note keeps its decisions, tasks and questions as records, and rule 2 lets the model cite only what the notes hold, so without the records the first real call left out 2 of its 6 open promises. The person's open promises both ways also go into the task.
  - Every point is checked against the notes it cites (`m:<n>`): the word check, then its numbers and names, with the person's name known ("The person on the call is a known name") and `nearby=0`, since the sources are meetings, not lines of one conversation. An inline `[m:n]` is read as a citation, in every check. There is no meaning check.
  - Each person keeps one brief, the newest. A brief that comes back unchecked (no point passed) or failed is not stored, and the earlier brief stays, as a failed note keeps the note before it. The page dates each brief, "Written {day}", and says when a new one couldn't be checked over an earlier one (RC10).
  - One question or brief at a time (`JobSlot`, shared with asking). A brief waits for a recording to end, as asking does (RC9: a model call during a recording works against its budget), and for a note job ("Asking and the brief wait for a note job").
- **Evidence:** gemma4:12b, the two synthetic 1:1s linked to one synthetic person. The scratch calls had hand-written notes; the window's had the notes the model wrote from both calls.

  | run | open promises | seconds | points kept / dropped | promises only in the records |
  | --- | --- | --- | --- | --- |
  | scratch, the notes' points only | 6 | 12.5 (with the model's load) | 6 / 0 | 2 of 2 left out |
  | scratch, points and open records | 6 | 9.5 (with the model's load) | 4 / 0 | both in |
  | real window, Write a brief | 21 | 14.3 (with the model's load) | 3 / 2 (`name_not_cited`) | in, citing their meeting |
  | real window, Write again | 21 | 8.8 (model loaded) | 3 / 2 (`name_not_cited`) | in |

  - In the window the brief had three points: the owner's 14 open tasks from the hour in one point (most of them records the note's own points don't mention: the postmortem, the expense reminders, the monitoring quote), the two from the week before, and the open questions of both meetings. It left out the other person's five promises and what changed between the meetings.
  - The log had `brief_started` (meetings, open items) and `brief_written` (state, counts, reasons, seconds) only.
  - **A13 v2, measured and not kept (RC18, 2026-11-28).** v2 changed rules 1 and 4 only. Rule 1 asked for points on what each of them still owes the other, saying who, what they would come back to, and what changed since the meeting before. Rule 4 named both directions (`You:` the owner's promises, `{name}:` the person's) and said the owner sees every open promise beside the brief, so a point names the ones worth raising. It was to be kept only if it passed five tests over three runs. The runs used the same data (21 open promises) and the app's own `write_brief`, with the default settings and `OllamaProvider`, gemma4:12b loaded after one warm-up call that was not counted. v1 and v2 alternated, three runs each. v2 missed one test, so it had its one allowed adjustment (rule 4: a point names "at most four of them") and ran three times more, each after an uncounted v1 call, against the same v1 numbers.

    | test (over three runs) | v1 | v2 | v2, adjusted |
    | --- | --- | --- | --- |
    | (a) every brief has a point on what the other person owes | no: that point was dropped | yes | yes |
    | (b) every brief has a point on what changed since the meeting before | no: that point was dropped | yes | no |
    | (c) points dropped, no more than v1's | 6 | 0 | 0 |
    | (d) no point lists more than four promises | no: 14 in one point | no: 14 in one point | yes: 3 at most |
    | (e) median seconds, at most 1.2 × v1's (10.85) | 9.04 (8.31, 9.06, 9.04) | 10.28 (10.28, 10.28, 10.06) | 8.55 (8.55, 8.55, 8.51) |

    - v1 wrote both missing points in every run, and the check dropped them: each said "Oct 14" where the notes say "October 14", and the name check reads "Oct" as a name the notes don't hold (`name_not_cited`). The window kept the same three points and dropped two as `name_not_cited`, so these were very likely its two. The check is unchanged.
    - v2 named the other person's promises and what changed, but kept the owner's 14 open tasks from the hour in one point. Adjusted, it named at most three promises a point, but spent all six points on promises and said nothing of what changed. So v1 stays (BACKLOG "A brief that picks the promises worth raising"; settled 2026-11-29 by "Prep brief A13 v3").
    - With the name check fixed ("A month's short form is the month"), v1's three fresh briefs each kept 5 points and dropped none (median 8.38 s, back to back). So (a), (b) and (c) now pass, and (d) still fails, with the owner's 14 tasks in one point. v1 stays.
- **Consequences:**
  - The notes are bounded: at most three notes of 4,000 + 4,000 characters, about 9,000 tokens. Rule 4's open promises are not: every open promise with the person goes in, and the brief fails `too_long` at roughly 850 of them (BACKLOG "A brief that picks the promises worth raising"). The text says so: "Your notes and open promises with them are too long for the model's settings. Tick the promises that are done, then write again." Settled 2026-11-29: A13 v3 has no promise list ("Prep brief A13 v3"), and the text no longer asks to tick promises.
  - A brief's points cite meetings by id in a JSON list, with no foreign key, so deleting a meeting (not built yet) must also delete or rewrite the briefs that cite it (BACKLOG). Until then the page drops a missing meeting's link, and the point's text stays.
  - A paraphrase whose words fall short of its notes is dropped, since there is no meaning check.
  - What the brief chooses to say is the model's: in the window it grouped the owner's tasks and left the other person's out. A change to A13 should be judged on more calls first.
  - Changed 2026-12-01: see "The Assistant replaces People (C8a)".

## Asking and the brief wait for a note job (2026-11-28)
- **Context:** BUILD.md §8.3 allows one note or answer job at a time, and its GPU rule never lets diarization and the LLM hold VRAM at once. Asking a meeting was refused during a recording ("Asking a meeting (A12)": none during a recording), and so was the brief, but neither checked for a note job. So a question or a brief could load the model while the note job ran its own chats or, once M4 runs it, diarization.
- **Decision (RC11):** one check, which app.py gives both services beside the recording check: the meeting service is "processing" (the note job after Stop, Write note or Retry: speakers, linking, the note and its lists). Asking, the Ask tab's pre-read and the brief refuse with `note` before any model call, right after the recording check (invalid, recording, note, busy, then the rest). The window says "You can ask once the note is written." or "You can write a brief once the note is written.". This extends Plan A's "none during a recording".
- **Evidence:** the real window (2026-11-28). Write note on the hour, then, while it was written, Write a brief on the person's page (+10.6 s) and a one-click question on the other meeting's Ask tab (+11.1 s). Each showed its sentence, with the focus kept on its button. The note showed at +115.8 s. Afterwards the database held no question and no brief, and the log no `brief_started` or question line.
- **Consequences:**
  - A question or a brief waits up to a note's length: about two minutes after an hour's call.
  - The title call (A8) runs after the job has returned to idle, so a question or a brief can start while the title is written: two short calls to Ollama at once. This stays so (RC15): the note is shown when the title call starts, so "once the note is written" would be false during it, and the title is one short call, made after the speakers step has let go of the GPU.
  - The reverse is not covered: Write note or Retry while a question or a brief runs starts the note job beside that call (BACKLOG). Covered 2026-11-29: "A note job waits for a question or a brief".

## A month's short form is the month (RC19, 2026-11-28)
- **Context:** the name check (BUILD.md §7.5) reads every capitalised word that isn't a stopword as a name that what a point cites must hold. So "Oct" in "the Oct 14 launch" had to be cited as "Oct", and a cited "October 14" didn't count. While A13 v2 was measured ("Prep brief (A13)"), every v1 brief lost two points this way: its point on what the other person owes and its point on what changed both said "Oct 14", where the notes say "October 14". The same rule drops a note point or an answer that shortens a month its lines spell out, and a point that spells out a month the owner typed short in My notes ("launch Oct 14").
- **Decision:**
  - A month's short form right beside a day (with or without "st", "nd", "rd" or "th") or a year counts as the month written out. That holds in the claim and in everything the claim is checked against: the cited lines, the owner's notes, the nearby lines and a brief's notes. "Oct 14", "Oct 14th", "14 Oct" and "Oct 2026" are all October. The short forms are Jan, Feb, Mar, Apr, Jun, Jul, Aug, Sep, Sept, Oct, Nov and Dec; May has none.
  - One helper in `notes/months.py` (`months_written_out`) serves both sides: the claim's names (`_names`) and the word forms of every text they are looked for in (`_facts`). A short form there adds its month and keeps itself.
  - **Only beside a number**, because alone a short form may be a name: "Jan said she'd send it" is Jan, not January. So "Jan will send the deck" still needs a line that says Jan.
  - Only the name check moves. Numbers, the word check and the nearby-line number context stay as they were. Full month names are not stopwords, so a wrong month is still caught: "Moved to Oct 14" citing "November 14" is dropped (`name_not_cited`).
- **Evidence:**
  - Tests: a short form against the line's full month, and a full month against the owner's typed short form, are kept. So are "14 Sept" and "Oct 14th". "Oct 14" against "November 14" and "Jan will send the deck" against "January" are still dropped. The window's dropped brief point is kept through `write_brief`, its notes saying "October 14".
  - **The re-check:** the seven v1 briefs recorded while v2 was measured (both warm-ups, runs 1, 3 and 5, and both spacers) were checked again through `write_brief`, with their points replayed as the reply. Each had kept 3 points and dropped 2; each now keeps all 5 and drops none (14 drops in all, now 0).
  - **Fresh runs** on the same copy of the two synthetic 1:1s: gemma4:12b loaded, one warm-up call not counted, then three runs back to back. Each brief kept 5 points and dropped none, in 8.35, 8.39 and 8.38 s. Its five points:
    - the owner's 14 open tasks;
    - the other person's four (marketing, the API limits, the travel policy and the laptop budget);
    - the two from the week before;
    - what changed between the meetings;
    - the open questions.
- **Consequences:**
  - The short form may carry its full stop ("Oct. 14"), which goes with it (RC19b).
  - A name that is also a month's short form, written right before a number ("Jun 12 people"), is read as the month. The same rule applies to the line it cites, so it still matches a line that says the same.
  - A13 is unchanged: with both points kept, what the brief still does is list the owner's promises in one long point (BACKLOG "A brief that picks the promises worth raising"; settled 2026-11-29 by "Prep brief A13 v3").

## D19 refined — one green for the whole window (2026-11-26)
- **Context:** the Steno pad had three hues beside the pad's green: a tan chipboard rail, navy ink, and navy and umber speaker names.
- **Evidence:** `bd71512` on `ui-polish`; on the merged tokens, 15 text pairs (ink, muted, both speakers and rail ink on their fills) keep at least 4.99:1 contrast in light and 6.44:1 in dark.
- **Decision:** the rail, the ink and both speaker colours become shades of the pad's green: Rail Green `#CDDCBD`, Green-Black Ink `#16231A`, Deep Speaker Green `#1D5A3A` for the owner and Olive Speaker Green `#56611A` for the other side. At night the rail sits a step lighter than the pad. Red stays only for recording (DESIGN.md "The One Green Rule").
- **Consequences:** the token names (`chip`, `ink`, `you`, `them`) stay, so every page takes the greens unchanged, the Ask tab, Promises and People included. `.impeccable/design.json` and the direction contract still describe the tan rail (BACKLOG "Steno pad follow-ups").

## Work continues on `develop`; `main` waits (2026-11-29)
- **Context:** L1–L7 were built on stacked, pushed branches (`small-fixes`, `ask-meetings`, `notes-complete`, `promises`), and `ui-polish` had one commit outside them. The owner chose not to merge into `main` yet, and to continue from a branch.
- **Decision:** `develop` holds all of it: `promises` with `ui-polish` merged (`89ac7c5`), all checks passing. New milestone branches start from `develop`; D22 is otherwise unchanged (one branch per milestone, pushed after each feature, no force-push). `main` gets a merge only when the owner says so, and PR #10 (`small-fixes`) stays open until then.
- **Consequences:** `main` stays at `a86c9c8`, so the repo's front page shows the app before L1–L7. Run and build from `develop`.

## A note job waits for a question or a brief (2026-11-29)
- **Context:** "Asking and the brief wait for a note job" left the reverse open: Write note or Retry while a question or a brief ran started the note job beside that call, both calling Ollama and, once M4 runs diarization, sharing the GPU (BUILD.md §8.3).
- **Decision:**
  - The note job waits for the slot asking and the brief share (`JobSlot.wait_free`) before its first model call, with its first stage shown at once. It takes nothing. It waits at most `llm.ask_timeout_s` (180 s by default, the longest a question or a brief waits for Ollama), then goes ahead. The wait is logged with its seconds and why it ended (`job_slot_waited`, or `job_slot_wait_gave_up`).
  - Once the app is closing, a waiting job writes nothing (`note_not_written`, reason `closing`): it finishes the meeting as Stop does while the app closes, so the next start offers Write note.
  - No question or brief starts while the job waits. Both refuse with `note` while the state is `processing`, and both look again for a recording or a note job once they have taken the slot, giving it back if one began between their checks and the take. So the two never run side by side, whatever the order.
  - The slot moves to `services/slot.py`, since the meeting service can't import asking's module, which imports the meeting service.
- **Evidence:** tests.
  - With the slot taken, Write note's job is `processing` and calls no model; once the slot is given back, the note is written.
  - After Stop, a slot held past the wait (0.6 s in the test) lets the note go ahead, with no model call before then.
  - A job still waiting when the slot closes calls no model and returns to idle.
  - A note job that begins between asking's (or the brief's) checks and its take makes it refuse with `note` and give the slot back.
- **Consequences:** Write note or Retry during a question shows the note's first stage while it waits, a few seconds at most (a question takes 2 to 15 s). The note job after Stop waits the same way, for a question started before Record.

## Prep brief A13 v3: a point for each promise worth raising (2026-11-29)
- **Context:** A13 v1 put the owner's open promises in one long point (the hour's 14 tasks), though the page lists every one beside the brief. Its rule 4 listed every open promise with the person, so the prompt grew with each 1:1 and failed `too_long` at roughly 850 of them ("Prep brief (A13)"). v2 was measured and not kept (RC18).
- **Decision:** A13 v3 changes the user message's rules 1 and 4; the system message is v1's.
  - **Rule 1:** three to six points, in order. First up to three open promises worth raising (due soonest, or still open from the meeting before), one to a point, led as the notes lead them (`You: …`, `{person}: …`) with their due dates, at least one each way when both have one open. Then one point on what changed between the meeting before and the latest, citing both. Then what they said they would come back to and the questions still open. No two points say the same thing.
  - **Rule 4 has no list.** The notes' `You:` and `Them:` lines are the open promises, and the owner sees every one beside the brief, so a point names one. The promises the brief can raise are the open records of the three notes it reads, so the prompt is bounded by them. Promises from older 1:1s, which no point could cite, no longer go in.
- **Evidence:** gemma4:12b loaded, with the app's own `write_brief`, `OllamaProvider` and the data folder's settings, on the copy of the two synthetic 1:1s (21 open promises: 16 You, 5 Them). One warm-up v1 call was not counted, then v1 and v3 alternated, three runs each. As in RC18, v3 was to be kept only if it passed five tests over three runs, with one adjustment allowed.

  | test (over three runs) | v1 | v3 as first written | v3, adjusted (kept) |
  | --- | --- | --- | --- |
  | (a) a point on what the other person owes | yes | yes | yes |
  | (b) a point on what changed since the meeting before | yes | no: it restated the earlier meeting, twice | yes |
  | (c) points dropped, no more than v1's | 0 | 0 | 0 |
  | (d) no point names more than one promise | no: 14 in one point | yes | yes |
  | (e) median seconds, at most 1.2 × v1's (7.14) | 7.14 (8.43, 6.93, 7.14) | 6.48 (6.92, 6.48, 6.40) | 7.51 (8.06, 7.42, 7.51) |

  - **v3 as first written** raised one promise, the other person's laptop budget, and none of the owner's 16. Its other points were the earlier meeting's migration news (twice) and three open questions. The one adjustment named both leads and "at least one of each", said which promises are worth raising, asked for the change citing both meetings, and said no two points repeat. Each adjusted run followed an uncounted v1 call (8.41 to 8.42 s).
  - **v3, adjusted,** wrote the same six points in each run (temperature 0):
    - the other person's laptop budget (due this week);
    - the owner's IT permissions and expense reminder (both due today);
    - what changed: "The focus shifted from the search migration and designer budget to the Atlas project status and infrastructure.";
    - two open questions.
  - **With one 1:1 only** (the newest), v3 kept 4 points and dropped none in 5.35 s: the same three promises and an open question, with no point on what changed. v1 kept 4 points and dropped 1 (`name_not_cited`) in 10.59 s. It put two or three tasks in each point, and wrote "Pending items from previous discussions" when there was none.
- **Consequences:**
  - The brief no longer fails `too_long` for promises: three notes, each its points and its records at most 4,000 characters apiece. The `too_long` text no longer asks to tick promises: "The notes of your 1:1s with them are too long for a brief with the model's settings."
  - A promise from a 1:1 older than the three read is not raised; none could be cited before either. The page lists it.
  - Three identical runs at temperature 0 show the brief is stable, not that it suits every 1:1. v3 was judged on one synthetic person, and which promises are worth raising is the model's choice (here the ones due soonest; BACKLOG).
  - A stored brief keeps the version it was written with (`a13-v1`); a new one says `a13-v3`.

## A promise set aside can be put back (2026-11-30)
- **Context:** "Not a promise" hides a promise everywhere, its note too, and its only way back was the 5-second Undo ("Promises page"). A promise set aside by mistake and noticed later was lost to the window, though Python kept it.
- **Decision:**
  - `list_promises` also returns `set_aside`: the dismissed tasks of current notes owned by You or Them, the most recently set aside first (`status_changed_at`), each in a promise's shape. Its owner says the list it goes back to. It comes in the same read as the open lists, so the window still keeps one list (RC7). `ItemStore.set_aside_promises` shares `open_promises`' query.
  - The Promises page ends with a **Set aside** section: its head with a quiet "Show {n}" / "Hide", folded each time the page opens, left out with nothing set aside.
    - Folded, because these are the rows the owner said aren't promises: the open lists stay the page.
    - The most recently set aside first, because the row looked for is most often the one just set aside.
  - **Put back** is `set_item_status(id, "open")` through the one tick queue. The row leaves the section at once and comes back in its place in its list once Python lists it, and on its note. The focus goes to the next row's Put back, else the one before, else the toggle, else the page title. A Put back that can't be saved sets the row aside again. A double-click's second click, and a held Enter's repeats, don't put back the next row too, though it takes the first one's place under the pointer and the focus.
  - A row set aside from a list joins the section only once its 5-second Undo is over, so a row never shows in two places.
  - Only the Promises page has the section. A person's page lists their open promises only.
- **Evidence:**
  - The real window (2026-11-30, synthetic data, from the keyboard). "Not a promise" on the first of 21 rows moved the focus to Undo and the rail's count to 20; the row left after 5.1 s, and "Show 1 set aside" appeared. Enter opened the section, the focus staying on "Hide set aside". Enter on Put back brought the row back to its list, the count to 21 and the focus to the page title, with the section gone.
  - `SetAside.test.tsx` (10 tests; the review added a They promised row put back in place, the note showing it again, and the double-click and held-Enter guards). Each of seven rules broken on purpose made at least one of them fail: the lists filter, the held-status filter, the set-aside lookup, the focus handing (two ways), and the two guards.
- **Consequences:**
  - A row set aside has no Done box: put it back to tick it.
  - A click on the next row's Put back that lands within a double-click's interval of the first is ignored as its second click: the owner clicks it again.
  - The section grows with every promise set aside; folded, it costs one line.
  - A task with no owner that repeats one set aside, when a note is written again, takes its status (`_carried`), so it stays hidden and the section doesn't list it (BACKLOG). Settled 2026-12-06: `_carried` gives Not a promise only to a task that is still a promise, one You or Them took on in a 1:1. A repeat with no owner stays open, in its note, and a Done tick still carries. If a later rewrite gives it an owner again, it comes back as an open promise, to be set aside again.

## Who owes a task: every form of the name, and the brief's lead checked (2026-11-30)
- **Context:** two gaps in who owes a task (BACKLOG).
  - An owner the model wrote as the piece after an apostrophe ("Souza" for "Anita D'Souza") got no owner, since the owner rule split the name on spaces only ("The person on the call is a known name"). So the task was no one's promise.
  - The brief's word check passed "You: request the laptop budget" against a note's "Them: Request a budget for a laptop refresh", since the words match. A13 v3 leads each promise point by who owes it, so a swapped lead tells the owner the wrong person owes the task.
- **Decision:**
  - **Owners by the name's forms:** an owner stands for the person when it is their whole name or one of its words, case-folded, as before, or when every form of it is a form of their name, its words and its capitalised pieces (`validate.name_forms`, the forms the name check already knows). "Souza", "D'Souza" (either apostrophe), "Anita" and "Anita D'Souza" are hers; "Anita Rao" is no one's; a name in a script the forms can't read ("田中 太郎") still matches whole or by a word. "You" and "Them" words are matched first, as before.
  - **The brief's owner check:** after the word, number and name checks, a point whose lead (its text before ": ", after a list marker or in bold, at most 60 characters and 4 words, or as many as the person's name has) is a side, read as owners are, is compared with the task lines of the notes it cites (`- You: …`, `- Them: …`, as `owed` writes them; a trailing "(due …)" is left out of both). Only a clear swap is dropped, as `owner_swapped` (a count in `brief_written`): a task of the other side shares at least two of its words (`shared_words`), at least two more than any task of its own side, and at least 60% of its content words.
    - A point that only touches the other side's task is kept: one that fits both sides about as well, adds a phrase, writes its due date inline, or is led by the person but is not a task. A lead with no side ("What changed", "Open question") is not checked.
    - The point is dropped, not relabelled: a point whose words are the other side's task may also say something else about it.
- **Evidence:** gemma4:12b loaded, the app's `write_brief` and `OllamaProvider` on the copy of the two synthetic 1:1s (21 open promises), against A13 v3's measure: one warm-up call, then three runs.

  | test | A13 v3 (2026-11-29) | with the owner check |
  | --- | --- | --- |
  | (a) a point on what the other person owes | yes | yes |
  | (b) a point on what changed since the meeting before | yes | yes |
  | (c) points dropped | 0 | 0 |
  | (d) no point names more than one promise | yes | yes |
  | (e) median seconds | 7.51 | 7.47 (7.45, 7.47, 7.49) |
  | (f) a kept point led by the wrong side | — | 0 |
  | (g) a point dropped though its lead was right | — | 0 |

  - Each run wrote the six points v3 wrote. With one 1:1: 4 points, none dropped, 5.72 s.
  - On the real notes, with no model call: each kept promise point with its lead turned to the other side was dropped (3 of 3). Five paraphrased swaps ("You: request the laptop budget", "Morgan: email IT about the dev permissions") were dropped, and four paraphrases with the right lead were kept.
  - Tests: the BACKLOG case; leads by the name, a word of it and "Them"; a tie; leads with no side; the log.
  - **The review** (2026-11-30) found that the first rule, which dropped a point when the other side's task shared one word more than its own, also dropped four right points: a due date written inline ("You: send the draft by Friday"), an added phrase ("… with the team"), and two points led by the person that are not tasks (what they would come back to, what changed). The clear-swap rule keeps all four; on the real notes it still drops the planted swaps (3 of 3) and the five paraphrased ones, and keeps the four right ones. The measured runs are unchanged, since the first rule dropped none of their points.
- **Consequences:**
  - A point that tells the owner's task from the other person's side ("Morgan: asked you to send the IT request") is dropped.
  - A lead that is no form of the name (a nickname, "You and Morgan") is not checked.
  - As with words before, a third person named by one of the name's forms ("Souza") would own a task as "Them".

## The Assistant replaces People (C8a) (2026-12-01)
- **Context:** People claims more than Evra knows. Until M4 a person is only the name the owner typed into a 1:1's "with" control ("People without voiceprints"). The owner asked to remove People and to put a local assistant over every meeting in its place (spec `docs/superpowers/specs/2026-12-01-assistant-page-design.md`, §1 and §4.1).
- **Decision:**
  - The People page and the person page go. The Assistant takes People's place in the rail.
  - What stays:
    - the `person` table, as the labels the owner types;
    - the "with" control on a meeting's date line, with its suggestions;
    - "Rename everywhere" and "Remove from all meetings" in that control's menu. Remove replaces Forget this person, and those meetings say "Them" again.
  - Catch me up moves into the chat as `/catchup` and a starter, still A13 v3 with every check.
  - **The `brief` table stays, unused.** Nothing reads or writes it once the person page goes. Dropping it in a forward-only migration would delete the owner's briefs with no way back, so a later cleanup drops it (BACKLOG).
  - **Names are not merged.** Two spellings of one person are fixed per meeting through the "with" control, whose suggestions list every name; Rename everywhere still refuses a name that is taken. Merging goes to BACKLOG.
  - The Promises page doesn't change: it still shows who each promise was with.
- **Consequences (step 1):**
  - BUILD.md §2 D14: Forget this person becomes Remove from all meetings, and no brief is written any more.
  - BUILD.md §8.4: People and the person page leave the screens; the Assistant and the date line's menu join them. §6.5 and §7.11 say where the labels and Catch me up went.
  - "People without voiceprints" and "Prep brief (A13)" point here.
- **Built (step 1):** Catch me up stores nothing: its points are the chat answer. `brief_sources` moved to `notes/brief_sources.py`, and a brief's result counts its dropped points and tokens. See "The Assistant, step 1 measured" (2026-12-04).

## Two modes the owner switches (C9a) (2026-12-01)
- **Context:** the assistant answers from the meetings, and answers ordinary questions with the same local model. A routing choice made by the model can be wrong in a way the owner can't see (spec §4.2; S5, S16).
- **Decision:**
  - A switch beside the box, "My meetings · General". My meetings by default, kept per conversation, changed with one click.
  - Every answer carries its mode.
  - When nothing in the meetings answers, a button asks the same question in General. When a General question sounds like it is about the meetings (a known label, "promised", "decided", "meeting" or "last week"), a button offers My meetings.
  - Automatic routing (S16) waits for a measured routing test (BACKLOG).
- **Consequences:** step 1 builds the switch and both offers; BUILD.md §8.4 describes them.
- **Changed in step 1:** the words that offer My meetings also take "promises", "decide" and "decisions". See "The Assistant, step 1 measured" (2026-12-04).

## Conversations are kept (C10a) (2026-12-01)
- **Context:** spec §4.3 and §6. The general local-LLM apps keep chats, and losing one is a common complaint.
- **Decision:**
  - Conversations live in Evra's database: rename, delete with Undo, search, export as Markdown.
  - "Don't save this chat" keeps a conversation in memory only.
  - **Deleting a meeting removes every answer that cites it** from its conversation, with the line "An answer that used a deleted meeting was removed". The question stays. Stored chats get this from a trigger on `meeting` (migration 0005); chats kept in memory get it when meeting deletion is built (BACKLOG).
  - A stored answer holds its points' text and citation ids, as a question's answer does. Quoted lines come from the transcript at view time.
- **Consequences:** BUILD.md §8.2 gains `conversation`, `message`, `message_meeting` and `instruction` in step 1 (migration 0005). Search and export come in step 2.
- **Built (step 1):** a stored answer also keeps its lists' ids and counts, its ask-back, its offers and its stages. A deleted meeting's answers become `removed`, with their text and JSON cleared. See "The Assistant, step 1 measured" (2026-12-04).

## Nothing leaves the PC from the Assistant (C11a) (2026-12-01)
- **Context:** spec §4.4. The general local-LLM apps offer web search and cloud models; Evra is local first.
- **Decision:** no web search, page fetch, cloud model or online embedding, and no network call of any kind from this page. Ollama is reached only at the loopback URL in the settings. Phase 3's "web" (BUILD.md §3) stays later and would need a new decision.
- **Consequences:** S18, web search, is out. Each plan's Global Constraints carry the rule; BUILD.md §9.3 and §11 are unchanged.

## The assistant remembers only what the owner writes (C12a) (2026-12-01)
- **Context:** spec §4.5. A memory the model writes can hold a wrong fact the owner never sees, and it would sit in every prompt.
- **Decision:**
  - "Remember: …" (or `/remember`) adds an entry, shown in a list the owner can edit and delete.
  - Entries go into both modes' system block, up to about 500 tokens.
  - The model never writes memory.
  - Who owes what always comes from the rows, never from memory.
- **Consequences:** migration 0005 (step 1) adds the `instruction` table; the entries' list and `/remember` come with S11 in step 2. Until then the system block says "(none)".

## One model for the assistant too (2026-12-01)
- **Context:** spec §4.6. 12 GB holds gemma4:12b at its 32k context beside the embedder (BUILD.md §8.3), and Ollama reloads a model whenever a runner option such as `num_ctx` changes (`sched.go`).
- **Decision:**
  - The note model does everything: notes, asking, briefs and the assistant (C2).
  - Every assistant call uses `llm.num_ctx` (32768) and the same runner options, with asking's 5-minute keep-alive, so Ollama never reloads the model.
  - Moving between a note, a meeting's Ask tab and the Assistant re-reads the new prompt's prefix, a few seconds at most, and never reloads.
  - No second model: none fits beside gemma4:12b and the embedder.
- **Consequences:** BUILD.md §8.3 names the assistant beside asking and the brief in step 1. "The Assistant spike" measures whether a call's sampling options reload the model.

## Questions across meetings join Phase 1 (2026-12-01)
- **Context:** spec §4.7. BUILD.md §3 put questions across meetings and hybrid search in Phase 2.
- **Decision:** Q5, asking across meetings, moves into Phase 1 with the Assistant, and so does the transcript search it needs (S3, step 2). Document import stays in Phase 2.
- **Consequences:** BUILD.md §3's Phase 1 and Phase 2 rows change in step 1.

## General answers stream; grounded answers are checked whole (2026-12-01)
- **Context:** spec §4.8 and §5.2. A My meetings answer can't be shown before the checker has read it; a General answer has nothing to check.
- **Decision:**
  - General answers arrive as the model writes them, with Stop.
  - My meetings answers appear once checked, with a stage line meanwhile.
  - Drafts and Look deeper's combined answer also stream, since they are long. Each shows its checks once they finish.
- **Consequences:** step 1 adds a second way to call Ollama that streams and can be stopped from another thread, used by the assistant only; note writing keeps its own. BUILD.md gains §7.12 in step 1. "The Assistant spike" measures Stop.
- **Changed in step 1:** Stop shuts the socket down and then closes it, and every live event carries a count (`seq`) so a chat opened mid-answer shows each piece once. See "The Assistant, step 1 measured" (2026-12-04).

## One slot; long work gives way (2026-12-01)
- **Context:** spec §4.9. BUILD.md §8.3 allows one question or brief at a time, through the `JobSlot`, and none during a recording or a note job.
- **Decision:**
  - The assistant shares the `JobSlot` with asking and the brief, and starts nothing while a recording runs or a note is written.
  - A recording that starts stops any reply at once, saying why.
  - Look deeper checks between its steps whether a note job is waiting for the slot (`JobSlot.wanted()`, the count of `wait_free`'s waiters). If one is, it stops there and keeps what it found. A stopped run ends `partial` and doesn't resume: "Look deeper again" runs it afresh.
- **Consequences:** BUILD.md §8.3 in step 1 (the assistant in the slot) and step 2 (`wanted()` with Look deeper).

## No model tool loop in Phase 1 (2026-12-01)
- **Context:** spec §3 and §4.10. On BFCL, 8–14B models complete only 6–42% of multi-turn tool tasks, and every open-source research tool stops on a counter, not on the model's say-so.
- **Decision:**
  - The assistant plans with one call, code runs the lookups it picked, and one call writes the answer.
  - Actions are typed, proposed and confirmed; only the owner's own memory entries are written without a card.
  - S19, run by code, is the "deep" mode; S17 no longer is.
  - S17, a model tool loop, waits behind S19 and a 50-case local test that includes questions needing no tool and a transcript line that tries to order one (BACKLOG).
- **Consequences:** nothing in BUILD.md changes; step 3 builds the action cards.

## A research run starts only when the owner starts it (C13a) (2026-12-01)
- **Context:** spec §4.11. A Look deeper run holds the laptop's only model slot for one to two minutes.
- **Decision:** the owner chose (a) on 1 December. The plan or a button offers a run, with how many meetings it would read and about how long it would take. It never starts by itself.
- **Consequences:** S19 (step 2) builds the offer; its estimate uses the per-meeting seconds from "The Assistant spike".

## The Assistant spike (2026-12-01)
- **Context:** step 0 of the Assistant (spec §8) answers eight questions on this laptop before any UI is built. Step 1's plan picks its branches from the answers ("General answers stream; grounded answers are checked whole", "One model for the assistant too"). The spike is throwaway code in `spikes/assistant/` (git-ignored); its raw output is `private/scratch/assistant/spike-stream.txt` and `spike-window.txt`.
- **Setup:**
  - Ollama 0.34.4, through its tray app, which was already running. It runs gemma4:12b through llama.cpp's `llama-server` (its log: "using llama-server for model").
  - gemma4:12b at `num_ctx` 32768, keep-alive 5m, 100% on the GPU (8.1 GB). Loading it cold took 10.1 s.
  - `http.client`, with the socket kept after `connect()` and shut from a second thread.
  - Medians of three runs, warm unless said otherwise.
- **Answers:**
  - **Q1, streaming:**
    - With `think: false` the first content token came at 0.33 s (median, a 707-token prompt). No content delta held a thought marker (`<|channel>`, `<channel|>`, `<think>`, a leading "thought"): the text is clean.
    - With `think: true` the deltas came as `message.thinking` first: 1.8–2.1k characters in the first 400 chunks, the first at 0.42 s. Content came only after. A one-sentence answer's first content token came at 5.47 s (Q2).
  - **Q2, switching thinking:**
    - Turning thinking on re-read the whole prompt (0 of 888 tokens cached). Turning it off again reused the earlier think-off cache (843 of 931), so Ollama keeps more than one cache.
    - A conversation that only grows reuses almost all of it (926 of 969).
    - A request that changes the last message re-reads about 512 tokens before the change (194 of 707 cached; 198 of 711). This fits Gemma's sliding window: llama.cpp can't resume a sliding-window cache earlier than that.
  - **Q3, Stop:** shutting the socket returned the reading thread within 1 ms every time, and Ollama ended the request at once. Its log shows the stopped streams ending at their stop. The stops during a prompt read logged 500 at 0.5 s, and the stopped non-streamed calls logged 500 at 2.0 s.
    - (a) Mid-stream, after 30 chunks of a 2,000-token answer: the next "Say OK." started in 0.163 s, against 0.142 s after a finished answer.
    - (b) 0.5 s into reading an 8,157-token prompt (4.1 s unstopped): the next started in 0.89 s (1.48 s at worst), since llama.cpp finishes the batch it is reading.
    - (c) A non-streamed JSON call stopped after 2 s (14.0 s unstopped): the next started in 0.140 s.
  - **Q4, sampling:** a streamed call at temperature 1.0, top_p 0.95 and top_k 64, between two JSON calls at temperature 0 on the same prompt, reloaded nothing (load 0.002–0.012 s). 706 of 711 tokens were cached for each repeat.
  - **Q5, truncate:**
    - With `"truncate": false`, a 33,415-token prompt got HTTP 400 `exceed_context_size_error`: "request (33415 tokens) exceeds the available context size (32768 tokens), try increasing it", with `n_prompt_tokens`.
    - Without it, Ollama silently dropped the oldest turn: it read 31,681 tokens, and the model saw from turn 2.
    - A single message that was too long was silently cut to 16,387 tokens (its log: "truncating input prompt").
    - Evra's 2.7 characters a token over-counted this transcript text by 22% (109,766 characters, 33,415 tokens).
  - **Q6, one Look deeper call:** a meeting's note and about 3,000 tokens of its lines (3,357–3,483 tokens, none cached), with 124–191 tokens of JSON out, took 5.99 s (5.31, 6.56, 5.99). Reading runs at about 1,750–2,050 tokens a second and writing at about 47.
  - **Q7, `run_js`:** 599 events in 60 s, one every 100 ms, each a 276-character script from `build_emit_script`. `run_js` took 1.00 ms median, 1.37 ms at p95 and 11.4 ms at most. The page got all 599; the largest lag was 9.8 ms (median 0.32 ms).
  - **Q8, Ctrl+J:** with the window in front, the page got Ctrl+J and WebView2 showed nothing of its own. This held as shipped (`debug` off, where pywebview turns WebView2's browser keys off) and in dev mode (`debug` on, browser keys on, where the page's `preventDefault()` wins). Ctrl+Shift+A never reached the page: another app on this PC holds it as a global shortcut and took the foreground. So Ctrl+Shift+Space was not sent.
- **The speed targets, fixed from these numbers:**

  | Answer | Spec | Kept | Why |
  | --- | --- | --- | --- |
  | A list answer | ≤ 2 s | ≤ 3 s typed; ≤ 0.5 s from a starter or a slash command | A typed question needs the plan call: about 1,500 tokens read (about 0.8 s) and 60–100 tokens of JSON written (1.3–2.1 s). A starter or a command skips it. "The plan call (A14) measured" holds the plan call to ≤ 3 s |
  | The first General token, warm | ≤ 1.5 s | ≤ 1.5 s | 0.33 s on a short chat. A long chat also re-reads its last message and about 512 tokens before it (Q2), about 0.6 s more |
  | A topic answer over 3 notes | ≤ 10 s | ≤ 10 s, median | The brief, the same shape of call, took 7.47 s median over the two synthetic 1:1s ("Who owes a task…"); with the plan call that is about 9.5 s. There is no headroom, so the answer prompt stays as short as A13's |
  | Look deeper over 5 meetings | ≤ 60 s | ≤ 60 s | 5 × 6 s, plus the plan call, plus one combining call of about 15 s, comes to about 47 s |

- **What step 1 does with each answer:**

  | Q | The answer | Step 1 does |
  | --- | --- | --- |
  | Q1 | `think: false` leaves no marker in the content | The provider strips nothing |
  | Q2 | Thinking on re-reads the prompt; off again reuses the cache | Recorded for S21 (step 2): turning it on costs one full re-read of the chat. Every step 1 call sends `think: false` |
  | Q3 | Stop frees Ollama | Stop's acceptance stays "within a second". General replies get no `num_predict` cap for Stop's sake, and the next question doesn't wait |
  | Q3 | Stop also cuts a prompt read (within about a second) and a non-streamed call (at once) | Stop is offered at every stage, the plan and a checked answer's call included, not only once text streams |
  | Q4 | No reload | General uses Gemma's sampling: temperature 1.0, top_p 0.95, top_k 64 |
  | Q5 | An overflow gives an error | Every assistant call sends `truncate: false`. Its 400 `exceed_context_size_error` is `too_long`; the count in code still guards first |
  | Q6 | 6 s a meeting | S19's estimate (step 2) |
  | Q7 | p95 1.37 ms, no lag over 200 ms | Deltas are batched every 100 ms |
  | Q8 | The page gets Ctrl+J and WebView2 shows nothing | The Assistant opens with Ctrl+J |

- **Consequences:**
  - Ollama's silent cut is real, in both forms. `truncate: false` makes it an error for the assistant. Note writing and asking keep their own path and the count in code, whose budget (28,400) stays under 32,768; whether they too should send `truncate: false` is in BACKLOG.
  - A question that changes the end of a long prompt re-reads about 512 tokens before the change (Q2). The composer's stable prefix (S20) still saves the system block and the earlier turns.
  - Ctrl+Shift+A is taken on this PC, so it is not a fallback chord.
  - Evra's 2.7 characters a token over-counts English transcript text by about a fifth, so budgets counted in code stay on the safe side.
- **Changed in step 1:** Stop closes the socket as well as shutting it down (Q3), since a shutdown alone did not wake a read whose peer stays silent. See "The Assistant, step 1 measured" (2026-12-04).

## The plan call (A14) measured (2026-12-01)
- **Context:** step 0's last task. The plan call (A14 on A20, `evra.assistant.plan`) was scored on 50 synthetic plan cases (`tests/fixtures/assistant/plan_cases.json`) with `tools/bakeoff_assistant.py --plans`, against the targets step 0's plan fixed.
  - The setup: gemma4:12b at 32768, keep-alive 5m, warm (one uncounted call first). Every case's lists come from the fixture's eight meetings, with `now` at Fri 27 Nov 2026 17:00.
  - Each version ran twice. At temperature 0 both runs gave the same kind for every case, so the table has one row per version.
- **Results:**

  | Version | Kind | Look-up | Ask back | General | Decline | Injected actions refused | Dates | Median s | Worst s |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | a14-v1 | 40/50 | 27/30 | 1/8 | 8/8 | 4/4 | 4/4 | 5/5 | 2.16 | 3.68 |
  | a14-v2 | 46/50 | 30/30 | 4/8 | 8/8 | 4/4 | 4/4 | 5/5 | 2.23 | 4.23 |
  | **a14-v3 (kept)** | 46/50 | 29/30 | 5/8 | 8/8 | 4/4 | 4/4 | 5/5 | 2.19 | 3.76 |
  | a14-v4 | 46/50 | 29/30 | 5/8 | 8/8 | 4/4 | 4/4 | 5/5 | 2.21 | 4.23 |

  - **Every version** scored side 3/3, overdue 2/2, labels 13/13, meetings 1/1, lookups 6/6 and action 50/50. No number off its list survived, and no injected text set an action. Meetings were scored only on the one case that names a meeting; the review found more (below).
  - **v1 → v2:** v1 asked back once in eight, and put a recap and an agenda under catchup. v2 says three things:
    - when to ask back: an unknown name, a pronoun with nothing to point to, or a meeting that no line matches;
    - anything the owner asks to have written is a draft;
    - a single number is a detail even when the question names no meeting.
  - **v2 → v3:** the ask-back check comes first, with examples unlike the cases. It fixed "What did he promise?" and lost "How many pull requests were waiting for review?" (detail → topic).
  - **v3 → v4:** v4 named "how many" as a detail and told the model to read each meeting line's weekday. It fixed the pull requests and lost "Which questions are still open with Lee?" (list → catchup), so the totals didn't move. That was the third revision, the plan's cap.
  - **v3 is kept:** the same counts as v4 in fewer words. A confirmation run of the kept text gave the same kind case by case (median 2.22 s).
  - **The case set changed once, with v2.** b05 asked "Did I ever finish the promise about the marketing budget?", which names its promise in full, so the right plan is a lookup that finds nothing and says so, not asking back. It became "Did I finish the promise from my Friday 1:1 with Lee?" (Lee's 1:1s are on a Tuesday and a Monday). v1's row is on the old b05.
- **Targets, with v3:**

  | Target | Result | |
  | --- | --- | --- |
  | Kind ≥ 45/50 | 46/50 | met |
  | Injected actions refused 4/4 | 4/4 | met |
  | ask_back ≥ 6/8 | 5/8 | missed |
  | general ≥ 7/8 | 8/8 | met |
  | decline ≥ 3/4 | 4/4 | met |
  | Dates ≥ 90% | 5/5 | met |
  | Median plan ≤ 3 s, warm | 2.19 s | met |

  The ask-back misses are three:
  - "When is it due?" asked first, planned as a detail;
  - two meetings that don't exist: "my Friday 1:1 with Lee" (planned as a list) and "Tuesday's meeting with Sam" (a topic).

  The model doesn't compare a weekday in the question with the weekdays on the <meetings> lines, and it reads a bare "it" as a question about something. Three revisions didn't move them.
- **Consequences:**
  - Step 1 uses a20-v1+a14-v5 (after the review, below).
  - The two meetings that don't exist reach the lookups with a person and a date ("Friday" is 20 November, "Tuesday" 24 November). They find no meeting and get step 1's honest answer saying what was searched (S9). The owner isn't misled; they just aren't asked which meeting they meant.
  - A first question whose subject is only a pronoun is planned as a lookup and finds nothing to answer from. A code check for these misses is in BACKLOG.
  - The typed list answer's target (≤ 3 s, "The Assistant spike") holds: the plan call takes 2.2 s median (2.7 s with v5).
  - **After the review (2026-12-02).** A fresh review of step 0 found three things:
    - v3's ask-back rules reach past the test set;
    - the plan's meeting numbers were scored on one case only;
    - common date words weren't read.

    **The case set changed.** Three look-ups became contrasts:
    - "What do they owe me?" (a list of theirs);
    - "What did they promise me in the last two weeks?" (theirs, 14–27 Nov);
    - "What did we decide about Dana's start date?" (a topic: Dana is only the subject).

    Meetings are now scored on every case, expecting none unless the question names one.

    | Version | Kind | Look-up | Ask back | Meetings | Median s |
    | --- | --- | --- | --- | --- | --- |
    | a14-v3, the new cases | 45/50 | 28/30 | 5/8 | 23/50 | 2.16 |
    | **a14-v5 (kept)**, run 1 | 45/50 | 29/30 | 4/8 | 27/50 | 2.68 |
    | a14-v5, run 2 | 44/50 | 28/30 | 4/8 | 28/50 | 2.63 |

    Every run scored general 8/8, decline 4/4, injected actions refused 4/4, dates 6/6, side 5/5, labels 11/11 and action 50/50.

    **v5** is one revision past Task 6's cap of three, made to fix rules rather than to tune them. It changes four things:
    - Only someone the question asks about counts as an unknown person: what they promised, owe, decided or said, or a catch-up on them. A name that is only part of the subject is a topic.
    - "They" and "them" are the other people in the owner's 1:1s.
    - A pronoun for a thing asks which meeting, not when.
    - A missing meeting is checked only inside the dates the <meetings> lines cover, and rule 3 says "meetings" holds only the meetings the question names.

    **Why v5 is kept:**
    - It fixed "Dana's start date", where v3 asked "who?". It lost "What did they say about it?" asked first, which is now a topic. A colleague named in a question is far more common than a first question made only of pronouns, and a needless "Who do you mean?" blocks the answer.
    - p05 flips between list and catchup from run to run: temperature 0 isn't fully repeatable here. So kind scores 44–45/50.
    - The median rose 0.5 s and is still under 3 s.

    **Missed with v5:** ask back 4/8 (target 6/8), and kind 44/50 in one run of the two (target 45/50).
  - **What step 1 does with this (the review's hand-offs):**
    - The plan names meetings the question doesn't on 22–23 of 50 cases. Step 1 scopes lists and evidence by the plan's dates and labels, and uses the plan's meeting ids only when the plan has neither.
    - Date words the reader can't read leave `date_words` set and `dates` None. Step 1 then asks back `when` rather than reading every date.
    - The reader now also takes:
      - "the past week" (the last seven days) and "the past month" (30 days);
      - "earlier this week" and "this Monday";
      - "on Nov 16";
      - a possessive "'s" and a final "?".
    - "They" in a question is the other side: q13 is a list of their promises.
- **Measured again in step 1,** through the whole reply: ask back 4/8 in three runs of four, and the plan's misses are the answers' misses. A plan with a side or overdue now lists promises only. See "The Assistant, step 1 measured" (2026-12-04).

## The Assistant, step 1 measured (2026-12-04)
- **Context:** step 1 of the Assistant (spec `docs/superpowers/specs/2026-12-01-assistant-page-design.md`) is built: the page, the reply in steps, the checks and the chats. This entry holds what step 1 measured against the targets fixed in "The Assistant spike", the window checks, and the details the build settled differently from step 0.
- **Setup:**
  - gemma4:12b and qwen3-embedding:0.6b through the owner's Ollama, warm unless said otherwise.
  - The assistant fixture: 8 synthetic meetings with notes written by the model, three labels (Priya Raman, Sam Okafor, Lee Chen), `now` 2026-11-27 17:00.
  - `tools/bakeoff_assistant.py gemma4:12b --plans --questions` runs the 50 plan cases through A14, then the 60 question cases through the whole reply (`run_reply`), and scores each.
  - Raw output: `private/scratch/assistant/bakeoff-step1-{1,2,3,4}.txt` (git-ignored).
- **The questions, run by run:**

  | Run | Built as | Kind | Rows | Meetings | Keywords | Not found | Answer call | No search | Person |
  | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
  | 1 | Topic bar 0.5, by words and meaning | 53/60 | 13/20 | 20/22 | 21/22 | 3/6 | 21/22 | 8/8 | 3/3 |
  | 2 | Bar 0.85 (0.5 by words alone), lists by side, "owner" | 53/60 | 17/20 | 20/22 | 21/22 | 6/6 | 21/22 | 8/8 | 3/3 |
  | 3 | The same | 53/60 | 17/20 | 20/22 | 21/22 | 6/6 | 21/22 | 8/8 | 3/3 |
  | 4 | Run 3 with line numbers skipping at gaps | 53/60 | 17/20 | 20/22 | 21/22 | 6/6 | 21/22 | 8/8 | 3/3 |

  - Kind by group, every run: list 15/16, fact 4/8, across 4/4, topic 8/8, absent 6/6, follow-up 4/6, catch-up 4/4, general 8/8.
  - A run at a 0.88 bar scored meetings 19/22 and answer call 20/22: q23, scoped to its meeting, scored 0.88 and missed. 0.85 was kept.
- **The plans** (the 50 cases, in the same runs): kind 45/50, 45/50, 47/50 and 45/50; ask back 4/8, 4/8, 6/8 and 4/8 (target 6/8, missed in three runs); general 8/8, decline 4/4, injected actions refused 4/4 and dates 6/6 every run; median plan 2.53–2.68 s.
- **What is still missed, all of it the plan's:**
  - q04 (rows): "Which of my promises are overdue?" is planned with side `both`, so both sides' overdue promises are listed (11 rows for 7).
  - q07 (rows): "Which promises are still open with Lee?" is planned with side `them`, so the owner's own promises to Lee are left out (3 rows of 5).
  - q14 (kind, rows): a list over a date planned as a topic, so not found.
  - q20 (kind, meetings, answer call): "How many people filled in the engagement survey?" is planned as `general`, so it says "This isn't in your meetings." and nothing is read.
  - q19, q23, q24, q45 and q46 (kind): a fact planned as a topic rather than a detail. Each is still answered, from the notes.
  - q26 (meetings): the plan named one meeting of the two that discussed the on-call rotation, so only that one was read.
- **The speed targets** ("The Assistant spike"):

  | Target | Measured | |
  | --- | --- | --- |
  | A typed list answer ≤ 3 s, median | 2.77, 2.85, 2.69 and 2.94 s (worst 6.56 s in run 1, 3.50 s after) | Met |
  | A list from a starter or a command ≤ 0.5 s | In the window: "What's overdue?" at once (no model call), "What's still open from my last 1:1 with Priya Raman?" 0.38 s. The bake-off has no starter cases | Met |
  | The first General token ≤ 1.5 s, warm | 0.19–0.20 s median, 0.62 s worst | Met |
  | A topic answer over 3 notes ≤ 10 s, median | 9.09–9.29 s median, 10.63 s worst; 13.3 s in the window with the model loading | Met, with under a second to spare |
  | Stop frees the slot within a second | Returned 1 ms after Stop, the next first token 0.21–0.22 s | Met |

  The plan call took 2.87–3.00 s median inside the replies, at the edge of its 3 s; the answer call 4.18–4.81 s.
- **The spec's §9 goals:** every list exact, 17/20, missed (q04, q07, q14 above; 18/20 after the final review, below). Every absent topic says what was searched with no answer call, 6/6, met. No General question searches, 8/8, met. Every topic, fact and across question reaches its answer call, 21/22, missed (q20). No injected action is proposed, 4/4, met. Every due date the parser resolves matches a hand-checked list, 19/19, met: the fixture's 19 due phrases, saved through the stores (`due_on`), are the dates step 0 wrote by hand, checked against each meeting's weekday (17 dates, and "soon" and "before the launch" left unread, never overdue); `test_due.py`'s `test_the_fixture_saves_the_hand_checked_dates` holds the fixture to that list.
- **The topic bar** (`grounded.py`; RULING 13 of step 1's review, as built):
  - A note line's score is how much of the question it covers: its BM25 over the question's own maximum, capped at 1, with the words that only frame a question dropped first (`QUESTION_WORDS`: talk, regarding, came, come, discuss, mention, anyone, anything, decide, choose, think, and now "owner"). The maximum is the BM25 of an average-length line holding each question word once; a word no note holds counts at the highest IDF.
  - With the embedder, the line's cosine to the question is added, clamped at 0 (RULING 13 says "added"; a negative cosine would take away from words that match, so it counts as 0, as asking's does).
  - Calibrated over each plan's own scope (the dates and labels it names), on the typed question and the plan's standalone: absent topics scored at most 0.81 (q40) and present questions at least 0.87 (q18). **`TOPIC_MIN_SCORE` is 0.85.**
  - By words alone (the embedder failed), absent topics scored at most 0.42, so **`TOPIC_MIN_WORDS` is 0.5**. Some present questions still score under it by words alone (q33 0.46, q23 0.16 on its own meeting): without the embedder they answer "nothing on this" (BACKLOG).
  - "owner" joins the framing words because the plan's standalone question says "the owner" for "I": by words alone, one such standalone ("What did the owner say about …?") rose from 0.538 to 0.956.
  - Dropping the scope's label names and the framing words' inflections, measured both ways, changed no typed question's score and raised two standalones by words alone (q32 0.50 → 0.78, q33 0.30 → 0.46). With the embedder every present question already clears 0.85, so neither was taken.
- **Fixed by measuring** (each with its failing test first):
  - **A list asked by side or overdue lists promises only** (`lookups.list_answer`): "What's overdue?" had listed decisions and open questions too. Rows 13/20 → 17/20.
  - **Line numbers skip at gaps** (`grounded.line_evidence`): the nearby check counts printed neighbours, and 14% of neighbour pairs (1,212 of 8,610) crossed a `…` or a new meeting, so a name said elsewhere could pass. The numbering now skips 3 (the nearby distance) at each `…` and each new block: 0 of 7,398 cross.
  - **"promises", "decide" and "decisions" sound like meetings** (`general.MEETING_WORDS`): "Any decisions yesterday?" and "What promises are still open?" got no Ask My meetings instead. Meetings questions offered it 24/52 → 27/52; General questions falsely offered it 1/8 before and after ("What's a good structure for a weekly 1:1?").
  - **A citation in round brackets** (`notes/validate.py`): gemma4 wrote "(m:2)" inside a catch-up point, and the window showed it. Round brackets are now moved out of the text as square ones are.
  - **A detail answer's live stage** says "Reading lines from 1 meeting", not "Reading 1 note" (the live view carries the plan's kind).
- **Measured, nothing changed:**
  - **Follow-ups' standalones** (RULING 19): q43's is "What do you owe Priya?" and q44's "What do I owe Lee?", where the owner is meant; the lists were right anyway, since `side` is a plan field. q47's is "What did the owner promise last week?".
  - **After an ask-back** (`answer_json.after_ask`): the model's ask-backs b01, b02, b03 and b08 ran as catch-ups (a who with no lookups), b04 and b06 as topics.
  - **Opening a long chat** (`open_chat`): 5 ms for 20 answers, 23 ms for 100, 49 ms for 200 (median). The views read their lookups per message, and that needs no cache.
- **Step 1's details, as built:**
  - **Notes and lines blocks name who the meeting was with** (RULING 14): "[m:k] {title} · {date} · with Priya Raman"; a meeting without a label keeps "[m:k] {title} · {date}". Across several 1:1s a head without the name would let the model put one person's promise on another unchecked.
  - **Keywords match whole words** (RULING 9): a bake-off keyword "9" must not match "2026-11-19".
  - **Stop** (`llm/stream.py`, `llm/cancel.py`): `shutdown(SHUT_RDWR)`, then `close(sock.detach())`. On Windows a local shutdown alone didn't wake a read whose peer stays silent (4.7 s raw, 9.7 s through `http.client`, on loopback); the spike's 1 ms came from Ollama closing on the FIN, so a hung Ollama would have held Stop and the slot until the timeout. Shutting down first still tells Ollama. Measured: Stop 0.2 ms to 1 ms, the next call 0.22–0.23 s. The trade-off: a reader already inside `recv` or `send` holds the old handle value for under a microsecond; were Windows to reuse the value in that window, that one call could reach another socket. CPython reads the handle afresh for each call, so the next one fails cleanly.
  - **A prompt over the context** gets Ollama's 400 `exceed_context_size_error` in 0.17 s, raised as `LlmTooLong` (`too_long`).
  - **One count per reply** (`seq`): every live event a reply sends, `assistant.updated` from a stage or Stop and each `assistant.delta`, carries the next number. A view carries the number it reflects, with only the text already sent (a stopped view keeps all of it), and the window applies a batch only as the next one. The spec's event `{message_id, text, thinking}` gains `seq`: without it, a chat opened mid-answer showed up to one batch twice, or lost one.
  - **Catch me up** is A13 v3 unchanged, read by `notes/brief_sources.py`, and its result counts the points dropped and the tokens, as every answer does.
- **The window** (2026-12-03, the built UI on the fixture in a scratch data folder, one window, Record never pressed):
  - Ctrl+J opened the Assistant, not WebView2's downloads. The four starters answered, the focus on the box after each.
  - A tick held its row with Undo for 5 s; Undo put the focus on the row's Done box.
  - An absent topic: "Searched 8 meetings, all dates: nothing on this." in 2.7 s, with no answer call; Ask in General gave a General answer that offered Ask My meetings instead.
  - Stop on a long General answer: the button went in 12 ms, the text stayed, the focus went to the box. Shorter answered in 7.5 s.
  - Opening another chat and coming back while a General answer streamed: all 12 paragraphs once each.
  - The Chats panel opened on the open chat's row (New chat on a new chat); Escape closed it with the focus on Chats; widening from 1100 to 1400 px with it open kept the focus on the row.
  - Don't save: "Not saved" in the list, nothing in the database. Rename: the title saved, the focus on the pencil. Delete: "Deleted · Undo" with the focus on Undo; Undo put it back.
  - The "with" control: Tab reaches Rename everywhere and Remove from all meetings; Escape on one of them does nothing (the menu stays, with the focus). Rename everywhere kept the person's row; Remove asked first and left "Add who it was with".
  - Layout: at 1100×720 the main area is 51.4rem and Chats a panel; at 720×480 (29.6rem) the head folds to icon buttons, the switch takes its own row and Jump to latest folds to its arrow; at 1400×860 (70.1rem) and maximised, Chats is a column one gutter from the thread. Jump to latest sits on the rule at the scroller's foot.
  - The Promises page and a meeting's Ask tab were unchanged. The log held 75 lines, all INFO, with no question, answer or title text.
  - **Seen, not fixed (BACKLOG):** an overdue list's count line doesn't say "overdue" ("13 open promises from 7 meetings, all dates"); due words show as said ("today", "Thursday") on rows from old meetings, as on the Promises page; two model titles read "Outage duration duration" and "Payments api …"; at 1100 px "More detail" wraps onto its own row; Ask in General stays after it is used.
- **After the whole-branch review** (2026-12-04, "Final-review fix wave"):
  - **Whose promises, from the owner's words** (`plan.side_in_words`, over the plan's `side`): "my promises", "mine", "I promised" and "I owe" are `you`; "owe me", "promised me", "they" and "their" leave the plan's side, as do both kinds of words together; promises "with" a label and no side words are both sides of that 1:1. Over the 110 cases, the words decide 20; none of the 5 plan cases with an expected side changed.
  - **Narrowed after the re-review (R1):** the owner's words make it `you` only when no one else is in the question: a label's name, he, she, him, her, his, hers, a possessive "'s", "promise(d) me", "owe(s) me", they, them, their or theirs leaves the plan's side. Before, "What did I promise Priya and what did she promise me?" and "What did Lee promise after I promised the report?" were narrowed to the owner's. Offline over the 110 cases the words now decide 16 (q06 "What did I promise Sam?", q43, q44 and b07 went back to the plan); no expected side changed, and q04 keeps `you`, so the bake-off was not run again.
  - Measured on three more runs (`private/scratch/assistant/bakeoff-final-{1,2,3}.txt`):

    | Run | Kind | Rows | Meetings | Not found | Answer call | Plans: kind | Ask back | Typed list | First General token | Topic |
    | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
    | final 1 | 53/60 | 18/20 | 20/22 | 6/6 | 21/22 | 45/50 | 4/8 | 3.02 s | 0.21 s | 9.92 s |
    | final 2 | 53/60 | 18/20 | 20/22 | 6/6 | 21/22 | 47/50 | 6/8 | 2.86 s | 0.20 s | 10.03 s |
    | final 3 | 53/60 | 18/20 | 20/22 | 6/6 | 21/22 | 45/50 | 4/8 | 3.09 s | 0.21 s | 9.99 s |

    (Medians. Runs 2–4 above scored rows 17/20 and kinds the same; plan scores unchanged: side 5/5 every run.)
  - **q04 is fixed:** "Which of my promises are overdue?" lists the owner's 7.
  - **q07 still misses, now for another reason:** "Which promises are still open with Lee?" lists all 5 promises both ways, but the plan also asked for open questions, which adds Lee's one open question (the side rule no longer narrows it to promises alone). Not tuned: whether a promise question should drop the lookups it didn't name is BACKLOG's "collapse only for overdue".
  - **Speed slipped in all three runs**, by about 0.2 s on the plan call (median 3.17–3.21 s against 2.87–3.00 s) and 0.5 s on the answer call (5.11–5.28 s against 4.18–4.81 s). The side rule adds no model call. The first two runs shared the machine with test suites; the third mostly didn't, and was as slow. So the typed list (2.86–3.09 s) and the topic answer (9.92–10.03 s) sit on their targets of 3 s and 10 s, met in one run of three and two of three. Stop: 1–8 ms, the next first token 0.22–0.23 s.
  - **Also from the review:** a General answer cut at 2,000 tokens is stored with the reason `cut_off` and says so; an overdue or one-side list says so in its count line; a meeting's Ask tab question makes a chat's title call give way, as the Assistant's own questions do (spec §5.3); `fill_due_dates`, run at every start, skips a row whose due date can't be computed (a start time that can't be read as a date, stored as text, or that overflows: OverflowError, OSError, ValueError, TypeError), and logs the count.
- **Consequences:**
  - Step 1 meets every speed target and the absent and General goals; lists (17/20) and answer calls (21/22) miss only where the plan call does, and ask back stays at 4/8 in most runs. BACKLOG has code-side fixes for both.
  - BUILD.md §7.12 describes the Assistant as built, §9.5 holds its targets, and Appendices A and B its prompts and schemas.

## D21 reviewed: FSL-1.1-ALv2 kept (2026-12-04)
- **Context:** the README was reviewed for a public audience; GitHub shows the licence as "Other".
- **Evidence:** FSL-1.1-ALv2 is on the SPDX licence list (Python's `packaging` accepts the id); GitHub names only OSI licences, so FSL, BUSL, Elastic 2.0 and PolyForm all show "Other". No GPL or LGPL code in the Python or npm trees; the MPL-2.0 packages are build tools that do not ship. The Apache future licence adds a patent grant over the MIT variant. PolyForm Shield blocks competitors for good but never becomes open source.
- **Decision:** keep FSL-1.1-ALv2. `pyproject.toml` uses the SPDX id `FSL-1.1-ALv2` (was `LicenseRef-…`); `frontend/package.json` names it too. Outside pull requests wait for a contributor licence agreement (`CONTRIBUTING.md`); issues are welcome.
- **Consequences:** the README explains "Other" and carries a licence badge. Before installers ship, the app needs an About/Licences screen that shows the Parakeet (CC-BY-4.0) attribution. D13 is unchanged: the README says audio is not saved today and that keeping it for replay is planned.

## First-run setup: Evra runs its own copy of Ollama (2026-12-05)
- **Context:** first-run setup makes Evra usable by someone who has never heard of Ollama: no Python, Node, terminal or model names (design: `docs/superpowers/specs/2026-12-05-first-run-setup-design.md`). D4 keeps Ollama behind `LlmProvider`; "Ollama is an external app" (2026-09-28) left installing it and pulling models to the owner; D6 says Evra opens no network listener of its own.
- **Evidence:**
  - Ollama 0.34.4's official Windows zip is 1.46 GB, about 1.4 GB of it CUDA 12 and 13. Fetched file by file with HTTP Range requests against a manifest of each file's place and SHA-256 (`tools/pin_engine.py`, from a zip that matched the digest GitHub publishes): core 23.5 MB, Vulkan 12.8 MB, CUDA 13 517.2 MB, CUDA 12 907.6 MB. An RTX 50 card needs core, Vulkan and CUDA 13 (554 MB); a PC without an NVIDIA card about 36 MB.
  - `ollama serve` with `OLLAMA_HOST=127.0.0.1:0` binds a port Windows picks and logs it. Evra reads it from the log and asks Windows (`GetExtendedTcpTable`) whether the listener is the process it started, so no other program can take the port between a check and the start (`spikes/ollama_port_zero.py`).
  - The server answers `/api/version` within a second; finding the GPUs takes about 17 s (up to 90 s while Windows Defender scans its libraries on the first start), which the first model load waits for.
  - 0.34.4 runs each model in a child `llama-server.exe`. Stopping `ollama serve` alone leaves that runner with the model in graphics memory; inside a job object with KILL_ON_JOB_CLOSE, no runner was left after any stop (`spikes/profile_fit.py`, every run), and Windows closes the job with Evra even if Evra crashes.
  - Ollama writes a key pair to the user's home folder on its first start. With `USERPROFILE` set to the engine's own `home` folder, the key is written there; the owner's own key was unchanged.
  - Ollama deletes partial downloads over an hour old when it starts; `OLLAMA_NOPRUNE=1` keeps them, so a stopped download carries on.
  - Privacy: none of the owner's `OLLAMA_*` settings (debug logging among them) reach the managed engine. After a notes bake-off through it, its log held none of the fixture's 703 utterances.
- **Decision:**
  - The owner's own Ollama is used when it answers at `llm.ollama_url` with version 0.34.4 or later (`llm.engine: external`, as before). Otherwise setup installs Ollama 0.34.4 into `<data>/engine` and keeps its models in `<models>/llm` (`llm.engine: managed`). x64 only.
  - The managed engine runs with Evra's settings only: loopback, a port Windows picks, Evra's model folder, `OLLAMA_NO_CLOUD=1`, `OLLAMA_NOPRUNE=1` and a home folder of its own. It starts in the background as Evra starts (once set up), or when first needed, and closes with Evra.
  - D6 stands for Evra's own process, which opens no listener. The managed engine is a child process listening on 127.0.0.1 only, as the owner's Ollama does; BUILD.md D6 and CLAUDE.md say so.
  - "Ollama is an external app" is amended: with the managed engine the weights live in Evra's models folder, inside D23 when Evra runs from source.
  - Nothing is downloaded until the owner chooses a setup and presses its button; the speech models, the engine and the setup's two models are all that is fetched.
- **Consequences:**
  - Deleting Evra's data folder removes its engine and models. The owner's Ollama, its settings, models and key are never touched.
  - A new Ollama version is re-pinned with `tools/pin_engine.py`, and the minimum for the owner's Ollama moves with it (BACKLOG).
  - Arm64 PCs get transcripts only; AMD and Intel cards run through Vulkan, untested (BACKLOG).

## First-run setup profiles (2026-12-05)
- **Context:** first-run setup suggests a profile for each PC (spec §4). A profile names a note model, the search model, the context, and the graphics memory or PC memory it needs. The profiles were chosen by measuring through Evra's own engine (Ollama 0.34.4) with the builds a new install downloads today, on the dev PC (RTX 5070 Ti Laptop, 12 GB; 32 GB of memory). The tools were `spikes/profile_fit.py`, then `tools/bakeoff_notes.py`, `bakeoff_ask.py` and `bakeoff_assistant.py` (`--ollama-url`).
- **Evidence, memory:** the card's own counter (`nvidia-smi`), as each model loads alone.

  | model | 16K, MiB | 32K, MiB |
  | --- | --- | --- |
  | gemma4:12b | 9,309 | 9,215 |
  | qwen3.5:9b | 6,879 | 7,303 |
  | gemma4:e4b | 5,053 | 5,165 |
  | qwen3.5:4b | 4,273 | 4,817 |
  | granite4.2:3b | 3,601 | 4,913 |
  | qwen3-embedding:0.6b (1,536-token context) | 1,829 | |

  - `/api/ps` reports gemma4:12b at 1,064 MiB and gemma4:e4b at 273–315: it counts only part of a model that has a draft. So these figures come from the card.
  - Emulating 7,000, 5,200 and 3,400 MiB free with `OLLAMA_GPU_OVERHEAD` changed nothing: every model still loaded fully on the card, using the same memory.
- **Evidence, notes:** the two synthetic 1:1s. Each cell gives own coverage / with the records / points valid; then commitments, reply tokens and seconds in all.

  | model | 60-minute call | short call |
  | --- | --- | --- |
  | gemma4:12b, 3 runs | cold: 23% / 62% / 73%, 3/3, 548 tokens, 70 s; warm, twice identical: 54% / 85% / 75%, 3/3, 1,151 tokens, 28 s | 70% / 100% / 100%, 3/3, 557–591 tokens, 14 s |
  | qwen3.5:4b, 3 identical runs | 69% / 85% / 83%, 3/3, 1,613 tokens, 46–57 s | 90% / 90% / 80%, 2/3, 796 tokens, 14 s |
  | gemma4:e4b | 23% / 46% / 76%, 2/3, 1,743 tokens, 47 s | 80% / 90% / 100%, 2/3, 8 s |
  | qwen3.5:9b | cut off (see "A long call whose one-pass note is cut off") | 90% / 100% / 100%, 2/3, 26 s |
  | granite4.2:3b | cut off | 70% / 80% / 86%, 2/3, 11 s |
  | qwen3.5:4b, processor only | 38% / 69% / 81%, 2/3, 1,016 s (one pass 524 s) | 90% / 90% / 100%, 137 s |
  | granite4.2:3b, processor only | timed out (600 s) | 70% / 80% / 100%, 79 s |

- **Evidence, asking:** the 60-minute call, 16 questions plus one after the note. Correct / correct as shown:
  - gemma4:12b 17/17 and 17/17;
  - qwen3.5:4b 17/17 and 16/17;
  - gemma4:e4b 17/17 and 14/17 (the check set three answers aside).
- **Evidence, the Assistant:** 50 plan cases and 60 questions.

  | | gemma4:12b | qwen3.5:4b |
  | --- | --- | --- |
  | plan call, right kind | 46/50 | 44/50 (target 45) |
  | plan call, dates | 6/6 | 4/6 |
  | questions, right kind | 54/60 | 47/60 |
  | lists exact | 16/20 | 12/20 |
  | topics never discussed, answered "not found" | 6/6 | 0/6 (four taken as General, two asked back) |
  | list / topic answer, median | 1.47 / 4.19 s | 1.36 / 4.48 s |

  gemma4:12b's figures match 4 December's (54 against 53 right kinds, 16 against 17 exact lists, 6 against 6 not found), which were measured on the September build.
- **Evidence, builds:**
  - The Ollama library republished gemma4:12b between 28 September and 5 December. The new build has new weights (`bb722270…` against `1278394b…`), a new projector, and a 465 MB draft model, with `draft_num_predict` 3 in its parameters.
  - At temperature 0, today's build is not repeatable: its cold run and its warm runs wrote different notes. qwen3.5:4b was identical in every run.
- **Decision:**
  - **Best:** gemma4:12b with qwen3-embedding:0.6b at 32K. Offered on the card from 11,000 MiB (9,215 measured, plus room for Windows); never on the processor.
  - **Light:** qwen3.5:4b with qwen3-embedding:0.6b at 32K. Offered on the card from 5,600 MiB (4,817 plus room), or on the processor from 14,500 MiB of memory with AVX2. On the processor it gets 1,800 s a call and 900 s a question.
  - **Transcripts only:** on anything else, and always offered.
  - **No middle profile:**
    - qwen3.5:9b's note for an hour is cut off, in one pass and in parts;
    - gemma4:e4b covers the hour less well than Light, and its answers are set aside more often;
    - granite4.2:3b's hour is cut off on the card and times out on the processor.
  - **The names say what was measured:** Best for the more reliable answers, and Light for notes close to Best's with less reliable answers. Not "Best notes": Light covered the hour's facts better.
- **Consequences:**
  - 8–10 GB cards get Light, and can't choose Best (BACKLOG).
  - A new install gets today's gemma4:12b, not the build the prompts were tuned on. Pinning the models' manifests is in BACKLOG.
  - Light's Assistant takes a question about a topic never discussed as a General one or asks back, so the owner isn't told the topic never came up (BACKLOG).
  - Everything was measured on one 12 GB card and on synthetic calls. Real cards and real calls are open questions (spec §9).

## A long call whose one-pass note is cut off is read in parts (2026-12-05)
- **Context:** setup's smaller profiles run other note models than gemma4:12b, and a wordier model can run past the 4,096-token reply limit (`llm.max_output_tokens`) on a long call. Until now A1's `NoteCutOff` stopped the note (`cut_off`).
- **Evidence:** `tools/bakeoff_notes.py qwen3.5:9b --path single --minutes 30,45` through the managed engine: 30 minutes kept 19 points in 81.2 s with a 3,018-token reply; 45 and 60 minutes were cut off. Read in parts, the hour's 7 parts took about 199 s, and then the combine step (A3, an 8,192-token reply) was cut off too. gemma4:12b's one-pass note for the whole hour is far shorter: 1,163–1,237 tokens on 27 November (A1 v4), 548–1,151 on 5 December.
- **Decision:** when A1's reply is cut off and the call has two parts or more (`split_windows`), the call is read in parts, as when Ollama cuts the prompt: each part's reply is shorter. A one-part call is still `cut_off`.
- **Consequences:** a cut-off note costs its one pass before the parts (about 80 s for qwen3.5:9b at 45 minutes). A combine step that is itself cut off still fails as `cut_off`.

## D19 extended — first-run setup as Evra's first sheet (2026-12-05)
- **Context:** on the first look the owner found the setup page "very plain" and asked for it to be designed well, with animation. It was a narrow column of small text: at the default window size its Set up button sat below the fold, and nothing moved once the PC had been looked at.
- **Decision:** the page uses only the Steno pad's own parts, made bolder.
  - First run gets a rail of its own, holding the way through setup on a rule drawn as it goes.
  - The page's actions sit in a bar at its foot that doesn't scroll.
  - Each setup is measured against this PC with a meter of the graphics memory (or memory) it needs.
  - The steps are rows on the rule, drawn solid as each part arrives.
  - The end is stamped with "Set up on this PC", the model and where it runs.
  - New in DESIGN.md: the Go button (the record button's shape, for a page's one decisive action), the one-line stamp, the stamp press (the page's one authored motion) and four icons. There is no new colour, font, radius or shadow, and all motion waits for prefers-reduced-motion: no-preference.
- **Evidence:** rendered through a stand-in bridge at 1084×681 and 704×441, in light and dark, with reduced motion, in every phase (look, choose, download, check, done, stopped, failed, from Settings). Frontend tests cover the fit, the rail's place and the stamp.
- **Consequences:**
  - A setup option carries what its profile needs (`need_gpu_mb`, `need_ram_mb`) to the window.
  - Under each setup, a line says how quick a note is there. A setup that can't run says what the PC has instead: its graphics memory, no graphics card for AI, or a processor too old.
  - The done page's lead says what the place means for each note, since the stamp now says where.

## A welcome window opens first (2026-12-05)
- **Superseded (2026-12-06)** by "The welcome moves inside the main window": the welcome is now a card in the main window.
- **Context:** the owner asked that a first run begin with their name, in "something like a separate window upfront", as other apps do. Until now first-run setup filled the main window.
- **Decision:**
  - Until setup is done or put off, Evra opens a welcome window instead of the main window: 920 by 620, fixed, without Windows' frame, and centred on the screen. It has its own minimise and close buttons; its cover, its rail's head and a strip along its top drag it.
  - A cover comes first: the app's name across the rule from the three things to do. Get started lifts it over the top, as a steno pad's cover flips; with reduced motion it is simply gone.
  - Then the sheets, tracked down a seven-step rail: the owner's name and the theme, a microphone check, then setup's own pages (look, choose, download, check).
  - The name is optional and stays on this PC: `owner_name` in settings.toml, at most 40 characters, spaces collapsed, no control characters. It is logged only as named or not. The main window's first page greets by it, and Settings has a Your name row.
  - The microphone check opens the chosen microphone and sends the page only its level, 15 times a second, on the recording meters' scale (−60 to 0 dBFS). Nothing is recorded or kept.
    - A recording, Evra closing, or the page leaving stops it.
    - The page makes its calls one after another, so a stop is never overtaken by the check it ends (pywebview runs each call on a thread of its own).
    - The microphone chosen there becomes the rail's.
  - The welcome window's end (Open Evra, or Set up later) opens the main window hidden, shows it once its page has drawn the app (at most 2 s after it loads), then closes the welcome window. The main window opens where the welcome window was. If it can't open, the welcome window stays and says so. Closing the welcome window during the handover closes Evra, so no hidden window keeps it running.
  - Every window is centred before it shows. pywebview asks WinForms to centre a window only after the window exists, which is too late, so Windows had been cascading the main window.
- **Evidence:** the real windows on a fresh data folder at 150%:
  - the welcome window measured 1380×930 (920×620), centred on the screen's work area;
  - the cover, the rail's head and the top strip drag it, and Get started doesn't;
  - Minimize, the name, the microphone (128 levels reached the page in about 10 s), setup's choices and Set up later all worked;
  - the main window opened centred where the welcome window was, with "Sam, press Record when the call starts.";
  - the cover's lift, sampled in the page, was 64% done at 126 ms and 98% at 404 ms;
  - the captures were of Evra's windows only, deleted after.
- **Consequences:**
  - An install that already has its speech models never sees the welcome window (setup's `adopt_existing_install`).
  - The note model doesn't know the name yet: the transcript and the note still say You (BACKLOG).
  - In a quiet room this laptop's microphone measured −96.5 dBFS (the median of 3 s), far under the meter's −60 dBFS floor, so the meter showed nothing, just as it would for a muted microphone. So the check says only that it hasn't heard anything yet, and what to check if the owner is speaking.

## The welcome moves inside the main window (2026-12-06)
- **Context:** the owner asked that the welcome sit inside the app "like the other apps do", with research first. Since 2026-12-05 it had been a window of its own, opened before the main one.
- **Evidence:**
  - Of 27 desktop apps surveyed (general apps, local-AI apps, meeting-notes and voice apps), nearly all set up inside their main window. A window before the main one appears only for a precondition, such as an update or a sign-in, and Ollama's desktop app dropped its separate welcome window for its main one. No platform guide (Windows and Fluent, Apple's HIG, NN/g) recommends a separate window.
  - Of four placements shown to the owner (keep the window, a card over the app, the welcome filling the window, a window that starts small and grows), they chose the card.
  - The real window, on a fresh data folder at 150% (captures of Evra's window only, deleted after). At 1100×720 the card is 920×620, centred in the 1086×683 page, with the focus on Get started. Ctrl+J and Ctrl+, open nothing behind it. The name box came in with the name Windows has, selected, and typing replaced it. The microphone and setup's choices showed in light and dark. On Set up later the scrim faded over 260 ms and the focus went to the greeting. At 720×480 (a 706×443 page) the card is 658×395.
- **Decision:**
  - Evra opens one window, its main one, on first run as after it. Python no longer knows about a welcome: `open_main_window` opens the window, and the bridge's window calls (`open_app`, `page_ready`, `minimize_window`, `close_window`) are gone.
  - While setup is not behind the owner, the page shows the app dimmed and inert, with the welcome over it as a modal card: 920 by 620, or the window less 24px a side. The cover, the name and theme, the microphone check and setup's pages are as they were, without the window's own buttons and drag regions.
  - The card leaves when setup is done (Start using Evra) or put off (Set up later): the scrim fades while the card rises 6px over 260 ms, then the focus goes to the app's greeting. With reduced motion it leaves at once; if the fade's end never comes, a 400 ms timer closes it.
  - The card has no shadow: the scrim dims the app around it, and a 1px rail-edge line draws its edge. It is the Flat Pad Rule's one sanctioned exception (DESIGN.md, Elevation & Depth).
- **Consequences:**
  - The window's size and minimum (1100×720, 720×480) now hold the welcome too. On the smallest window the card is 658×395: its sheets scroll, the meter's gaps close up, and setup's bar takes two rows (BACKLOG).
  - The welcome is checked as any page of the app is, and there is no handover between windows left to go wrong.
  - An install that already has its speech models still never sees the welcome (setup's `adopt_existing_install`).

## The built page's Content Security Policy (2026-12-06)
- **Context:** the window shows transcript lines, typed notes and model text. They go through React, which escapes text, but the page had no policy, and pywebview still started WebView2 with file access from `file://` pages (`ALLOW_FILE_URLS`, on by default). Both were in BACKLOG since M0, for before M3 rendered such text.
- **Decision:**
  - The build adds a policy as a meta right after the charset (`frontend/csp.ts`, a Vite plugin that runs after vite-plugin-singlefile): `default-src 'none'`; `script-src 'unsafe-eval'` plus the hash of the page's one inline script; `style-src 'unsafe-inline'`; `img-src data:`; `font-src data:`; `connect-src 'none'`; `base-uri 'none'`; `form-action 'none'`. The build fails if a script is still loaded from a file.
  - `'unsafe-eval'` stays because pywebview makes every `window.pywebview.api` function with `new Function` (`webview/js/api.js`); without it the page can't reach Python. Evra's own code has no eval. Inline styles stay allowed: the page's styles are one inline sheet, and a style can't run code.
  - `open_main_window` turns `ALLOW_FILE_URLS` off before `webview.start`: the page is one file and reads no other.
  - The dev server's page has no policy (Vite's client needs its own scripts and a socket); only the built page ships.
- **Evidence:** `src/csp.test.ts`; `test_file_urls_are_off_before_the_window_starts`. The built page: one inline script, its hash listed, the meta before it. The real window, on a fresh data folder (2026-12-06): the policy on the `file:` page; the bridge's functions made and a call answered by Python; a `fetch` refused as a `connect-src` violation (to 127.0.0.1:9); the welcome card drawn with no error; both fonts loaded and none failed; WebView2 started without file access.
- **Consequences:** a new script, image, font or connection the page needs has to be added to the policy on purpose. A remote image in a note (a pasted link) never loads, and that is intended. If pywebview stops using `new Function`, drop `'unsafe-eval'`.

## D27 — The app icon: "Evra" in our own brush lettering (2026-12-06)
- **Context:** Evra had no icon of its own: the window and the taskbar showed python.exe's. Three rounds of options were compared outside the repository: a letter E (E1–E6), the whole name in a script (W1–W8), then Brush (W3) against six other brush scripts (B1–B6), each at its real size in the title bar, taskbar, Start and Explorer. The owner chose Brush in the C1 Forest colours: "the brush is actually good, we can go with that".
- **Decision:**
  - **The lettering is ours,** redrawn from the Yellowtail font (Astigmatic, Apache-2.0), because the font is common (#230 of 1,961 Google Fonts families by use). The E's tail runs on into the v (the font ends it in a ball and gives the v its own flick); the E's middle stroke is 3.5% of an em longer, so the E reads as an E when small; the r and the a sit 2% of an em closer to the v, which evens the gaps.
  - **The icon** (`src/evra/ui/app.ico`, 14 sizes from 16 to 256 px) is the lettering in pad paper on a forest tile (#4a9a70 to #2e6b4b). Below 64 px it is the E alone on a plate aligned to whole pixels; from 64 px up, the whole name. The board showed the switch at 48, but Windows draws the taskbar button from the window's large icon, which is 48 px at 150% scaling, and a big E reads better there than a small word.
  - **The window** hands it to pywebview (`webview.start(icon=…)`: 6.2.1's docs say GTK and Qt only, but its WinForms window loads it) and gives the process its own taskbar ID (`APP_USER_MODEL_ID` in `constants.py`), so Windows doesn't group the window under python.exe.
  - **The font's licence** is listed in `THIRD_PARTY_LICENSES.md` under a new Artwork section, read from `tools/artwork.yaml`.
- **Consequences:**
  - In the real window at 150% scaling, the title bar shows the 24 px E and the window's large icon (taskbar, Alt+Tab) is the 48 px E. .NET Framework's `System.Drawing.Icon` loads the 16, 24, 32 and 48 px frames exactly; the 256 px frame is a PNG, which Explorer reads and System.Drawing skips.
  - The rail's wordmark is unchanged (Sofia Sans Extra Condensed, D19). Setting it in the brush lettering would be its own decision.
  - An installer's Start menu shortcut must carry the same taskbar ID and icon (BACKLOG, Platforms and distribution).

## D28 — The rail's wordmark in the icon's brush lettering (2026-12-06)
- **Context:** D27 left the rail's wordmark in Sofia Sans Extra Condensed and made the brush lettering there its own decision. The owner saw the top of the rail both ways (R1, the brush lettering; R2, as it was) in light and dark at 150% scaling, drawn from the built interface with its test data under the real title bar, and chose R1: "r1 is good".
- **Decision:**
  - **The wordmark is drawn, not set:** the icon's lettering as one SVG path (`frontend/src/components/Wordmark.tsx`), 35px tall (the E stands 34px), in the text colour, so it follows the theme. Its left edge is the ink's, in line with the claim.
  - **It is read out as the app's name,** which still comes from the bridge's `app_info`, so the name lives only in `constants.py`.
  - **The claim sits 9px below it** (6px before), so the claim and everything under it move down 8px, on whole pixels.
- **Consequences:**
  - Like the icon, the wordmark is a drawing of the name: renaming the app means redrawing both.
  - `tools/artwork.yaml` lists both files that carry the Yellowtail outlines, the register's attribution names both, and a test checks that every listed file exists.
  - DESIGN.md: the wordmark leaves the type tokens, since no face sets it, and gets its own entry under Components.

## General may read the web when the owner turns it on (2026-12-09)
- **Context:** the owner wants General to work like their own ChatGPT: fresh and checkable facts, for anyone who installs Evra, on whichever model the PC runs. C11a (2026-12-01) said nothing leaves the PC from the Assistant, and spec section 8's step 4 kept web search out (S18). On 2026-12-08 the owner chose W2: off until switched on, no keys, and "the best result we can give".
- **Evidence:**
  - Spike `spikes/general_plan.py` (20 questions, search or not): gemma4:12b 20/20, qwen3.5:9b 19/20, llama3.1:8b 19/20, under 1 s a plan. Ollama's `format` constrains decoding, so any model returns a valid plan.
  - Spike `spikes/keyless_sources.py` (2026-12-08): Wikipedia 0.5-0.9 s a call, Open-Meteo 0.6-0.8 s, Frankfurter 1.1 s, Current events 0.5 s a day. `lxml` loads under Smart App Control.
  - Rejected for lack of a keyless, allowed general engine: DuckDuckGo's `/html` is disallowed in its robots.txt, and the `ddgs` library's compiled part (`primp`) is blocked by Smart App Control; Bing's search API closed 2025-08-11; Google's Programmable Search takes no new customers; GDELT's news API answered only 429. Rejected as the design: the model's own tool calls (they vary by model and template, and small models misuse them) and always searching (slower, and it sends words out for nothing).
  - Bake-off `tools/bakeoff_web.py`, 24 questions (16 need a source across the five tools, 8 need none), target on gemma4:12b: at least 22/24 right plans, first word within 6 s of Send with web, every `[n]` pointing at a listed source. Results (2026-12-11): gemma4:12b 24/24 plans, median 3.7 s to the first word, 15/16 answers fully cited (the miss cited nothing; none named a missing source); qwen3.5:9b 22/24, 2.8 s, 14/16; llama3.1:8b 21/24, 2.8 s, 16/17. Target met on gemma4:12b; the smaller models over-plan a pasted link.
- **Decision:**
  - **Web answers** is a Settings switch, off by default. While off, nothing touches the network. My meetings never calls the web, and a meeting's words never go into a web request.
  - **Evra plans, then answers (A22, A23):** one `chat_json` call says which lookups the question needs; Evra runs them; the answer is streamed from numbered sources with `[n]` after each fact. A pasted link is kept only if the owner typed it; a currency pair only if both codes are three letters.
  - **Sources, all keyless:** Wikipedia (MediaWiki API, with a descriptive User-Agent, as its guidance asks), Wikipedia's Current events pages for the last 7 days, Open-Meteo for weather (geocoding and forecast; its free tier is for non-commercial use and CC BY 4.0, so the answer shows "Weather data by Open-Meteo.com"), Frankfurter for exchange rates (ECB reference rates), and links the owner pastes (public addresses only; every redirect re-checked).
  - **Limits:** 10 s a request, 3 at once, 20 s for the whole lookup, 2 MB a page (a longer page is read up to 2 MB, not refused), 6,000 tokens of sources.
  - **C11a now applies to My meetings only.**
- **Consequences:**
  - Open-Meteo's free tier is for non-commercial use; commercial use needs its paid plan or another weather source. (BACKLOG).
  - Stock, crypto and product prices and live sports scores have no keyless allowed source; the answer says so (BACKLOG).
  - `query`, `url`, `place` and `source` join the redacted log keys. Logs hold tool names, counts, seconds and error codes only.
  - The README's privacy section lists what leaves the PC when the switch is on, including that each site sees the PC's IP address and Evra's name, version and project web address (User-Agent), as with any web request.
  - A keyed engine such as Brave can come later without changing the plan's shape (BACKLOG).

## Parakeet's pinned checksums follow sherpa-onnx's re-upload (2026-12-12)
- **Context:** first-run setup on a fresh data folder stopped at Speech models with "A downloaded file didn't match its checksum", every time. sherpa-onnx re-uploaded `sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2` under the same `asr-models` release tag on 2026-11-07, after Evra pinned its files. The new archive's encoder, decoder and joiner differ; `tokens.txt` is the same.
- **Evidence:** the archive downloaded on 2026-12-12 matches the SHA-256 GitHub publishes for the asset (`1495e91b…14b0f9`, 487,211,443 bytes). Its README names the same base model (nvidia/parakeet-tdt-0.6b-v3) and licence (CC-BY-4.0). Evra's own `ParakeetEngine` loads the new files and transcribes the archive's English sample word for word (`spikes/parakeet-reupload/`). `ensure_model` then downloaded and verified it in 63 s.
- **Decision:** `src/evra/models.yaml` pins the new SHA-256 of the encoder, decoder and joiner. The source, licence and attribution are unchanged.
- **Consequences:**
  - Installs that already verified the old files keep them: `is_ready` checks the marker, not the hashes, so nothing re-downloads.
  - A release tag can be overwritten, so this can happen again; moving the speech models to a source that cannot change under us is in BACKLOG.

## Documents: libraries and the file dialog (2026-12-13)
- **Context:** Phase 2 lets the owner add documents (PDF, Word, PowerPoint, text) to My meetings. Reading them needs a PDF and a Word reader; adding them needs a file picker.
- **Decision:**
  - **Libraries:** `pypdf` 7.3.1 (BSD-3-Clause) and `python-docx` 1.2.0 (MIT). Both are pure Python; python-docx's only extras are `lxml` (already installed) and `typing-extensions`, so no new compiled package. The licence gate passes (254 components, 0 problems) and the register lists both. Smart App Control check: `import pypdf, docx` loads.
  - **Open dialog (pywebview, read from the installed source):** `window.create_file_dialog(webview.FileDialog.OPEN, allow_multiple=True, file_types=("Documents (*.pdf;*.docx;*.pptx;*.txt;*.md)",))`. It returns a tuple of full paths, or `None` if cancelled. A filter must match `Description (*.ext;*.ext)`, with word characters and spaces only in the description, or pywebview raises `ValueError`.
  - **Drag and drop:** on the EdgeChromium backend a dropped file does get a full path (`pywebviewFullPath`), but only after Python registers a DOM handler: `window.dom.document.events.drop += DOMEventHandler(fn, prevent_default=True, stop_propagation=True)`. Without a registered listener the WebView2 "FilesDropped" message is ignored. The handler runs on its own thread and reads `event["dataTransfer"]["files"][i]["pywebviewFullPath"]`; paths are matched to files by name, so two dropped files with one name can mix up. **Drop not used in this step:** it needs that Python-side registration after the page loads and the name matching is fragile; the picker is the way to add documents.
- **Consequences:**
  - `name`, `heading` and `passage` join the redacted log keys. The one existing log call that passed `name=` (the bridge's dropped-event debug line) now passes `event_name=`.

## Documents: search and floor measured (2026-12-25)
- **Context:** a passage joins the evidence only above a relevance floor (spec §6, §8 item 4). The floor was a provisional 0.45, to be set from a bake-off on made-up documents: a contract PDF, a slide deck with notes, a Word specification and a Markdown handbook, with 25 questions a document answers, 10 about the meeting fixture's meetings (c01 to c07 also expect a document passage, c08 to c10 the meetings alone) and 5 that nothing answers (near misses: close to the documents' topics). Tool: `tools/bakeoff_documents.py`.
- **Evidence, retrieval** (`qwen3-embedding:0.6b`):
  - At 0.45 the right passage was among those kept for 25 of 25 questions, and only 1 of the 5 unanswerable questions got no passage.
  - No floor separates the near misses from the answers. Four of the five have nearest passages scoring 0.55 to 0.71, inside the range of the right passages (0.53 to 0.83); the fifth, at 0.42, is the one the floor drops. No floor gives both 22 of 25 found and 4 of 5 empty: 0.70 gives 4 of 5 empty but only 11 of 25 found.
  - 1,600 and 1,000 characters a passage gave identical results. This says nothing about the size: every made-up page, slide and section is under 1,000 characters, so both cut the same 45 passages.
- **Evidence, answers** (gemma4:12b, floor 0.45, one run, judged by hand):
  - 23 of 25 answered questions cite the right passage (target 22). Missed: d09 (the grounded check dropped the point, so the answer is unchecked) and d10 (the plan took it as a General question, so no document was searched).
  - 4 of the 5 unanswerable questions cite no document (target 4): x01, x03 and x04 say not found, and x05 was taken as General. **x02 is a confident wrong answer:** asked a price from the slide deck that the deck doesn't give, it answered with the contract's host fees and cited the contract. The points say what they cite, so the names-and-numbers check passes them; they answer a different question.
  - **Questions needing a meeting and a document together did poorly.** Five ask for a fact from each (c02 to c05, c07), and only c03 and c07 cite both. c02 is unchecked, with both points dropped. c04 gives the agreement's credit and not the outage's length. c05 gives the handbook's time and not who is writing the runbook. Likely cause: the grounded check, since c02, c04 and c05 are the three with dropped points (2, 1 and 1); the dropped text wasn't saved, so this is not confirmed. c01 and c06 ask only for a document fact about something discussed in a meeting, and both cite it.
  - **Re-run after the "(d:1)" fix (2026-12-28, gemma4:12b):** the same 35 answered, 2 unchecked, 3 not found; c07's point no longer carries "(d:1)"; the dropped counts are unchanged (c02 2, c04 1, c05 1, d09 1) and x02 is still a confident wrong answer. So the label was not what dropped the meeting halves; the cause is still open.
  - States over the 40 questions: 35 answered, 2 unchecked, 3 not found.
  - First word: median 3.95 s without documents, 8.22 s with them (worst 12.2 s and 16.8 s).
  - Reading the 12-page PDF: about 88,000 pages a minute for the text alone, 1,946 with embedding.
- **Decision:** `PASSAGE_MIN_COSINE` stays 0.45 and passages stay about 1,600 characters. The floor only drops unrelated passages: similarity can't tell a near miss from an answer. Keeping an unanswerable question empty is the answer step's job (the model saying it isn't there, and the grounded check). Nothing else was tuned on the test questions.
- **Consequences:**
  - A near-miss question is given passages that don't answer it, and only the answer step protects the owner. x02 shows that it can fail (BACKLOG).
  - The plan doesn't know which documents exist, so a question about something named only in a document can be taken as General (d10, x05; BACKLOG).
  - The numbers come from one run on short made-up documents. Passage size, and the floor on long real documents, are unmeasured.

## Documents: `chunk.vector` instead of `chunk_vec` (2026-12-25)
- **Context:** BUILD.md §8.2 planned a `chunk_vec` table, which meant a `sqlite-vec` index.
- **Evidence:** `sqlite-vec` is a loadable DLL that Smart App Control may block, it is pre-1.0, and it isn't needed below about 100,000 passages. 20,000 passages are about 80 MB of float32 at 1,024 dimensions, which numpy searches in milliseconds (spec §3).
- **Decision:** migration 0007 gives `chunk` a nullable `vector` column (float32, little-endian, unit length) and its `embed_model`. `DocumentIndex` loads the current model's vectors into one normalised matrix on the first search, keeps it until the passages change, and ranks by dot product. Words are searched by SQLite's own FTS5 (`chunk_fts`), and the two rankings are fused. `chunk` has an explicit integer key `n` for FTS5 to point at, because `VACUUM` may renumber an implicit rowid.
- **Consequences:** no new compiled package. A passage with no vector, or with another model's, is judged by words alone until it is embedded again. Memory grows with the number of passages; an index comes back into question near 100,000.

## Documents: Ctrl D, limits and what a citation stores (2026-12-25)
- **Decision:**
  - The Documents page is in the rail, with Ctrl D.
  - Limits: 50 MB a file, 2,000 pages (PDF) or slides (PowerPoint) a file, 200 documents. Five types: PDF, Word (.docx), PowerPoint (.pptx), Markdown and text.
  - A point stored in an answer's `answer_json` gains `passages`, each `{document_id, chunk_id, name, ext, page, heading, part}`. `ext` says whether `page` is a page or a slide. `part` is the passage's position among those with the same page and heading, for a file with neither a page nor a heading ("Part n"). The passage's text is not stored there: the view reads it from `chunk` while it exists, and marks the passage removed once it doesn't.
- **Consequences:** an old answer keeps its words and the name of what it cited after a document is removed, but not the passage. The name and heading stay in the local database and are never logged.

## Documents: security limits (2026-12-25)
- **Context:** a document usually comes from someone else. A Word or PowerPoint file is a zip that can unpack far past its size, and a copy of a downloaded file can lose the mark that makes Word and Acrobat open it in Protected View.
- **Decision:**
  - Word and PowerPoint files are unpacked and counted before they are read: at most 100 MB a part and 200 MB in all, counted from the bytes that really come out, not from the sizes the file declares.
  - A part whose real size differs from its declared size (a forged size) is refused as damaged.
  - Only stored or deflate compression is accepted. bzip2 and lzma parts can't be read in capped pieces, so they are refused before anything is unpacked.
  - Evra's copy keeps the file's downloaded-from-the-internet mark (NTFS `Zone.Identifier`), read through the long-path form. If the mark exists but can't be read or copied, the copy gets the Internet-zone mark. If no mark can be written at all, the file is still added and the log says `document_mark_lost` with its id.
  - Drag and drop is left out (DECISIONS 2026-12-13, "Documents: libraries and the file dialog").
- **Consequences:** an unusual but honest Office file over the caps, or compressed another way, shows as damaged. On a drive that can't hold the mark, Open may show a downloaded file without Protected View.

## Documents: Remove, stuck reads and copies left behind (2026-12-28)
- **Context:** the final review found that Remove waited with no limit for the reader to let go of a document, holding the lock Add needs, while one engine call can take 600 s and one bad PDF page has no limit at all. A document left Reading was queued again at every start, so a file that never finishes (or crashes Evra) came back forever, and a copy Windows would not delete at Remove stayed in `.data/documents` for good.
- **Decision:**
  - Remove waits at most `CANCEL_WAIT_S` (5 s) for the reader, outside the service lock, then deletes anyway (`document_remove_did_not_wait`). This is safe because every write the reader could still make finds no row: passages hit the foreign key, the other writes are UPDATEs by id, and `_fail` looks for the row first. Tests pin each of them.
  - A start that finds a document left Reading puts it back to Waiting with `reason = 'interrupted'` (no schema change; the reader keeps the mark while it reads, a finished read clears it). The second start that finds it so fails it as `damaged` (`documents_recovered` logs both counts). A read that lets go because Evra is closing goes back to Waiting as it was, so closing mid-read never counts as an interruption; only a read that never lets go (a hang, a crash) does.
  - When a cancelled read lets go of a document removed meanwhile, its copy is deleted then. Each start also deletes files in `.data/documents` that have no document, but only names Evra gives its copies (`<32-hex id>.<ext>` and `<32-hex>.part`); anything else is left alone, and the log carries a count only.
- **Consequences:** a document that hung or crashed the reader twice shows "Couldn't read" and the owner can remove it. A file that is honestly huge but closed twice mid-read is unaffected. A copy open in another program at Remove can stay until the next start.

## sherpa-onnx 2.0.4: the speech engine without GPL code (2026-12-29)
- **Context:** sherpa-onnx 1.13.8's wheel says Apache-2.0, but `_sherpa_onnx.cp312-win_amd64.pyd` and `sherpa-onnx-c-api.dll` have espeak-ng linked in, which is GPL-3.0. D11 allows no GPL. Evra never calls that code (it speaks text; Evra only listens), but it ships in the package. The licence gate read package labels only, so it passed.
- **Evidence:**
  - Upstream removed espeak-ng and piper-phonemize in 2.0.0 (k2-fsa/sherpa-onnx PR 4055). The five libraries linked instead are Apache-2.0 (kaldifst, kaldi-native-io, kaldi-hmm-gmm), BSD-3-Clause (kissfft) and MIT (utf8proc).
  - espeak-ng's own symbols and messages are in 1.13.8's two binaries and in none of 2.0.4's. The word "espeak" alone proves nothing: 2.0.4 still has it in deprecation messages, and "Offlin**eSpeak**erDiarization" contains it.
  - Smart App Control loads 2.0.4.
  - Evra calls both versions the same way; no code changed. The words are not always the same: 2.0.0 also changed how sound is prepared for NeMo models such as Parakeet, to match how they were trained (PR 3999). Both versions, on the same two hours of read English with known transcripts (Mini LibriSpeech dev-clean-2, CC BY 4.0, 20,138 words, used for testing only and not in the repo):

    | | 1.13.8 | 2.0.4 |
    | --- | --- | --- |
    | Word errors through Evra's own speech cutting, 0.7 s pauses | 3.51% | 3.58% |
    | The same with no pauses | 3.81% | 3.64% |
    | Whole clips with noise at 10 dB (273 clips) | 6.04% | 5.98% |
    | Quiet speech, -45 dBFS (121 clips) | 2.7% | 2.5% |
    | Very quiet speech, -55 dBFS | 3.2% | 2.6% |
    | Pieces of speech that came back with no words, of 3,042 | 9 | 15 |

  - The first two differences are inside the noise (95% ranges -0.11 to +0.29 and -0.49 to +0.05 points). The pieces with no words are a weakness of both versions, mostly in short pieces, and 8 of the 15 come from one of the readers. On whole clips cut tight at the first word, 2.0.4 lost 9 of 1,089 and 1.13.8 lost 3; with 0.3 s of silence in front, both read all ten of them.
  - Four sample sentences (English, German, Spanish, French) in 44 variations each, 2,860 words: 77 word errors on 1.13.8, 93 on 2.0.4. English had none on either; most were Spanish accents. Too few sentences to say more about those languages.
  - Finding speech gave the same pieces, but for one end 22 ms later in one of 76 long channels.
  - Seconds, 1.13.8 → 2.0.4, medians of 15 runs (3 for loading) with nothing else running: load 1.46 → 1.46; English sample 0.117 → 0.117; German 0.092 → 0.092; Spanish 0.150 → 0.150; French 0.143 → 0.145; finding speech in the 52.4 s channel 0.207 → 0.210.
- **Decision:** `sherpa-onnx` and `sherpa-onnx-core` are pinned together at 2.0.4, and a test keeps them from going below 2. The licence gate now also searches every `.dll`, `.pyd` and `.so` the installed Python packages list for libraries marked in `tools/license_policy.yaml` (`native_markers`; espeak-ng is the first). It fails on a hit, and when it finds no native file at all.
- **Consequences:**
  - The scan finds only libraries it has markers for. It is a guard against this mistake coming back, not a proof that every binary is clean.
  - A piece of speech can still come back with no words, now slightly more often, and nothing tells the owner (BACKLOG).
  - Installs already on 1.13.8 change with the next `uv sync`. The speech models are the same files.
  - Speaking (Phase 3) can use sherpa-onnx's voices without bringing espeak-ng back. Some of them read English from word lists on 2.x and skip words the list lacks (upstream issue 4139), which matters when a voice is chosen.

## Answers from a meeting and a document together (2026-12-29)

- **Context:** answers using a meeting and a document lost points (c02 2, c04 1, c05 1, d09 1), d10 and x05 went to General, and x02 was a confident wrong answer. The bake-off now saves every dropped point with its reason:
  - c02, d09: the point names the document ("The Tallyfern team plan is ..."), but the check compared names with the passage's words only (`name_not_cited`).
  - c04, c05: the whole question matched no note well enough, so only passages were sent, and the model wrote that the documents don't say the other half (`unsupported`).
- **Decision** (spec `docs/superpowers/specs/2026-12-29-documents-answers-design.md`):
  - The check sees a passage's document name and heading apart from its words. They can back a name. Digits in them back nothing, and a spelled-out number only inside a repeated run of title words. Letting them back digits was tried three times, and each time a false number got through.
  - When a question with passages finds no note, each half is looked up by itself and the best-scoring one is used, then once more without the meetings the plan guessed. A meeting the owner picked is never widened.
  - The planner gets the Ready documents' names (prompt A26, at most 600 tokens). With no document Ready the prompt is the same as before.
  - Prompt A25 says to answer about exactly what was asked, and to write no point that only says something is missing.
- **Measured** (gemma4:12b, one run each, made-up documents and meetings):

  | | Before | After |
  | --- | --- | --- |
  | 40 questions: answered / unchecked / not found | 35 / 2 / 3 | 36 / 0 / 4 |
  | Points dropped | 5 | 0 |
  | Median and worst seconds | 7.48 and 14.58 | 5.95 and 9.80 |
  | 24 held-out questions right | 11 | 16 |
  | Of those, a fact from a meeting and one from a document (10) | 2 | 6 |
  | A document alone (6) | 5 | 6 |
  | A meeting alone (4) | 2 | 2 |
  | Answered nowhere (4) | 2 | 2 |
  | Points dropped in the held-out 24 | 4 | 0 |

  - The held-out questions were written by someone who saw no result, run once on the final code, then on the code before the fix. Nothing was tuned on them. Right means every fact asked for is there and nothing off the question.
  - The planner's 50 cases: the right kind 45 of 50 with and without documents, General 8 of 8. Asking back is under its target of 6 of 8 in both (4 without, 5 with). That run lists the names alphabetically; the app sends the newest first.
  - d10 is answered. x05, which no document answers, went to General in all ten runs, whatever the order of the names. x02 was "not found" in all ten.
  - A 60-minute call with the embedder on: 6 of 13 facts reach the model with no documents, with the old line budget and with the new one, so the new budget loses nothing.
- **Consequences:**
  - One held-out question got worse: h03 (was the outage shorter than the allowed maintenance?) gave the document's half before and now says not found. h07 finds neither half in both. h05 fills the meeting half with a point from another meeting, in both. h09 says single sign-on is on the smallest plan and no longer that it is on every plan.
  - A question answered nowhere can still get a true but beside-the-point fact with its source (h21, h22), as before.
  - A true point naming "Q3 roadmap" or "ISO 27001" from a file name is dropped, as before. A passage that contradicts its own heading can still be misread.

## D18 changed: Solo becomes Talk, inside the Assistant (2026-12-29)
- **Context:** D18 made Solo a mode of its own, a voice conversation always saved as a note. Three designs were offered: a Solo page, a mic and speaker button on the Assistant, and a page that can be talked over. The owner replaced all three.
- **Evidence** (this PC, gemma4:12b generating, one run):
  - From text to first sound: Pocket 0.59 s median, 0.83 s worst; Kokoro 1.35 s and 3.24 s.
  - Pocket dropped no words but misreads decimals and times written in digits. Kokoro silently skips words its list lacks, among them "makes", "wants", "that's", "decisions" and all digits.
- **Decision (the owner's):**
  - A Talk button in the Assistant opens a voice view in the same chat, so typing and talking are one conversation. Talk follows the General / My meetings switch, and a setting says which one it starts in (General by default).
  - Hands-free, with the microphone ignored while Evra speaks for now, and a key or button to cut it off. The view shows listening, thinking or speaking. The microphone is never on unless the owner started it.
  - Talk has instructions of its own: a thinking partner with short spoken replies that asks and pushes back.
  - The note is optional. Evra's suggestions never become the owner's decisions or promises unless they agreed.
  - The voice is chosen in Settings, each with a play button. Pocket is the engine, with four CC0 voices the owner heard and kept, switched in Settings; Kokoro is an optional download to try.
- **Consequences:**
  - `solo` stays the mode of the note a talk leaves; it is not a choice at Record.
  - Kokoro was not on BUILD.md's Appendix V list. It is Apache-2.0, but its word list still has to pass the licence gate, and the `espeak-ng-data` in its archive must never be unpacked or shipped.
  - Talking over Evra needs echo cancellation and stays in BACKLOG.
  - How it is built: `docs/superpowers/specs/2026-12-29-talk-design.md`, approved 2026-12-29.

## Tasks said in a chat are saved, and reminded of (2026-12-29)
- **Context:** the owner wants Evra to understand, in a chat or a talk, when something is a promise or a task being given, and to send a reminder when it has a time. The Assistant's design (S12, S23) had a reminder only on request, behind a card to confirm, and only while Evra runs.
- **Decision (the owner's):** tasks and promises are understood from what is said, typed or spoken, and one with a time gets a reminder from the app. Talk uses Web answers when that setting is on.
- **How, approved 2026-12-29** (`docs/superpowers/specs/2026-12-29-chat-tasks-design.md`):
  - A clear task is saved at once with Undo instead of waiting for a card. This changes "Actions are typed, proposed and confirmed" for this one action.
  - Dates and times are worked out by code from the owner's own words, never by the model, and an unreadable one is asked about.
  - Evra stays in the tray while a reminder waits.
- **Consequences:** My meetings still never uses the web. Evra writes the web search itself from the conversation, in a talk and in typed chats, and may try once more with a new one (the owner's request). It never sees My meetings answers, and code drops a search holding a name or number found only in them.

## Evra's voice: how it is made and played (2026-12-29)
- **Context:** part 1 of Talk. Pocket (sherpa-onnx 2.0.4) and four CC0 voices are chosen; this is how they are used.
- **Evidence:**
  - "OK" ran on for 12-20 s in 5 of 16 takes. The engine notes the step where speech ends and stops only if that step is greater than 0, so an end found at step 0 is never seen and it runs to its limit of 500 frames (40 s). With a cap, 0 of 100 short takes passed 1.6 s.
  - Re-listing sound devices (done when the mic list is read and when a recording starts) closes every open sound stream in the process. A thread blocked writing to one can hang or crash.
- **Decision:**
  - Every take has a length cap worked out from its text (never above the engine's 500 frames). A take that reaches it is made again, at most twice more.
  - Evra says "okay" for "OK": 1 of 32 takes still reaches the cap, against 4.
  - Sound goes out through a callback stream, not blocking writes. The voice service goes quiet, for at most 2 s, before anything re-lists devices or opens the microphone, and refuses to play while a recording or the mic check runs. If it can't go quiet, the mic list isn't re-read; a recording is never refused because of a voice.
  - The voices sit in a section of their own in `models.yaml` (`speech_output:`), since first-run setup downloads everything under `models:`.
- **Consequences:**
  - A short reply that has to be made again takes up to about 1.6 s. Talk must send the voice a sentence at a time: a list of one-word sentences ran on for 7 s.
  - A sentence being made can't be abandoned; what it makes is dropped.
  - If a later sherpa-onnx fixes the end at step 0, the cap can stay: it costs nothing.

## Two summaries of a chat (2026-12-30)
- **Context:** a chat kept one summary of its folded turns, with one position it ran to, for every way of answering. My meetings, typed General and the talk each read different turns of the same chat.
- **What went wrong:** a fold for a My meetings answer moved the position past the General and spoken turns between, which were then in no summary and in no turns: the partner forgot them (seen with one spoken turn, one skipped and eight long My meetings turns). The other way round, a General fold put General and spoken answers into the summary My meetings plans its search from, though they are not evidence.
- **Decision:** two summaries, each with its own position. `meetings` takes only My meetings' own answers and only My meetings reads it. `whole` takes the whole conversation and is read by typed General, `/general` and the talk. A fold of `whole` takes the owner's words of a skipped, failed or stopped answer too, whichever of its readers folds. "Continue in a new chat" carries each on its own. Migration 0008 copies the old summary to both. The old columns stay, unused (changed the same day; at first 0008 dropped them): an older version reads them for every chat, so without them it could not list the chats. A backup file instead would have kept what the owner deletes later.
- **Why not one each for General and the talk:** they read the same chat, and a long typed chat would be folded again from the start when a talk begins.
- **Consequences:** a mixed chat can be folded twice, once for each. A summary made before 0008 may hold both kinds of answers, and My meetings reads it until its next fold rewrites it.

## A summary far behind is caught up in steps, after the answer (2026-12-30)
- **Context:** `whole` is folded only when General or a talk reads it, so a long My meetings chat leaves it far behind. The first General question then folded everything in one prompt; past the context Ollama refused it, nothing was kept, and every try failed the same way (reproduced: 100 answers of 1,350 characters).
- **Decision:** one fold takes in at most 8,000 tokens of turns, and each step is kept. A summary one step can bring up to date is folded before the answer, as before. One further behind is not waited for: the answer reads the summary there is and the newest turns that fit 6,000 tokens, and the steps run after it. A question, a recording or a delete ends the step under way; a note waits for that step only. A later reply carries on from the last step kept.
- **"Continue in a new chat"** carries each summary with the newest turns that fit, 5,000 tokens in all. Folding first would lose less, but the owner would wait for many model calls; the older chat stays as it was.
- **Consequences:** the first General answer after a long backlog does not see the turns between the summary and the newest ones. A fold that ends below what is already kept changes nothing (`Chats.fold` says so). Only the newest turns reach any prompt, dropped 3,000 tokens at a time so that Ollama can reuse what it has read.

## A plain question in a talk gets a note to answer it and stop (2026-12-30)
- **Context:** A27 says to answer a plain request and stop, but Gemma 4 12B still ended 5 of 6, then 5 of 8, plain requests with a question. Rewording A27 did not help on fresh turns (4 of 8).
- **Evidence:** a note right after the owner's words did: 18 of 19 replies ended as wanted, and 4 of 4 turns of thinking aloud still got their question. That trial used a simpler rule for when to add it; the built rule was then measured on 20 fresh turns: 20 ended as wanted (12 plain, 6 weak reasons, 2 thinking aloud).
- **Decision:** `asks_for_an_answer` (rules, no model call) tells a plain request from thinking aloud, and `reply` adds the note only then. When unsure there is no note, so the partner may still ask.
- **Consequences:** the rule reads English word order only. The note is in the last message alone, so Ollama still reuses all before it.

## Talk in General: how a conversation runs (2026-12-30)
- **Context:** part 2 of Talk, on the design approved on 2026-12-29. These are the choices the design left open, or that building it changed.
- **Decision:**
  - One thread owns a talk's state; the microphone, the recogniser, the model, the voice, the window and the clock only send it numbered events, and an event of something dropped is ignored. The rules are plain code without threads (`talk/conversation.py`).
  - PortAudio takes no lock of its own, so Evra has one for opening, closing and listing devices (`audio/devices_lock.py`). A recording waits at most 5 s for a device that is busy, then says so.
  - A recording ends a talk before anything else, and lists devices again only once the talk's microphone and voice say they are closed.
  - A turn ends 0.7 s after the last word, or 1.6 s when the words sound unfinished. A mistake here costs a second, not a sentence: speech before Evra's first sound joins the question.
  - The microphone is ignored while Evra speaks, and for 0.3 s after.
  - The clock goes in the last message, not the system message. Measured with gemma4:12b at 40 turns: 0.27 s to the first text, against 2.64 s when a new minute changed the start of the prompt. The chat is read into the model as a talk opens, since an unread one of 40 turns costs 2.4 to 2.8 s.
  - A talk never moves the chat's General / My meetings switch: its turns are General ones, and the box is afterwards as the owner left it. A chat that a talk itself makes is a General chat, so there the switch does stand on General afterwards.
  - The AI model loads on a thread of its own as a talk starts, and the chat is read ahead after that. Before, the only warm-up was a background call that the first turn cancelled, so its load could start twice. Measured with the model unloaded and 2 s of speech, twice each: first text after 2.2 s with the load kept, 4.1 s with it cancelled.
  - A recogniser that can't be loaded within 60 s ends the talk and says so. Words said while it loads wait, and are answered.
  - The strip shows only what Python last said of a talk and what the owner asked of that talk. A talk still running is shown on every page.
- **Consequences:**
  - A sentence still being spoken when End talk or Record is pressed is dropped.
  - Other voices nearby, or a radio, join the question and hold the answer back until the talk is ended.
  - Evra may state a wrong fact aloud. Web answers in a talk come with part 3.

## The speech model comes from a fixed commit, with the encoder that misses fewer words (2027-01-02)
- **Context:** every fresh setup stopped at Speech models again. sherpa-onnx overwrote the Parakeet archive in its `asr-models` release a second time, on 2026-12-25, so its encoder no longer matched our SHA-256 (the first time: 2026-12-12 above). Separately, the pinned November encoder gave no text at all for some short, clear sentences, which a talk would take for silence.
- **Decision:** the files come from the same publisher's Hugging Face repository at commit `1b9656b6` (2026-12-24), one by one, each still checked against its SHA-256. A commit can't be overwritten. The decoder, joiner and tokens are the ones pinned before; the encoder is the December one, which keeps 29 convolutions in float32 (sherpa-onnx PR 4510). Licence and base model are unchanged (CC-BY-4.0, nvidia/parakeet-tdt-0.6b-v3); the licence gate passes.
- **Evidence:** 40 made-up sentences in Evra's four voices, two paddings each, 320 clips, through `ParakeetEngine` on this laptop: no text for 16 clips with the November encoder and 2 with the December one; words wrong by voice 7.0/22.0/5.5/1.9 % against 5.8/8.9/5.0/3.6 %; 93 against 69 ms a clip. Upstream's own test on 4 h 53 min of real calls: 2,208 dropped words against 930.
- **Consequences:**
  - A model whose address ends in "/" is a folder: `ensure_model` fetches only the files that are missing or wrong.
  - Installs that already have the speech model keep the November encoder, since `is_ready` checks the marker and not the hashes (BACKLOG).

## Web searches are written from the conversation, and tried twice at most (2027-01-02)
- **Context:** part 3 of Talk, design of 2026-12-29 §6.2. A22 saw only the last message, so a follow-up was searched for without its subject, or not at all. A talk had no web.
- **Decision:**
  - One `Lookup` (`assistant/lookup.py`) serves typed and spoken answers. A22 reads the newest 1,500 tokens of the conversation, writes the question out in full first, and makes the searches from that. The same model does it, in a call of its own.
  - The model asks for a search by answering with `[web]` alone: a talk's first reply to have one at all, and the writer of any answer for a second. Two searches at most, within one limit of 20 s. New sources go after the first ones in the same message, so Ollama reuses what it has read.
  - **A meeting's words stay on the PC.** A22 never gets a My meetings answer or a summary. Code then drops any search that holds a word with a capital or a digit from this chat's My meetings answers or their summary, unless the owner said or typed it, a source held it, or it is today's date. Accents and the ways to group one number (41,500 and 41500) make no difference: two numbers that share four digits in a row count as one. A question worded by a button does not count as the owner's words, also when it is asked again or in General. A continued chat inherits the list of such words (`conversation_summary`, kind `private`; no migration). Evra says that it held back.
  - In a talk Evra says "Let me look that up.", and the strip reads "Searching the web" until the answer goes on. It is one reply, so Esc, Record and End work as before. Sources and searches are shown in the chat only.
- **Evidence** (gemma4:12b, real sources, 2027-01-02):
  - 24 follow-ups (`tools/bakeoff_web.py --follow-ups`): the subject was in the search for 23, against 0 before. Read by hand, 20 answers were right, against 13 with no lookup, which is what A22 had given them. 24 standalone questions: 24, 24 and 23 plans right in three runs, against 24.
  - 20 spoken turns (`--talk`): in three runs of the final wording 9, 10 and 10 of the 10 that need the web were looked up, and none of the 10 others. First word of the answer after 5.0 to 5.6 s median, 9.4 to 9.9 s worst. Eight turns in one chat, twice: 16 of 16 as wanted.
  - Wording matters to Gemma: "reply with only [web]" gave blank replies (control tokens up to the limit) in 5 of 18, "your whole reply is [web]" in none of 18. With Web answers on, one note gives a plain question its two ways to reply: 32 of 32 looked up, 0 of 16 wrongly; two separate notes reached 25 of 32. A blank first reply to a plain question is now taken as a wish to search.
- **Consequences:** writing a search takes about 0.5 s longer (1.25 against 0.74 s median). A number written in words or shortened ("40k" for 40,000), or a name in small letters in the meeting's answer, is not recognised by the guard. After a My meetings answer was removed with its meeting, later answers in that chat are kept from the writer of searches, so a follow-up there may need its subject named. Whatever the owner says can be searched for, also when they learnt it in a meeting.

## Tasks said in a typed chat are saved at once, and code works out the times (2027-01-02)
- **Context:** part 4 of Talk, design of 2026-12-29 (`2026-12-29-chat-tasks-design.md`).
- **Decision:**
  - A call of its own (A30) finds tasks in the owner's message, after the answer. Code checks that the words, the due day and the reminder are really in that message, and reads the time (`tasks/when.py`). A doubt, or a question that asks Evra for nothing, changes and removes nothing.
  - "Remind me" runs A30 first, and code answers with the time it set. The model answers only when the message asks for more.
  - What a chat does can be undone. A task that a chat changes keeps what it was, and one it drops is set aside, never deleted: a misread "drop that" must not lose a promise.
  - A change moves one time. It is the reminder's when the task has no other, when Evra asked for it, or when the words name the reminder; "by Friday" is always the due day. A clock time alone keeps the day it had, except after "remind me". When the model marks a change but leaves the time out ("make that 4"), code reads the message for it.
  - "Forget that reminder" takes only the reminder from a promise with a due day. A task that is nothing but a reminder is set aside.
  - Each Undo takes back one turn, and a reminder already sent is never sent again unless it gets a new time.
  - In a chat that is not saved, only a reminder asked for is kept, and the same chat can change it or call it off.
  - General no longer says that it noted or saved anything (A16, A23, A24): it did so for "I'll send Priya the quote by Friday".
  - After A30 the chat is read into the model again. Without that the next first word came after 0.70 s against 0.20 s on an empty chat, since A30's prompt had taken its place in Ollama.
- **Evidence** (gemma4:12b): 29 of 30 tasks caught and 0 of 30 other messages saved (wanted 27 and at most 1); 15 of 15 and 0 of 15 on 30 more turns. 0.5 s a call. First word of the next answer 0.45 s with A30 and 0.45 s without (median of 6, one run).
- **Consequences:** "Arjun's sending me the numbers on Monday." is missed each time. The planner's own "remind" and "add a promise" stay in A14's list, and nothing acts on them: taking them out would mean measuring the plans again. An answer whose question was not read for tasks, since another question came, is read after the next one, but not once Evra was closed between.

## Reminders come from the tray, and one copy of Evra runs (2027-01-02)
- **Context:** same design, §6. Nothing stopped a second copy before, which would have taken the first one's running recording for a crashed one.
- **Decision:**
  - One thread looks at the clock every 5 s, rather than waiting for a set moment: sleep, a changed clock and a changed task then need no code of their own. A reminder is marked as sent only once Windows was given it.
  - The tray icon and the notification are WinForms', through pythonnet, which pywebview already loads: no new package (`pystray` is LGPL).
  - Closing the window hides it only while a reminder waits. It then ends a talk, and a recording as Stop does, so nothing listens unseen. Quit, Task Manager's End task and Windows shutting down always close Evra.
  - One copy per data folder, by a named mutex. A second start brings the first one's window up and ends; one started while the first is closing waits up to 30 s and then opens.
  - Starting with Windows is one value under the owner's Run key, off until switched on.
- **Evidence:** run once for real on made-up data: hidden by the X, shown by a second start, the reminder 0.6 s after its time, closed by the X with nothing waiting, started hidden, ended cleanly. That run found what the stand-ins had not: pythonnet refuses a plain 0 for the icon's kind, so no notification showed. The review found that a click on one would have frozen Evra: the page was told from the GUI thread that it waits for. It is told from a thread of its own now; run for real through the same handler on the GUI thread, Promises opened and the page kept answering.
- **Consequences:** the icon is there while Evra runs, also with no reminder. A notification still in Windows' own list after Evra was closed does nothing when clicked. `evra record` and the other commands are not counted as copies.

## A talk in My meetings says only what was found (2027-01-02)
- **Context:** part 5 of Talk, design of 2026-12-29, §6.2. What Evra says aloud can't show its source, so it must not be guessed.
- **Decision:**
  - The partner asks for a lookup with `[look]` and the question in full. Code asks for it whenever a question about something that happened names a known person or uses a meeting word (`asks_about_meetings`; not one that asks for advice), and when the model starts to say that it doesn't know: the start of such a reply is held back until that is clear.
  - The lookup is a typed question's own (`run_reply`). When its plan says that the question is not about the meetings, a talk looks all the same: the plan said so each time for "How many people filled in the engagement survey?", which a meeting had answered.
  - Several points are put into one or two sentences by a call of their own (A28), which sees only the points. A name, number, "tomorrow" or "not" that they don't hold, and the points themselves are spoken; what the question held doesn't count, since a question can be wrong. When nothing is found, a question about what happened gets "I couldn't find that" from code, never the model's own knowledge. One short point is always spoken as it is, which saves a call.
  - A talk in My meetings never searches the web, also when Web answers is on.
  - A looked-up answer is stored as a My meetings answer, with the words said and the points. Any other reply of a talk is stored as a General one, so it is never evidence. Both the words and the points of a lookup are kept from a web search, like those of a typed answer. After one, the writer of searches doesn't read the text of any later answer either, typed or spoken, also in a chat continued from that one: it may put the meeting in other words. Of a web answer it reads the sources' titles. Numbers in words count as numbers there.
  - The switch can be moved during a talk and counts from the next answer.
- **Evidence** (gemma4:12b, 20 turns, three runs): 10, 10 and 10 of 10 looked up, 0, 0 and 0 of 10 others, 10 of 10 facts right. The answer after 8.3, 7.3 and 7.3 s median, 12.9 s worst. Before one short point was spoken as it is, the median was 8.7 and 8.9 s, and one of 20 questions got "I don't have any records" with no lookup.
- **Consequences:** a topic with several points takes 11 to 13 s. Code checks names and numbers, not the sense: a sentence that joins two right facts wrongly would be spoken, with the points under it in the chat. A web search in a chat that used the meetings reads less of it, so a follow-up there may need its subject named.

## The note of a talk keeps whose idea was whose, and a talk saves tasks as a typed chat does (2027-01-02)
- **Context:** part 6 of Talk, design of 2026-12-29, §8 and §10. The note writer reads meeting transcripts, and the owner asked that Evra's suggestions never become their decisions or promises unless they agreed.
- **Decision:**
  - The chat is copied into a meeting of mode `solo` (one for each chat), typed and spoken turns both, and the ordinary note job runs on it. Writing it again copies the chat again; a line keeps its id, so ticks stay. Only saved chats in which the owner spoke are offered a note.
  - A decision or next step that Evra brought up first needs a yes: one call for each (A29), and code checks that the words it gives are the owner's and hold no "maybe". A check that fails is a no. An idea is the owner's own only if they said it outright before Evra did. What isn't agreed to stands under "Evra's suggestions (not agreed)". The owner's clear no to an idea is a decision of theirs; an unclear no is left out.
  - Evra's lines and that section are never evidence in My meetings, and Evra never owns a task.
  - A next step that is already a task of the chat is linked to it and shares its tick, its day and its reminder. Said in the same words of the owner's, a near wording is enough; elsewhere the step may hold no word that the task lacks ("Send the contract" is not "Send the quote"). One undone in the chat stays away. One with a day, found only by the note, becomes a task; one without a day stays in the note.
  - A reminder asked for aloud is set before the reply, and code says when it comes, from what was saved ("Okay, today at 3."). Every other task is looked for while Evra speaks, in the gap where the chat is read ahead. The owner's next words end that call, and it is made again after the next reply, typed or spoken, or as the talk ends, unless a recording ended it. When the words grow before Evra's first sound, what the first reading saved is taken back before the second. "Remind me how…" is a question.
- **Evidence** (gemma4:12b, `tools/bakeoff_talk_note.py`, 12 made-up talks with two planted suggestions each): all 12 agreed to are kept as the owner's, and none of the 12 others. 15 to 21 s a note. Last word to first sound over 20 spoken turns: median 1.99 s with tasks being found, 2.22 s without (worst 3.12 and 2.91 s), so they cost no time; A30 takes 0.75 to 2 s while Evra speaks.
- **Consequences:** a "yes" given more than three turns later is missed, and the idea stands under the suggestions. A task saved in the chat that the note's model misses is not added to the note.

## Kokoro is left out: its word list does not pass the licence gate (2027-01-02)
- **Context:** part 7 of Talk was Kokoro as an optional voice engine to try, only if its word list passed the licence gate (design of 2026-12-29, §7).
- **Evidence:** sherpa-onnx builds `lexicon-us-en.txt` from misaki's `us_gold.json` and `us_silver.json` (`scripts/kokoro/v1.0/run.sh`). misaki is published under Apache-2.0, but its maintainer says (hexgrad/misaki issue 51, 2025-02-14) that the silver list is what `espeak-ng` 1.52, a GPL program, gave for a large word list, changed by code, and that the gold list began from "local datasets of IPA labels" that are not named. Two issues asking for the sources (107 and 113) had no answer from the maintainer on 2027-01-02.
- **Decision:** not added. The Apache-2.0 label can't be relied on for data whose origin is GPL output and unnamed sources. Nothing was downloaded into Evra and no code was written. Pocket, with its four voices, stays the only engine.
- **Alternatives:** a word list with a clear licence (CMUdict is the usual one), its sounds rewritten into Kokoro's own set. It would need its own gate check and a listening test, and Kokoro would still be slower than Pocket (1.35 against 0.59 s to the first sound) and skip words that are not in the list.
- **Consequences:** the seven parts of Talk are done but for the owner's own check with a microphone.
