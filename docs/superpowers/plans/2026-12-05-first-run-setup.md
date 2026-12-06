# First-run setup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** someone who isn't technical opens Evra and is ready to record:
- Evra looks at the PC and suggests the setup it runs well;
- it downloads only that setup, once the owner agrees;
- it checks that the parts work.

No Python, Node, Ollama, terminal or model names are needed. Phase 1 (this branch) builds that inside the app. Phases 2–4 make it an installed app, check it on other hardware and finish it off.

**Architecture:**
- **`evra.setup`**: the catalogue, the hardware probe, the suggestion, the engine installer, Evra's own copy of Ollama, the check, the run, and `evra setup`.
- **The window:** the setup page (`SetupView`, `useSetup`) and Settings' "AI models" row.
- Spec §3 has the diagram.

**Tech Stack:** Python 3.12 (standard library only for the new code: ctypes, `urllib`, `zipfile`, `hashlib`), Ollama 0.34.4 (pinned, file by file), React/TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-05-first-run-setup-design.md`. The owner asked for this work to be done without a review gate, and reviews the finished branch. DECISIONS.md (2026-12-05) has the measurements and the decisions behind it.

## Global Constraints

- **Where to work:** only in the worktree `D:\GEN AI\Evra\private\worktrees\evra-llm`, on branch `first-run-setup`.
- **Commands:**
  - Run Python as `.venv/Scripts/python.exe …` (Smart App Control blocks uv's launchers).
  - `tools/check.py` passes before every commit.
- **Commits:**
  - Conventional Commits, with the owner as the only author: no `Co-Authored-By` line and no "Generated with" line.
  - Push to `first-run-setup` after each task. Never force-push, never `main`.
- **Privacy:**
  - No transcript, note, question or answer text in a log above DEBUG.
  - The managed engine gets none of the owner's `OLLAMA_*` settings, and listens on 127.0.0.1 only.
  - The owner's Ollama (its settings, models and key) is never changed.
- **Downloads:**
  - Nothing until the owner presses "Set up …", and only the chosen setup's files.
  - Free disk space is checked before a setup can be chosen.
  - Every engine file is checked against its pinned SHA-256.
- **Measurements:**
  - Every figure in the docs comes from a run on record: `spikes/profile_fit.py`, `tools/bakeoff_notes.py`, `tools/bakeoff_ask.py` or `tools/bakeoff_assistant.py`, through the managed engine.
  - A figure not measured is an open question.

## Review Focus

- The run's failure paths:
  - a dropped connection, a full disk and a damaged file;
  - an engine that doesn't start, and a check that fails;
  - Stop in the middle of each step.
- Each must keep what was fetched and say what to do next.
- The managed engine's lifetime:
  - started once;
  - killed with Evra, runners included;
  - never two at once;
  - never the owner's.
- Wording: no model, Ollama or CUDA jargon on the setup page except the model names in each option's facts and the engine line.

---

## Phase 1: setup inside the app (this branch)

### Task 1: Hardware probe, Ollama admin client, Evra's own Ollama (`20d4b2e`)

**Files:** `src/evra/setup/hardware.py`, `src/evra/llm/admin.py`, `src/evra/setup/engine.py`, tests in `tests/unit/setup/`.

- [x] Probe graphics adapters (DXGI), dedicated memory, vendor, driver, compute capability, RAM, cores, AVX2, architecture and free disk. A reading that fails is left unknown.
- [x] Admin client:
  - `version`, `tags`, `pull` (streamed progress), `ps`, `load`;
  - loopback URLs only;
  - cloud models refused.
- [x] `ManagedOllama`:
  - starts `ollama serve` with Evra's settings only, in a job object that kills its runners with it;
  - stops it.

### Task 2: The engine's port (`dffb43d`)

- [x] Windows picks the port (`127.0.0.1:0`). Evra reads it from the server's log and checks that the listener is the process it started (`GetExtendedTcpTable`), so no other program can take the port between a check and the start.

### Task 3: Engine install, catalogue, suggestion, check (`c95485e`)

**Files:** `src/evra/setup/{install,catalog,recommend,verify}.py`, `src/evra/setup/manifests/ollama-windows-amd64-0.34.4.json`, `tools/pin_engine.py`, `src/evra/models.yaml`, `tools/license_gate.py`, `THIRD_PARTY_LICENSES.md`.

- [x] Pin Ollama 0.34.4's Windows zip: each file's place in the zip, size and SHA-256. Fetch only the groups this PC uses (core, Vulkan, CUDA 12 or 13) with Range requests, checking each file.
- [x] Catalogue the engine, the Ollama models and the profiles in `models.yaml`. The licence gate reads them.
- [x] Suggest a profile from the probe, and compute each one's downloads and disk need.
- [x] Check after the downloads: the speech worker loads, the search model embeds, and the note model answers at the profile's context, with where it ran and how fast.

### Task 4: Run it in the app and from a terminal

**Files:** `src/evra/setup/service.py`, `src/evra/setup/cli.py`, `src/evra/services/meetings.py`, `src/evra/app.py`, `src/evra/bridge/api.py`, `src/evra/__main__.py`, `src/evra/paths.py`, `src/evra/config.py`, `src/evra/llm/provider.py`, `src/evra/notes/{cli,ask_cli}.py`, `src/evra/setup/engine.py` (`Engine`).

- [x] `SetupService`:
  - one run at a time, with progress events and Stop;
  - failure codes (`network`, `disk`, `not_found`, `engine`, `damaged`, `check`, `busy`);
  - settings saved only after the check;
  - an install from before setup adopted as it is.
- [x] One `Engine` for every service: the owner's Ollama (`external`) or Evra's own (`managed`, started in the background as Evra starts, stopped with Evra). A note or question that finds it missing fails as `engine_down`.
- [x] Bridge: `setup_state`, `check_setup`, `start_setup`, `stop_setup`, `skip_setup`. `get_settings` adds `engine`, `setup_profile` and `embedding_model`.
- [x] `evra setup [PROFILE]` prints the same look at the PC and runs a setup step by step. Ctrl+C stops it.
- [x] A setup on the processor gets longer timeouts (1,800 s a call, 900 s a question).
- [x] "Set up later" and "Transcripts only" set up no AI model, so a recording keeps its transcript and writes no note, with no model warm-up (`SetupSettings.notes_off`, `MeetingService`).
- [x] Tests: `tests/unit/setup/test_service.py`, `test_recommend.py`, `tests/unit/test_bridge.py`.

### Task 5: Read a long call in parts when its one-pass note is cut off

**Files:** `src/evra/notes/job.py`, `tests/unit/notes/test_job.py`.

- [x] A1's `NoteCutOff` on a call of two parts or more falls back to the parts path (A2/A3), as `NoteTooLong` does. A one-part call is still `cut_off`.
- [x] Test: a provider that cuts only the first reply. The stages are writing, then each part, then combining, and the log has `note_reply_cut`.

### Task 6: The setup page and Settings' AI models row

**Files:** `frontend/src/{bridge,strings,useSetup,useEvra,App}.ts(x)`, `frontend/src/components/{SetupView,SettingsView,MeetingView,NoteView}.tsx`, `frontend/src/index.css`, `frontend/src/test/fakeApi.ts`, tests beside each.

- [x] First run opens the setup page:
  - This PC, the setups with the suggested one chosen, and the engine;
  - a skeleton while the PC is looked at;
  - Set up / Set up later.
- [x] Running: a row per step on the timed rule, with bytes, speed and time left, and Stop.
- [x] Done: where notes run, the lighter setup offered after a slow check, Open Evra.
- [x] Failed or stopped: one banner with one action, Choose another setup, Set up later.
- [x] Settings → AI models: the setup and engine, a run's progress, and Change setup / Set up AI models / Show setup.
- [x] Failure texts know which engine is in use, and never tell an owner of Evra's engine to start Ollama or run `ollama pull`.
- [x] With no AI model set up, a meeting's note tab says so and offers "Set up AI models" instead of Write note, and Settings has no Note model row.
- [x] Checked in the real window on a fresh data folder: light, dark and narrow (captures of Evra's window only, deleted after).

### Task 7: Choose the profiles by measuring

**Files:** `src/evra/models.yaml`, `src/evra/setup/catalog.py`, `tests/unit/setup/test_recommend.py`, `tools/bakeoff_ask.py` and `tools/bakeoff_assistant.py` (`--ollama-url`), `spikes/profile_fit.py` (git-ignored).

- [x] Measure each candidate's graphics memory at 16K and 32K through the managed engine, from the card's own counter (`nvidia-smi`), because `/api/ps` misreports gemma4.
- [x] Bake off notes (short and 60-minute calls), asking, and the Assistant, on the card and on the processor alone.
- [x] Keep Best (gemma4:12b) and Light (qwen3.5:4b).
  - Drop the middle profile: qwen3.5:9b's note runs past the reply limit past about 40 minutes, and its combined note for an hour was cut off.
  - Don't adopt gemma4:e4b (weaker coverage of the hour) or granite4.2:3b (cut off on the card, timed out on the processor).
- [x] Record it all in DECISIONS "First-run setup profiles".

### Task 8: Docs

**Files:** `DECISIONS.md`, `BUILD.md` (D4, D6, §6 Onboarding and Settings rows), `DESIGN.md` (First-run setup), `CLAUDE.md`, `README.md`, `BACKLOG.md`, `PROGRESS.md`, this plan and the spec.

- [x] DECISIONS entries for:
  - the managed engine;
  - the profiles;
  - the cut-off fallback.
- [x] D4 and D6 point to the managed-engine record.
- [x] README: first run, privacy, requirements, troubleshooting, `evra setup`.

---

## Phase 2: the installer (needs the owner's go-ahead: BUILD.md §1.4 lists installers as a Phase 1 non-goal)

### Task 9: Spike the packaging

- [ ] Build the app with PyInstaller in one-folder mode.
- [ ] Check that the workers start (`multiprocessing.freeze_support()`), the speech worker loads `sherpa-onnx`, and the window loads the built UI.
- [ ] Measure the folder's size and the start-up time.
- [ ] Velopack (MIT): package the folder, install it per user, update to a second build, uninstall. Read the `velopack` Python package's source before calling it.

### Task 10: Installed-build folders and About/Licences

- [ ] Data, models and logs go in per-user folders (`platformdirs`) when frozen, and stay in `.data/` from source (D23).
- [ ] About/Licences in Settings: `THIRD_PARTY_LICENSES.md`, the Parakeet attribution (CC-BY-4.0), Ollama (MIT) and the CUDA libraries' notice.

### Task 11: Signing and a clean machine

- [ ] Sign the app and the installer: Azure Trusted Signing or an OV certificate, the owner's choice.
- [ ] First run on a clean Windows 11 VM with Smart App Control on, then on Windows 10, where WebView2 may be missing.

## Phase 3: other hardware

### Task 12: Measure the suggestion on real cards

- [ ] On a real 8 GB and a 6 GB NVIDIA card, an AMD card, an Intel Arc card, and a 16 GB PC without a graphics card, record:
  - the probe;
  - the suggestion;
  - the check's place and speed;
  - the 60-minute note bake-off.
- [ ] Tune `gpu_mb` and `ram_mb`, and the rule that offers the lighter setup.

## Phase 4: finishing off

### Task 13: What setup leaves for later

- [ ] Pin the Ollama models' manifests as the engine's files are pinned, so a republished tag can't change the notes measured here.
- [ ] Remove the models of a setup the owner moved away from, once asked.
- [ ] Choose the models folder.
- [ ] Switch engines in Settings.
- [ ] Resume a stopped run after Evra restarts.
- [ ] Clean up partial downloads.
- [ ] A middle profile, once a model writes an hour-long note within the reply limit on an 8 GB card.
- [ ] Ollama version bumps: re-pin with `tools/pin_engine.py`, then re-measure.
