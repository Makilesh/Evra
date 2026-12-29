# Speech engine without GPL code: design

2026-12-29 · branch `speech-licence`

## Why

BUILD.md D11 allows no GPL in anything Evra ships. sherpa-onnx 1.13.8, which runs Parakeet and Silero VAD, has espeak-ng (GPL-3.0) linked into its `.pyd` and its C API DLL. Its wheel says Apache-2.0, so the licence gate passed it. Upstream removed espeak-ng and piper-phonemize in 2.0.0 (k2-fsa/sherpa-onnx PR 4055, merged 2026-10-20).

## Goals

- No espeak-ng code in what Evra installs, and speech recognition unchanged.
- The licence gate looks inside native binaries, so a wheel whose label is wrong fails.

Not goals: text-to-speech, any new speech feature, a general binary scanner, scanning the Ollama engine (a separate download with its own entry).

## What the spike showed (`spikes/sherpa2/`, sherpa-onnx and sherpa-onnx-core 2.0.4)

- **Smart App Control:** the 2.0.4 binaries load, and both models run.
- **espeak-ng:** 1.13.8 carries its API (`espeak_Initialize`, some 50 `espeak_*` names), its error texts, its data path variable and its registry key. 2.0.4 carries none of these. What is left are deprecation notices that name espeak-ng and two model-metadata keys (`has_espeak`, `use_espeak`).
- **The word "espeak" proves nothing:** `OfflineSpeakerDiarization` contains it. The gate needs symbols, not the word.
- **Same results:** Evra's own `ParakeetEngine` and `SpeechSegmenter` give identical text, word times, segments and segment audio on the four sample files and on a 52 s mix with pauses, a quiet copy, noise and a run over 20 s.
- **API:** `OfflineRecognizer.from_transducer` has the same signature; `VoiceActivityDetector` and `VadModelConfig` work as Evra calls them. No call changes.
- **Newly linked:** kaldifst, kaldi-native-io, kaldi-hmm-gmm (Apache-2.0), kissfft (BSD-3-Clause), utf8proc (MIT). All allowed.

## Approaches

1. **Move both packages to 2.0.4 (chosen).** Same calls, same results, no GPL code.
2. Build sherpa-onnx 1.13.8 ourselves without TTS. Keeps the version, but Evra would build and sign its own DLLs, which Smart App Control blocks when unsigned.
3. Run the models on onnxruntime directly. Drops sherpa-onnx, but the transducer decoding and VAD logic would be ours to write and test.

## Design

- `pyproject.toml` pins `sherpa-onnx==2.0.4` and `sherpa-onnx-core==2.0.4`; `uv.lock` follows. Both pins stay, since a mismatch loads Windows' own onnxruntime and crashes (DECISIONS 2026-09-28).
- `tools/license_policy.yaml` gains `native_markers`: a library's name, its licence, and strings only its own code leaves in a binary. First entry: espeak-ng.
- `tools/license_gate.py` reads every `.dll`, `.pyd` and `.so` that an installed Python package lists as its file, and fails naming the package, the file, the library and its licence. A scan that finds no native file at all fails too, so a broken scan can't pass silently.
- Every installed package is scanned, dev tools included: GPL is not allowed for them either.
- `THIRD_PARTY_LICENSES.md` is regenerated; the policy's sherpa-onnx override cites the 2.0.4 licence file.

## Limits

The scan finds only libraries it has markers for, and a stripped, renamed copy would pass. It is a second check behind the metadata, not proof.

## Done when

The gate fails on 1.13.8 and passes on 2.0.4; `tools/check.py` passes; a file is transcribed by `evra transcribe` on 2.0.4; timings on an idle machine are recorded beside 1.13.8's.
