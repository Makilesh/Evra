# First-run setup — design (2026-12-05)

Owner request (5 December 2026): make the first run seamless for people who aren't technical.
They download Evra, open it, and end up ready to record, with no Python, Node, Ollama, model
downloads by hand, environment variables or terminal. Evra:
1. looks at the PC;
2. suggests the best setup it runs well;
3. downloads only what that setup needs, once the owner agrees;
4. checks that it works;
5. opens ready to record.

The owner never has to understand Ollama, CUDA, GGUF or quantisation.

The owner asked for the work to go ahead without a review gate: they review the finished branch
(`first-run-setup`). BUILD.md stays the source of truth. DECISIONS.md (2026-12-05) holds each
decision with its measurements:
- "First-run setup: Evra runs its own copy of Ollama";
- "First-run setup profiles";
- "A long call whose one-pass note is cut off is read in parts".

**The owner's constraints:**
- All inference stays on the PC, and Evra's privacy guarantees hold.
- No large download without the owner's approval. Free disk space is checked first. Only the
  chosen setup's models are fetched.
- No administrator rights unless there is no other way.
- No unnecessary dependency, and nothing that duplicates what Evra already has.
- NVIDIA, AMD and processor-only PCs are not assumed to run the same models.
- Recording, transcription, notes, citations and the Assistant keep working as they did.
- Nothing is invented: what is uncertain is an open question (§9).

## 1. How Evra installed and ran before this work

- **Install:** from source only. You need uv (Python 3.12) and Node, to build the window
  (`npm ci`, `npm run build`), then run `uv run evra run`. There is no installer.
- **Speech:** Parakeet TDT 0.6B v3 int8 and Silero VAD (671 MB). `evra.modelstore` fetches them
  from pinned URLs and checks each file's SHA-256, either on `evra models --download` or at the
  first recording.
- **Notes, asking and the Assistant:** the owner installs Ollama, then pulls the models with
  `ollama pull gemma4:12b` and `ollama pull qwen3-embedding:0.6b`. Evra then talks to
  `http://127.0.0.1:11434` (DECISIONS 2026-09-28, "Ollama is an external app").
- **Hardware:** nothing looks at it. The defaults are tuned for the dev PC (D12: RTX 5070 Ti
  Laptop, 12 GB). They run gemma4:12b at a 32K context, which took 9,215 MiB of the card's
  memory when measured.
- **Starting the model:** it starts lazily, and nothing checks first that it can. The first note
  loads the model. A missing Ollama or model only shows when a note fails: "Ollama isn't
  running…", or "Run: ollama pull …".

## 2. Gaps

| # | Gap | Closed by |
| --- | --- | --- |
| G1 | No installer: Python and Node are needed | §6 recommends one; building it is the owner's call |
| G2 | Ollama installed by hand; model names typed in a terminal | the managed engine (§3), setup's downloads (§5) |
| G3 | Nothing looks at the PC: a card under about 10 GB gets gemma4:12b, which spills into system memory or fails; a PC without a graphics card isn't told notes take minutes | the probe and the profiles (§4) |
| G4 | No disk check before about 10 GB of downloads | §4 (disk), §5 |
| G5 | No progress, stop or resume in the window | the setup page (§5) |
| G6 | Nothing checks that the parts work before the first meeting | the check step (§5) |
| G7 | Failure texts assume the owner knows Ollama | engine-aware texts (§5) |
| G8 | The owner's Ollama may be too old for gemma4, may log prompts (`OLLAMA_DEBUG`), or may offer cloud models | the version floor and the managed engine's own settings (§3) |
| G9 | Stopping Ollama's server leaves its model runner holding graphics memory | a Windows job object (§3) |
| G10 | A wordier note model's one-pass note runs past the reply limit on long calls | parts after a cut-off, and per-profile one-pass lengths (§4) |

## 3. Architecture

```
window: SetupView + useSetup ── bridge ──▶ SetupService (evra.setup.service)
        ◀── setup.state, setup.progress ──    ├─ hardware.probe()          what the PC has
                                              ├─ recommend.options()       which setups run here
                                              ├─ modelstore.ensure_model   speech models
                                              ├─ install.install()         the engine's files
                                              ├─ Engine / ManagedOllama    Ollama, run by Evra
                                              ├─ OllamaAdmin.pull()        the setup's two models
                                              └─ verify.check_*()          speech, search, notes
```

| Module | Job |
| --- | --- |
| `setup/catalog.py` | Reads `models.yaml`'s `engine`, `llm_models` and `profiles`. Refuses a profile model that isn't listed, or an engine version its manifest doesn't match. The licence gate reads the same file. |
| `setup/hardware.py` | Win32 through ctypes, the registry and `nvidia-smi` when present: graphics adapters (DXGI), dedicated memory, vendor, driver, compute capability, RAM, cores, AVX2, architecture, free disk. A reading that fails is left unknown; the probe never fails. |
| `setup/recommend.py` | Which profiles run here, and where (graphics card or processor). What each still downloads, and whether it fits on the disk. The suggestion, and the lighter profile after a slow check. |
| `setup/install.py` | Fetches the engine file by file from Ollama's release zip with HTTP Range requests, checking each against a pinned SHA-256 (`manifests/ollama-windows-amd64-0.34.4.json`, made by `tools/pin_engine.py`). |
| `setup/engine.py` | `ManagedOllama` runs `ollama serve` as a child process. `Engine` gives the services a provider for the settings' engine, the owner's or Evra's. |
| `setup/verify.py` | The check after the downloads. |
| `setup/service.py` | The run: steps, progress, stop, failures. Saves the settings once the check passes. |
| `setup/cli.py` | `evra setup [profile]`, the same run from a terminal. |
| `useSetup.ts`, `SetupView.tsx` | The setup page. Settings' "AI models" row opens it again. |

**Which engine.** The owner's own Ollama is used when it answers at `llm.ollama_url` with version
0.34.4 or later (`llm.engine: external`). Otherwise setup installs Ollama 0.34.4, its official
Windows build, as Evra's own copy (`llm.engine: managed`). The owner's Ollama is never touched:
not its settings, its models or its key.

**The managed engine:**
- **Process:** `ollama serve` is a child process in a Windows job object that closes with Evra.
  The job kills the model runners (`llama-server.exe`) too, even if Evra crashes.
- **Listener:** 127.0.0.1 only, on a port Windows picks as the server binds
  (`OLLAMA_HOST=127.0.0.1:0`). Evra reads the port from the server's log, then asks Windows
  whether the listener is the process it started, before it sends anything.
- **Environment:** none of the owner's `OLLAMA_*` settings reach it, so nothing can make it log a
  prompt. It runs with:
  - `OLLAMA_MODELS` set to Evra's models folder;
  - `OLLAMA_NO_CLOUD=1`;
  - `OLLAMA_NOPRUNE=1`, which keeps a stopped download's parts;
  - `USERPROFILE` set to a home folder of its own, so the key Ollama writes stays in Evra's data
    folder.
- **When it runs:** it starts in the background as Evra starts, once set up. Otherwise it starts
  when first needed.
- **Where things live:**
  - the engine in `<data>/engine/ollama-0.34.4`;
  - its home in `<data>/engine/home`;
  - its models in `<models>/llm`;
  - its log in `<logs>/ollama.log`.

**Settings:**
- `setup.done` and `setup.profile`: "best", "light", "transcripts", "later", or "" for an install
  from before setup existed.
- `llm.engine`, plus the profile's models, context, one-pass length and timeouts.

They are saved only after the check passes. An install from before setup is adopted as it is (its
speech models are on disk): its Ollama and models stay, and setup isn't shown.

**Bridge:**
- Calls: `setup_state`, `check_setup`, `start_setup(profile)`, `stop_setup`, `skip_setup`.
- Events: `setup.state` (the whole run, whenever a step starts or ends) and `setup.progress` (one
  step's bytes, at most four times a second).
- `get_settings` adds `engine`, `setup_profile` and `embedding_model`.

## 4. Choosing the models

Each profile in `models.yaml` names:
- a note model and an embedding model;
- the context they run at;
- the graphics memory needed to run fully on the card;
- the PC memory needed to run on the processor (0: never offered there).

| Profile | Note model | Download (with the engine) | Runs on the card at | Runs on the processor at | Measured on the card (32K) |
| --- | --- | --- | --- | --- | --- |
| Best | gemma4:12b | 9.9 GB | 11,000 MiB | never | +9,215 MiB |
| Light | qwen3.5:4b | 5.2 GB | 5,600 MiB | 14,500 MiB of RAM and AVX2 | +4,817 MiB |
| Transcripts only | none | 0.7 GB (speech) | always | always | — |

The embedding model is qwen3-embedding:0.6b for both AI profiles (+1,829 MiB while it runs).
Contexts are 32K with a budget of 28,400 prompt tokens, as before.

**The rules** (`recommend.py`):
- **On the card** when the best card's dedicated memory (as Windows reports it) reaches the
  profile's figure.
- **On the processor** when the PC's memory does and the processor has AVX2.
- **Integrated graphics** count as no card.
- **Arm64 PCs** get transcripts only: Ollama's GPU build is x64.
- **The suggestion** is the first profile that runs on the card and fits on the disk. Failing
  that, the first that runs on the processor. Failing both, transcripts only.
- **Disk needed** = the speech archive twice (it is unpacked) + the engine + the two models +
  2 GB spare. A setup that doesn't fit can't be chosen, and the page says how much it needs.

**Why these models.** DECISIONS "First-run setup profiles" has the numbers. In short:
- **gemma4:12b stays Best for its answers.** On the Assistant's 60 questions it planned 54 right
  against qwen3.5:4b's 47, and listed 16 of 20 exactly against 12. It said "not found" to all six
  topics never discussed; qwen3.5:4b took them as General questions or asked back. It also
  answered all 17 asking questions as shown (qwen3.5:4b 16), and its short-call notes kept every
  point valid (80% for qwen3.5:4b).
- **Light's notes are close to Best's.** qwen3.5:4b's hour note covered 69% of the planted facts
  (85% with the records) in three identical runs. Today's gemma4:12b build covered 23–54%
  (62–85%), and differed between runs even at temperature 0. That is why the profile is called
  Best, not "Best notes".
- **There is no middle profile:**
  - qwen3.5:9b, planned for 8 GB cards, writes past the reply limit on calls longer than about 40
    minutes, and its combined note for an hour in parts was cut off too;
  - gemma4:e4b fits the same cards but covered the hour less well than Light (23%, 46% with the
    records), and three of its answers were set aside;
  - granite4.2:3b's hour was cut off on the card and timed out on the processor.

**Vendors:**
- **NVIDIA:** CUDA 13 libraries when the card (compute 7.5 or later) and the driver (580 or
  later) allow it, else CUDA 12 (compute 5.0 or later, driver 551 or later; 570 for cards before
  compute 7.0), else Vulkan.
- **AMD and Intel:** run through Ollama's Vulkan libraries, with the same memory figures. Not yet
  measured on such a card (§9).
- **No usable card:** the processor path, which needs AVX2 and the memory above.

**After the check.** The check loads the note model at the profile's context. It reads how much of
the model Ollama put in graphics memory, and how fast it answers. When the profile was chosen for
the card but runs partly on the processor, or slower than expected, the result offers the next
lighter profile ("Light would write notes faster on this PC"). The memory figures say what should
fit, and the check measures what really happened on this PC.

**Timeouts on the processor.** A setup that runs on the processor gets 1,800 s a call and 900 s a
question (default 600 s and 180 s). One pass of an hour-long call took 524 s on the dev PC's
processor, and asking a question reads the whole call too.

## 5. Download, check, start and recovery

**The page:**
- It opens on first run. Later it opens from Settings → AI models.
- It looks at the PC as it opens (a skeleton while it looks), then shows:
  - this PC: card, memory, free disk;
  - the setups, the suggested one chosen first, each with what it gives, where it runs and what
    it downloads;
  - the engine: Evra's own copy (and its download), or the Ollama already here.
- Nothing downloads until the owner presses "Set up …". "Set up later" opens the app with
  transcripts only.
- With transcripts only, chosen or put off, a recording keeps its transcript and no note is
  tried, so no failure is shown for a choice the owner made. The note tab says no AI model is
  set up and offers "Set up AI models"; Settings has no Note model row.

**The run**, one thread, in order:

| Step | What | Checked by |
| --- | --- | --- |
| Speech models | Parakeet and Silero VAD (skipped when present) | SHA-256 of each file (`modelstore`) |
| AI engine | The engine's core, Vulkan and the CUDA libraries this card uses (skipped with the owner's Ollama, or once installed) | SHA-256 of each file against the pinned manifest |
| Note model, search model | `ollama pull`, through Evra's admin client (skipped when present) | Ollama checks each layer's digest |
| Check it works | The speech worker loads Parakeet; the search model turns two fixed sentences into vectors; the note model loads at the profile's context and answers a fixed request of a few words | §3's rules for where it runs |

**Progress:**
- Each step is a row on the timed rule, showing its bytes, and its speed while downloading.
- The page shows the total and the time left.
- Unpacking and checking show as stages.
- Events are throttled to four a second.

**Stop and resume.** Stop keeps everything already fetched:
- the speech archive's part file;
- every engine file already checked;
- Ollama's partial blobs (`OLLAMA_NOPRUNE`).

Starting the same setup again carries on from there.

**Failures.** Each failure is a calm banner: what happened, then what to do, in two sentences at
most, with one action:

| Failure | Text (abridged) | Action |
| --- | --- | --- |
| network | The download stopped because the connection dropped… finished parts are kept. | Try again |
| disk | The disk is full, so setup stopped. Free up some space… | Try again |
| not_found | A model couldn't be found in the Ollama library… | Try again |
| engine | The AI engine didn't start on this PC… choose Transcripts only for now. | Try again |
| damaged | A downloaded file didn't match its checksum, so it wasn't kept. | Try again |
| check | The models downloaded but didn't pass the check… or choose a lighter setup. | Try again |
| busy | Evra is recording or writing a note. Set up once it's finished. | — |

"Choose another setup" goes back to the choices, and "Set up later" stays available.

**When it ends:**
- The settings are saved: the profile, its models, context, one-pass length and timeouts, and
  the engine.
- "Evra is ready" says where notes run. Then Open Evra.
- A slow result offers the lighter profile.

**In the app afterwards:**
- The managed engine starts in the background as Evra starts.
- A note or question that finds it missing fails with `engine_down`: "Evra's AI engine isn't set
  up, or didn't start. Set up AI models in Settings, then try again."
- The failure texts know which engine is in use. With Evra's own engine they never tell the
  owner to start Ollama or run `ollama pull`.
- Settings' "AI models" row:
  - shows the setup and the engine;
  - shows a run in progress, with its bytes;
  - offers "Change setup", or "Set up AI models" after Set up later.
- A run started from Settings goes on in the background while the owner records or reads.

**From a terminal.** `evra setup` prints the same look at the PC and the setups. `evra setup light`
runs one, printing each step; Ctrl+C stops it and keeps what was fetched.

## 6. The Windows installer (recommended, not built)

BUILD.md §1.4 lists installers as a Phase 1 non-goal, so this section recommends an approach and
Phase 2 of the plan waits for the owner's go-ahead.

**Recommendation:**
- PyInstaller in one-folder mode for the app.
- Velopack (MIT) for the installer and updates.
- Signing with Azure Trusted Signing or an OV certificate (the owner's decision, §9).

**Why:**
- **Per-user, no administrator rights:** Velopack installs to `%LocalAppData%`, adds the Start
  menu entry and the uninstaller, and updates by deltas in the background. Its Python package
  (`velopack`) hooks start-up and updates; Phase 2's spike reads its source before Evra calls it.
- **One folder, not one file:** a one-file bundle unpacks to the system temp folder on every
  start. That is slow, it breaks D23's spirit, and antivirus tools flag it. A one-folder bundle
  starts fast and its DLLs keep their own names, which matters for `sherpa-onnx` and onnxruntime.
- **Small:** the app's Python packages take 161 MB on disk (no torch until M4). The engine and
  the models are not in the installer: setup downloads them, with the owner's approval, for this
  PC only.
- **WebView2:** Windows 11 includes the Evergreen runtime. On Windows 10 the installer runs
  Microsoft's bootstrapper when the runtime is missing.
- **Signing is required, not a nicety:** Smart App Control blocks unsigned programs (it blocks
  uv's own launchers on the dev PC), and SmartScreen warns on unknown publishers. Ollama's own
  files are signed: `ollama.exe` and its libraries carry a valid Authenticode signature from
  Ollama Inc.

**Alternatives considered:**
- **Inno Setup:** can install per user, but has no updates of its own.
- **MSIX and the Store:** trusted by Smart App Control, but the Store's policy on downloading
  executable code is a risk for the engine.
- **Briefcase:** builds an MSI, with no updater of its own.
- **Nuitka:** faster start-up, but slower and more fragile builds, for little gain here.

**What the installed app changes:**
- D23's per-user folders: `%LocalAppData%/Evra` for data and models (`platformdirs`, already a
  dependency).
- `multiprocessing.freeze_support()` first in `main`, for the workers.
- The About/Licences screen that D21's review asked for. It also lists Ollama's MIT licence and
  the CUDA libraries' notice.

## 7. Phased plan

**Phase 1: setup, in the app (this branch).**

| Area | Files |
| --- | --- |
| Catalogue and pins | `src/evra/models.yaml` (`engine`, `llm_models`, `profiles`), `src/evra/setup/manifests/`, `tools/pin_engine.py`, `tools/license_gate.py`, `THIRD_PARTY_LICENSES.md` |
| Setup core | `src/evra/setup/` (`catalog`, `hardware`, `recommend`, `install`, `engine`, `verify`, `service`, `cli`), `src/evra/llm/admin.py` |
| Wiring | `src/evra/app.py` (one `Engine` for every service; setup service; engine start and stop), `src/evra/bridge/api.py`, `src/evra/__main__.py`, `src/evra/paths.py`, `src/evra/config.py` (`SetupSettings`, `llm.engine`), `src/evra/llm/provider.py` (`EngineFailed`), `src/evra/notes/{cli,ask_cli,job}.py` |
| Window | `frontend/src/{bridge,strings,useSetup,useEvra,App}.ts(x)`, `components/SetupView.tsx`, `components/SettingsView.tsx`, `index.css` (`.skeleton`) |
| Tests | `tests/unit/setup/*`, `tests/unit/notes/test_job.py`, `tests/unit/test_bridge.py`, `frontend/src/components/SetupView.test.tsx`, `SettingsView.test.tsx`, `strings.test.ts` |
| Tools and spikes | `tools/bakeoff_notes.py`, `tools/bakeoff_ask.py` and `tools/bakeoff_assistant.py` (`--ollama-url`; notes also `--num-ctx`); `spikes/profile_fit.py` (git-ignored) |

**Phase 2: the installer (once the owner schedules it).**
- PyInstaller spec, Velopack packaging, signing in CI.
- Installed-build data folders.
- About/Licences.
- First run on a clean Windows 11 VM with Smart App Control on, then a Windows 10 VM.

**Phase 3: the hardware matrix.**
- Real 8 GB and 6 GB NVIDIA cards.
- An AMD card and an Intel Arc card (Vulkan).
- A processor-only PC with 16 GB.

On each: setup's suggestion, the check, and the hour-long note bake-off. These tune the memory
figures and the lighter-profile rule.

**Phase 4: polish.**
- Choose the models folder.
- Remove the models of a setup the owner left.
- Switch engines in Settings.
- Resume a stopped run after Evra restarts.
- Clean up partial blobs.
- A middle profile once a model passes the hour on 8 GB.
- Ollama version bumps (re-pin, re-measure).

## 8. The constraints, checked

| Constraint | How |
| --- | --- |
| Inference stays local | Both engines listen on loopback only; the admin and provider clients refuse non-loopback URLs; cloud models are off in the managed engine and filtered from lists |
| No silent large download | Nothing is fetched until the owner presses "Set up …" on a setup that shows its size |
| Free disk checked first | Every option's disk need is computed before it can be chosen, against the models folder's drive |
| Only the chosen setup's models | The run pulls the profile's two models and nothing else; models already present are skipped |
| No administrator rights | Everything installs under Evra's data folder; the engine is a per-user child process; no service, driver or firewall rule |
| No unnecessary dependencies | Standard library only: ctypes, `urllib`, `zipfile`, `hashlib`, `nvidia-smi` when present |
| Different PCs, different models | Memory figures per profile, measured; vendor-specific engine libraries; a processor path with its own rule; the check measures this PC |
| Existing features keep working | The owner's Ollama stays the engine when usable; every service takes the same provider factory; the full test suite passes |
| Nothing invented | Every figure is measured (DECISIONS) or marked as an open question |

## 9. Open questions

1. **Signing and the installer:** whether to schedule the installer now (BUILD.md §1.4), and how
   to sign it: Azure Trusted Signing (a monthly fee, an identity check, and limits on who can
   sign up), an OV certificate, or the Store. Without signing, Smart App Control blocks the
   installed app.
2. **AMD and Intel cards:** the Vulkan path is untested. The memory figures may differ.
3. **Real 8 GB and 6 GB cards:** the thresholds rest on the memory each model used on the dev
   PC's 12 GB card. Emulating a smaller card with `OLLAMA_GPU_OVERHEAD` had no effect on Ollama
   0.34.4: every model still loaded fully on the card, using the same memory. The check, which
   reads where the model really ran, is the safety net.
4. **A middle profile:** whether a 7–9B model can be made to fit the note prompts' length on hour-long
   calls (a tighter prompt for it, or a larger reply limit), or whether a newer model passes.
5. **Small-model quality on real calls:**
   - On the synthetic calls, Light's notes were close to Best's and its answers weaker (BACKLOG
     has the Assistant's misses).
   - Whether that holds on the owner's real 1:1s is open.
   - So is whether a new install should get the gemma4:12b build the prompts were tuned on:
     pinning manifests (BACKLOG).
6. **Ollama upgrades:** 0.34.4 is pinned. When to move, and whether to move an owner's managed
   engine automatically.
7. **Arm64 PCs:** transcripts only today.
8. **10 GB cards:** gemma4:12b needed +9,215 MiB here, so a 10 GB card might run Best fully on the
   card. Kept at 11,000 MiB until measured.
