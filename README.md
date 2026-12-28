# Evra

[![CI](https://github.com/Makilesh/Evra/actions/workflows/ci.yml/badge.svg)](https://github.com/Makilesh/Evra/actions/workflows/ci.yml)
![Windows 11](https://img.shields.io/badge/Windows-11-informational)
[![Licence: FSL-1.1-ALv2](https://img.shields.io/badge/licence-FSL--1.1--ALv2-lightgrey)](LICENSE.md)

Local-first meeting notes for Windows. Evra records your microphone and your computer's audio
on your own machine, without joining the call. It transcribes on the device and writes a meeting
note with a local LLM. Every point in the note cites the transcript lines, or your own typed
notes, that it came from.

Nothing leaves your computer. Speech recognition runs on the CPU and the note model in
[Ollama](https://ollama.com): your own, or a copy Evra sets up for itself on first run. Evra opens
no network listener of its own, and its copy of Ollama listens on this PC only.

- **Checked, cited notes.** Points that can't be checked against the transcript are dropped, not shown.
- **Ask your meetings.** A local chat answers "What did I promise this week?" or "Catch me up on
  Priya" from all your meetings, with citations.
- **Promises across meetings.** Every open promise, yours and theirs, on one page.
- **Fully local.** No account, no cloud, no bot in the call.

> **Status:** early development (Phase 1, Windows only, run from source). The 1:1 flow works end
> to end: record a call, watch the live transcript, type your own notes, get a cited note, then
> ask the Assistant about any of your meetings. On first run Evra looks at the PC and sets up the
> AI models it runs well. Speaker separation, echo cancellation for laptop
> speakers and installers are still to come. [`PROGRESS.md`](PROGRESS.md) is the development log;
> [`BUILD.md`](BUILD.md) is the design spec.

## What works today

- **Two-channel capture.** Your mic ("You") and the computer's output ("Them") are recorded
  as separate channels through WASAPI loopback, so it works with any call app (Meet, Teams, Zoom…).
- **Live transcript.** [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)
  through sherpa-onnx, with Silero voice activity detection.
- **Cited notes.** After you press Stop, a local model writes a summary, the discussion and
  topics for next time, and lists the action items, decisions and open questions in focused
  calls. A call longer than an hour is read in parts and combined. Each action item has a Done
  box that survives writing the note again.
- **My notes.** Type notes during the call, one line each. Every line is stamped with the time
  you typed it and linked to what was being said, and the note expands the topics you noted.
- **Ask a meeting.** The Ask tab answers a typed or one-click question from that meeting's
  transcript, as checked, cited points, or says "Not discussed in this meeting."
- **Promises.** One page lists every open promise across your meetings, both ways. Tick one
  Done, Undo it, or set it aside as Not a promise. Say who a 1:1 was with, and their name
  replaces "Them".
- **Assistant** (Ctrl+J). A chat page with a switch between **My meetings** and **General**:
  - **My meetings** answers lists ("What's overdue?", "What did we decide last week?") with the
    rows themselves, and topic questions with checked points that cite meetings or transcript
    lines. "Catch me up on Priya" reads the notes of your three newest 1:1s with them. When a
    question is unclear it asks you back; when your meetings have nothing on it, it says so and
    offers General.
  - **General** is a plain chat with the same local model. With **Web answers** switched on in
    Settings (off by default), it also looks up Wikipedia, Wikipedia's Current events pages,
    Open-Meteo weather and Frankfurter exchange rates, and reads links you paste, then answers
    with numbered sources you can open. My meetings never looks anything up.
  - Also: starters, `/` commands (`/promises`, `/week`, `/catchup`, `/general`), Stop,
    Regenerate, Shorter and More detail, and a Chats list with rename, delete with Undo, and
    Don't save.
- **Documents.** Add PDF, Word (.docx), PowerPoint (.pptx), Markdown and text files on the
  Documents page. Evra keeps its own copy, reads it in the background (pausing while you record
  or a note is written), and from then on My meetings answers from your documents too: each
  point shows the file and the page or slide it came from. Scanned
  PDFs with no text layer, password-locked files and older .doc/.ppt files are not read.
- **Main window.** Record and stop, pick a mic (remembered by name), search and browse past
  meetings (Ctrl+K), rename them, click a citation to jump to its transcript line, and choose
  the theme and note model in Settings (Ctrl+,).

Best results today: a 1:1 call on headphones or earbuds. On laptop speakers your mic also hears
the other person, until echo cancellation lands.

## Privacy

- Meetings, transcripts, notes and chats are stored in a SQLite database on your PC (`.data/`
  inside the repo when running from source; any command takes `--data-dir PATH` to move it).
- When you add a document, Evra keeps its own copy of the file in `.data/documents` and its
  text in the same database; nothing about it leaves this PC. Removing it deletes its text and its copy; a copy
  still open in another program is deleted the next time Evra starts.
- Recordings are transcribed as they happen. Today the audio itself is not saved, only the
  transcript. Keeping the audio for replay, encrypted and deleted after a set time, is planned.
- Evra opens no network listener. It talks only to Ollama on this PC (loopback addresses only)
  and refuses models that run in Ollama's cloud. When setup installs Evra's own copy of Ollama,
  it listens on 127.0.0.1 only, on a port Windows picks, with cloud models off and none of your
  own `OLLAMA_*` settings, and it closes with Evra.
- Nothing is downloaded until you press **Set up**, and the setup page lists what will be: the
  speech models; the AI engine, only when this PC has no Ollama 0.34.4 or later (Ollama's own
  Windows build, every file checked against a pinned SHA-256); and the setup's two models from
  the Ollama library.
- Logs hold counts, timings and error codes. Transcript, note and audio content and exception
  messages are redacted; `--debug` turns that off for local debugging.
- **Web answers** (Settings, off by default) are the one thing that leaves this PC, and only for
  General questions. When it is on, Evra sends the search words its local model picks, a place
  name, two currency codes, and links you typed to Wikipedia (wikipedia.org), Open-Meteo
  (open-meteo.com), Frankfurter (frankfurter.dev) and the sites of links you pasted. No meeting,
  note, transcript or earlier chat text is sent. Like any web request, it shows those sites this
  PC's IP address and Evra's name, version and project web address in the request header (User-Agent). There is no
  account or key. Nothing is looked up
  while the switch is off, and My meetings never looks anything up.
- Tell the other person the call is being recorded.

## Requirements

- Windows 11 (x64)
- [uv](https://docs.astral.sh/uv/) (installs Python 3.12 for you)
- Node.js 24 and npm (to build the UI)
- Optional: [Ollama](https://ollama.com) 0.34.4 or later. If it is running when setup looks at the
  PC, Evra uses it and pulls the setup's models into it; otherwise setup installs Evra's own copy.

To make your own Ollama refuse cloud models too, set `OLLAMA_NO_CLOUD=1` before it starts (or
`"disable_ollama_cloud": true` in `~/.ollama/server.json`). Evra's own copy runs that way already.

### Hardware and speed

Speech recognition runs on the CPU, about 30 times faster than real time on the dev machine.
The LLM is the heavy part, so setup suggests one of these for the PC (the downloads include the
speech models and, when needed, Evra's copy of Ollama):

| Setup | Note model | Download | Suggested when the PC has |
| --- | --- | --- | --- |
| Best | `gemma4:12b` | 9.9 GB | a graphics card with 11 GB or more |
| Light | `qwen3.5:4b` | 5.2 GB | a card with 6 GB or more; or no such card, 16 GB of memory and an AVX2 processor |
| Transcripts only | none | 0.7 GB | anything else |

Both AI setups add `qwen3-embedding:0.6b`, which checks points by meaning and links your typed
notes to the transcript. On the processor alone, Light wrote a 60-minute call's note in about
17 minutes on the dev machine.

Measured on a laptop with 32 GB RAM and a 12 GB RTX laptop GPU: a note ready 37 s after Stop on a
3-minute call; Assistant lists in about 3 s and topic answers in about 9 s.

## Quick start

    git clone https://github.com/Makilesh/Evra.git
    cd Evra
    uv sync
    npm ci --prefix frontend
    npm --prefix frontend run build
    uv run evra run                   # opens the Evra window

On first run Evra looks at the PC and suggests a setup. Press **Set up** and it downloads what
that setup needs, checks that it runs, and opens. Then press **Record**, have your call, press
**Stop**. The note appears once it is written. Settings (Ctrl+,) → AI models changes the setup
later. From a terminal, `uv run evra setup` lists the setups and `uv run evra setup light` runs one.

## Troubleshooting

| You see | Do this |
| --- | --- |
| "Evra's AI engine isn't set up, or didn't start." | Settings (Ctrl+,) → AI models → Set up AI models. If the engine won't start on this PC, choose Transcripts only for now. |
| "The download stopped because the connection dropped." | Try again on the setup page: finished files are kept and a model carries on where it stopped. |
| A setup says "Needs … free on the disk." | Free up space on the drive that holds Evra's data folder, or choose a lighter setup. |
| "Ollama isn't running." (your own Ollama) | Start Ollama from the system tray, then press Retry on the note. |
| "The note model isn't installed." (your own Ollama) | `ollama pull gemma4:12b`, or choose another model in Settings (Ctrl+,). |
| "The note model isn't downloaded." (Evra's engine) | Settings (Ctrl+,) → AI models → Change setup. |
| "That model runs in Ollama's cloud." | Choose a model on this PC in Settings. |
| No microphone, or the wrong one | `uv run evra capture-test 1 --list-devices`, then pick it in the window. |
| Windows blocks `uv run evra …` | Smart App Control can block uv's `.exe` launchers: `uv run python -m evra …` is the same command. If it also blocks the project's own Python (`.venv\Scripts\python.exe`), running from source needs Smart App Control off (Windows Security → App & browser control); on some Windows versions it can't be turned back on without a reset. |

## Command line

Recording, notes, naming meetings from their note and asking a meeting also work as commands.
The Assistant, Promises, typed notes, ticking action items and browsing meetings are in the
window only for now.

| Command | What it does |
| --- | --- |
| `uv run evra run` | Open the window (`--dev` uses the Vite dev server, `--debug` adds verbose logs and the WebView devtools) |
| `uv run evra capture-test 60` | Record mic + system audio for 60 s; writes two WAVs and a health report |
| `uv run evra capture-test 1 --list-devices` | List microphones |
| `uv run evra setup [PROFILE]` | Look at the PC and list the setups; with `best`, `light` or `transcripts`, download and check it (Ctrl+C stops, keeping what was fetched) |
| `uv run evra models [--download]` | Show or download the speech models |
| `uv run evra transcribe FILE.wav` | Transcribe a WAV file |
| `uv run evra record 60` | Record a 1:1 for 60 s with a live transcript in the terminal |
| `uv run evra note [MEETING_ID] [--model NAME]` | Write the note for the latest recording (or `MEETING_ID`); needs the AI engine (your Ollama running, or Evra's own, which it starts) |
| `uv run evra titles` | Name meetings that have a note but still a "Recording …" title; needs the AI engine |
| `uv run evra ask "QUESTION" [--meeting-id ID]` | Ask the latest meeting (or `--meeting-id`) a question; needs the AI engine |
| `uv run python tools/bakeoff_web.py --models NAME [--answers]` | Score a model's Web answers plans on 24 questions; `--answers` also looks up and answers (needs the AI engine, and the internet for `--answers`) |

## How it works

```
Evra (app process)                                   separate processes
├── pywebview window ⇄ React UI (js_api + events)
├── capture: mic + WASAPI loopback → align → VAD ──▶ speech worker (sherpa-onnx, Parakeet)
├── SQLite store: meetings, transcripts, notes, chats
├── notes: prompt → validate citations ────────────▶ Ollama (local HTTP, loopback only)
└── assistant: plan → read meetings → answer ──────▶ Ollama (streamed, Stop closes the call)
```

- **Checked citations.** Each point must cite transcript lines (or typed notes) that share its
  words or, failing that, say the same thing by meaning, and its numbers and names must be in
  them. Unsupported points are dropped; a note with nothing left is never saved.
- **Workers in their own processes.** A model crash never stops a recording, and memory is
  freed when a worker stops.
- **Measured choices.** The note model was picked by a bake-off of three local models on the
  same calls; the Assistant is measured against a fixed set of 60 questions.
  The numbers are in [`DECISIONS.md`](DECISIONS.md).

## Development

    uv run python tools/check.py          # all checks: ruff (lint + format), mypy, pytest, frontend lint/types/tests, licence gate, gitleaks if installed
    npm --prefix frontend run dev         # UI with hot reload, then: uv run evra run --dev --debug
    uv run python tools/license_gate.py   # licence check for every dependency

Layout:

| Path | Contents |
| --- | --- |
| `src/evra/` | App package: capture, speech workers, transcription, store, notes, Assistant, LLM client, bridge, UI |
| `frontend/` | React + TypeScript + Tailwind app (builds into `src/evra/ui/web/`) |
| `tools/` | Check runner, licence gate, bake-offs (notes, asking, Assistant) and test-fixture makers |
| `tests/` | pytest suites (`-m hardware` for tests that need real audio devices, the Windows credential store or a running Ollama) |
| `docs/superpowers/` | Specs and implementation plans per milestone |

Project records: [`BUILD.md`](BUILD.md) (design spec) · [`PROGRESS.md`](PROGRESS.md)
(development log) · [`DECISIONS.md`](DECISIONS.md) (decision records) ·
[`BACKLOG.md`](BACKLOG.md).

## Roadmap

1. **Core notes (in progress):** echo cancellation for laptop speakers, crash recovery of
   recordings, speaker separation and voice recognition, edit and regenerate, the rest of
   onboarding (AI model setup is done), tray and hotkeys.
2. **Knowledge:** a deeper Assistant (look deeper, edit and resend, search and export chats).
3. **Evra Live:** ask "Hey Evra, …" during a meeting and get answers from past meetings,
   documents and the web, on screen and aloud.
4. **Meet bot:** an assistant the host can admit to a call to speak answers.

## Contributing

Issues and ideas are welcome. Pull requests aren't being accepted yet; see
[`CONTRIBUTING.md`](CONTRIBUTING.md).

## Licence

Evra's code is under [FSL-1.1-ALv2](LICENSE.md), the Functional Source License: you may read,
run, change and share it, including at work, but not use it to offer a competing commercial
product. Each release becomes Apache-2.0 two years after it ships. It is source-available, not
OSI open source, which is why GitHub's sidebar shows the licence as "Other".

Third-party components, models and fonts keep their own licences, listed in
[`THIRD_PARTY_LICENSES.md`](THIRD_PARTY_LICENSES.md).
