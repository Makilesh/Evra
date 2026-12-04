# Evra

[![CI](https://github.com/Makilesh/Evra/actions/workflows/ci.yml/badge.svg)](https://github.com/Makilesh/Evra/actions/workflows/ci.yml)
![Windows 11](https://img.shields.io/badge/Windows-11-informational)
[![Licence: FSL-1.1-ALv2](https://img.shields.io/badge/licence-FSL--1.1--ALv2-lightgrey)](LICENSE.md)

Local-first meeting notes for Windows. Evra records your microphone and your computer's audio
on your own machine, without joining the call. It transcribes on the device and writes a meeting
note with a local LLM. Every point in the note cites the transcript lines, or your own typed
notes, that it came from.

Nothing leaves your computer. Speech recognition runs on the CPU, the note model runs in
[Ollama](https://ollama.com), and Evra opens no network listener of its own.

- **Checked, cited notes.** Points that can't be checked against the transcript are dropped, not shown.
- **Ask your meetings.** A local chat answers "What did I promise this week?" or "Catch me up on
  Priya" from all your meetings, with citations.
- **Promises across meetings.** Every open promise, yours and theirs, on one page.
- **Fully local.** No account, no cloud, no bot in the call.

> **Status:** early development (Phase 1, Windows only, run from source). The 1:1 flow works end
> to end: record a call, watch the live transcript, type your own notes, get a cited note, then
> ask the Assistant about any of your meetings. Speaker separation, echo cancellation for laptop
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
  - **General** is a plain chat with the same local model.
  - Also: starters, `/` commands (`/promises`, `/week`, `/catchup`, `/general`), Stop,
    Regenerate, Shorter and More detail, and a Chats list with rename, delete with Undo, and
    Don't save.
- **Main window.** Record and stop, pick a mic (remembered by name), search and browse past
  meetings (Ctrl+K), rename them, click a citation to jump to its transcript line, and choose
  the theme and note model in Settings (Ctrl+,).

Best results today: a 1:1 call on headphones or earbuds. On laptop speakers your mic also hears
the other person, until echo cancellation lands.

## Privacy

- Meetings, transcripts, notes and chats are stored in a SQLite database on your PC (`.data/`
  inside the repo when running from source; any command takes `--data-dir PATH` to move it).
- Recordings are transcribed as they happen. Today the audio itself is not saved, only the
  transcript. Keeping the audio for replay, encrypted and deleted after a set time, is planned.
- Evra opens no network listener. It talks only to Ollama on this PC (loopback addresses only)
  and refuses models that run in Ollama's cloud. The only downloads are the speech models
  (`evra models --download`) and the models you pull into Ollama.
- Logs hold counts, timings and error codes. Transcript, note and audio content and exception
  messages are redacted; `--debug` turns that off for local debugging.
- Tell the other person the call is being recorded.

## Requirements

- Windows 11
- [uv](https://docs.astral.sh/uv/) (installs Python 3.12 for you)
- Node.js 24 and npm (to build the UI)
- [Ollama](https://ollama.com), running, with the default note model and the embedding model
  (it checks points by meaning and links your typed notes to the transcript). Without the
  embedding model, notes are still written, and checked by their words alone.

To make Ollama itself refuse cloud models too, set `OLLAMA_NO_CLOUD=1` before it starts (or
`"disable_ollama_cloud": true` in `~/.ollama/server.json`).

### Hardware and speed

Speech recognition runs on the CPU, about 30 times faster than real time on the dev machine.
The LLM is the heavy part: `gemma4:12b` at Evra's 32k context takes about 8 GB of GPU memory and
the embedding model about 2 GB more, so a 12 GB GPU holds both. Without a GPU, Ollama runs them
on the CPU: it works, but notes and answers are much slower.

Measured on a laptop with 32 GB RAM and a 12 GB RTX laptop GPU: a note ready 37 s after Stop on a
3-minute call; Assistant lists in about 3 s and topic answers in about 9 s.

## Quick start

    git clone https://github.com/Makilesh/Evra.git
    cd Evra
    uv sync
    npm ci --prefix frontend
    npm --prefix frontend run build
    uv run evra models --download     # speech models, ~670 MB, first time only
    ollama pull gemma4:12b            # with Ollama running
    ollama pull qwen3-embedding:0.6b
    uv run evra run                   # opens the Evra window

Press **Record**, have your call, press **Stop**. The note appears once it is written.

## Troubleshooting

| You see | Do this |
| --- | --- |
| "Ollama isn't running." | Start Ollama from the system tray, then press Retry on the note. |
| "The note model isn't installed." | `ollama pull gemma4:12b`, or choose another model in Settings (Ctrl+,). |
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
| `uv run evra models [--download]` | Show or download the speech models |
| `uv run evra transcribe FILE.wav` | Transcribe a WAV file |
| `uv run evra record 60` | Record a 1:1 for 60 s with a live transcript in the terminal |
| `uv run evra note [MEETING_ID] [--model NAME]` | Write the note for the latest recording (or `MEETING_ID`); needs Ollama running |
| `uv run evra titles` | Name meetings that have a note but still a "Recording …" title; needs Ollama running |
| `uv run evra ask "QUESTION" [--meeting-id ID]` | Ask the latest meeting (or `--meeting-id`) a question; needs Ollama running |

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
   recordings, speaker separation and voice recognition, edit and regenerate, onboarding, tray
   and hotkeys.
2. **Knowledge:** a deeper Assistant (look deeper, edit and resend, search and export chats);
   import documents and PDFs.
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
