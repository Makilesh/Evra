# CLAUDE.md — working on Evra

Evra: local-first Windows meeting-notes app (Python app process + model workers + React UI in pywebview).
**Source of truth: `BUILD.md`.** Read it fully before coding. `docs/archive/BUILD_PROMPT.v3.md` is reference only.

## Commands
- Windows Smart App Control can block uv's `.exe` launchers (`uv run evra …`, `uv run pytest`):
  `uv run python -m evra …` and `uv run python -m pytest` are the same commands.
- Setup: `uv sync` · `npm ci --prefix frontend`
- Run (built UI): `npm --prefix frontend run build` then `uv run evra run`
- Run (dev UI): `npm --prefix frontend run dev` and `uv run evra run --dev --debug`
- All checks: `uv run python tools/check.py` (must pass before every commit)
- Python only: `uv run python -m pytest` · `uv run python -m ruff check .` · `uv run python -m ruff format --check .` · `uv run python -m mypy`
- Frontend only: `npm --prefix frontend run lint|typecheck|test`
- Licences: `uv run python tools/license_gate.py [--write-register]`
- Capture check: `uv run evra capture-test 60` (list mics: `uv run evra capture-test 1 --list-devices`)
- Hardware tests: `uv run pytest -m hardware`
- Models: `uv run evra models [--download]`
- First-run setup from a terminal: `uv run python -m evra setup` (looks at the PC, lists setups) ·
  `uv run python -m evra setup light` (downloads and checks it; Ctrl+C stops, keeping what was fetched)
- Transcribe a file: `uv run evra transcribe FILE.wav`
- Record + live transcript (1:1): `uv run evra record 60`
- Write the note for the latest recording: `uv run evra note [--model gemma4:12b]` (needs Ollama running)
- Name meetings that have a note but still a "Recording …" title: `uv run evra titles` (needs Ollama running)
- Ask the latest meeting a question: `uv run python -m evra ask "QUESTION" [--meeting-id ID] [--model gemma4:12b]` (needs Ollama running)
- Compare note models: `uv run python tools/bakeoff_notes.py gemma4:12b qwen3.5:9b ministral-3:14b --runs 2`
- Compare asking: `uv run python tools/bakeoff_ask.py gemma4:12b qwen3.5:9b [--show]` (needs Ollama)
- Documents bake-off: `uv run python tools/bakeoff_documents.py --check` · `--retrieval [--size 1600 1000]` · `--answers MODEL [--only c02 c04] [--save private/scratch/documents/answers.json]` · `--speed` (needs Ollama except `--check`)
- Regenerate the 60-minute test call: `uv run python tools/make_long_fixture.py gemma4:12b` (needs Ollama)
- Make the assistant's test meetings: `uv run python tools/make_assistant_fixture.py gemma4:12b [--only m3 m5]` (needs Ollama)
- Assistant bake-off: `uv run python tools/bakeoff_assistant.py gemma4:12b [--plans [--documents]] [--questions] [--show]` (needs Ollama) · `uv run python tools/bakeoff_assistant.py --check` (no Ollama)
- Talk, timed from end to end: `uv run python tools/bakeoff_talk.py [--only replies] [--turns 5] [--show]` (needs Ollama and the speech models; no microphone or speaker; run nothing heavy beside it)
- Talk in My meetings: `uv run python tools/bakeoff_look.py gemma4:12b [--runs 3] [--show]` (needs Ollama)
- Tasks bake-off: `uv run python tools/bakeoff_tasks.py gemma4:12b [--fresh] [--show]` (needs Ollama)
- Note of a talk, whose decision is it: `uv run python tools/bakeoff_talk_note.py gemma4:12b [--only 1 5] [--show]` (needs Ollama)
- Web answers bake-off: `uv run python tools/bakeoff_web.py --models gemma4:12b qwen3.5:9b [--answers | --follow-ups | --talk] [--show]` (needs Ollama; `--answers` and `--talk` also need the internet)

## Rules (full list: BUILD.md §11)
- Work milestone by milestone (BUILD.md §10); plans live in `docs/superpowers/plans/`.
- After each completed feature: checks pass → Conventional Commit → `git push` on the current working branch (D22; one branch per milestone, e.g. `windows-capture`). No force-push.
- Update `PROGRESS.md`, `DECISIONS.md`, `BACKLOG.md` as you go.
- Never change a §2 decision silently; write a DECISIONS.md entry.
- Licence gate before any new dependency or model.
- Never invent APIs; read installed source/docs or write a spike in `spikes/`.
- Never log transcript/note/document/audio content above DEBUG. Pass content only as keyword values
  (`log.info("saved", text=t)`), never inside the event string; exception messages are redacted.
- Evra opens no network listener. pywebview gets only `file://` or the dev-server URL. Evra's own copy
  of Ollama (`evra.setup.engine`) is a child process on 127.0.0.1 only, on a port Windows picks.
- Keep everything inside this folder (D23): app data in `.data/`, spikes in `spikes/`, scratch/research
  in `private/` (all git-ignored). Never use the system temp folder.
- Public repo: never commit real meeting data, keys, tokens, weights, or anything in `private/`.
  Describe goals as personal use, portfolio and distribution only.

## Layout
- `src/evra/` app package · `frontend/` React app (builds into `src/evra/ui/web/index.html`)
- `tools/` scripts · `tests/` pytest · `private/` git-ignored personal data
- Names (Evra, Hey Evra) only in `src/evra/constants.py`.
