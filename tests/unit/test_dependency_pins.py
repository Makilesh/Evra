"""Dependency pins that protect against known breakage."""

from __future__ import annotations

import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _pins() -> dict[str, str]:
    deps = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "dependencies"
    ]
    return {d.split("==")[0].strip(): d.split("==")[1].strip() for d in deps if "==" in d}


def test_sherpa_onnx_is_pinned_to_the_same_version_as_its_dlls() -> None:
    # sherpa-onnx-core carries the onnxruntime DLLs; a mismatch loads System32's copy and crashes.
    pins = _pins()
    assert "sherpa-onnx" in pins, "sherpa-onnx must be pinned with =="
    assert pins["sherpa-onnx"] == pins["sherpa-onnx-core"]


def test_sherpa_onnx_is_a_release_without_espeak_ng() -> None:
    # 1.x links espeak-ng (GPL-3.0, against BUILD.md D11); upstream removed it in 2.0.0.
    assert int(_pins()["sherpa-onnx"].split(".")[0]) >= 2
