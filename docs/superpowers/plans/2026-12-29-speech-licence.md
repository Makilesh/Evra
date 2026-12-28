# Speech engine without GPL code: plan

> **For agentic workers:** use superpowers:subagent-driven-development, task by task. Spec: `docs/superpowers/specs/2026-12-29-speech-licence-design.md`.

**Goal:** sherpa-onnx 2.0.4 instead of 1.13.8, and a licence gate that looks inside native binaries.

**Tech:** Python 3.12, uv, pytest, PyYAML, `importlib.metadata`. No new dependency.

Global constraints: Conventional Commits with the owner as the only author; LF endings; `tools/check.py` passes before each commit; use `uv run python -m pytest`; Smart App Control is never bypassed.

## Task 1: the gate reads native binaries

Files: `tools/license_gate.py`, `tools/license_policy.yaml`, `tests/tools/test_license_gate.py`.

Produces:
- `NativeLibrary(name: str, licence: str, markers: tuple[bytes, ...])`, frozen; `Policy.native_markers: tuple[NativeLibrary, ...] = ()`, loaded from the policy file.
- `native_files() -> list[tuple[str, Path]]`: (normalised package name, path) for each existing `.dll`, `.pyd`, `.so` in every installed distribution's `files`; a distribution with no file list is skipped.
- `scan_native(files, libraries) -> list[tuple[str, Path, NativeLibrary]]`: one row per file and library when any marker is in the bytes.

Policy entry:

```yaml
native_markers:
  espeak-ng:
    licence: GPL-3.0-or-later
    markers: [espeak_Initialize, espeak_ng_, phonemize_eSpeak, ESPEAK_DATA_PATH]
```

- [ ] Write failing tests: a file with `espeak_Initialize` is reported with its package and licence; `OfflineSpeakerDiarization`, `has_espeak` and "espeak-ng is no longer used" are not; `native_files()` finds sherpa-onnx's `.pyd` and sherpa-onnx-core's `onnxruntime.dll`; `main()` fails when `native_files()` returns nothing (monkeypatched).
- [ ] Implement. `main` prints `FAIL native:<package> <file name> - contains <library> (<licence>)` and adds the count of files scanned to the last line.
- [ ] With 1.13.8 still installed, run the gate and keep its output: it must fail on `_sherpa_onnx…pyd` and `sherpa-onnx-c-api.dll`. That is this task's proof on the real thing.

## Task 2: sherpa-onnx 2.0.4

Files: `pyproject.toml`, `uv.lock`, `tools/license_policy.yaml` (the override's source), `THIRD_PARTY_LICENSES.md`, `src/evra/audio/vad.py` (the docstring's version), `BUILD.md` Appendix V.

- [ ] Add a failing test to `tests/unit/test_dependency_pins.py`: the pinned major version of sherpa-onnx is at least 2, since 1.x links espeak-ng.
- [ ] Bump both pins, `uv lock`, `uv sync`, then the launcher fix. Check the lock changes only the two sherpa packages.
- [ ] The gate now passes on native files; regenerate the register.
- [ ] Commit this task first (`fix(licence): sherpa-onnx 2.0.4, without GPL espeak-ng`), then Task 1 (`feat(licence): the gate looks inside native binaries`), so that every commit passes the gate.

## Task 3: measure and record (controller)

- [ ] On an idle machine, time 1.13.8 and 2.0.4 on the same files; run `evra transcribe` on a sample file.
- [ ] DECISIONS entry, PROGRESS entry, BACKLOG if anything is left. Commit `docs: …`, push.
