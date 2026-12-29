import importlib.metadata
import json
from collections.abc import Callable
from importlib.metadata import PathDistribution
from pathlib import Path

import pytest

from tools import license_gate
from tools.license_gate import (
    Component,
    Policy,
    artwork_components,
    evaluate,
    licence_ok,
    model_components,
    native_files,
    npm_components,
    python_components,
    render_register,
    scan_native,
)

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def policy() -> Policy:
    return Policy.load(ROOT / "tools" / "license_policy.yaml")


def _c(licence: str, *, runtime: bool = True, name: str = "pkg") -> Component:
    return Component(kind="python", name=name, version="1.0", licence=licence, runtime=runtime)


@pytest.mark.parametrize(
    ("expr", "ok"),
    [
        ("MIT", True),
        ("MIT License", True),
        ("Apache Software License; BSD License", True),
        ("MIT OR GPL-3.0-only", True),
        ("MIT AND GPL-3.0-only", False),
        ("GPL-3.0-only", False),
        ("AGPL-3.0", False),
        ("CC-BY-NC-4.0", False),
        ("UNKNOWN", False),
        ("", False),
        ("(MIT OR Apache-2.0)", True),
        ("GPL-3.0-only AND (MIT OR Apache-2.0)", False),
        ("(MIT OR Apache-2.0) AND BSD-3-Clause", True),
        ("(MIT OR GPL-3.0-only) AND GPL-2.0-only", False),
        ("MIT AND (", False),
        ("MIT OR", False),
        ("ISC License (ISCL); MIT License", True),
    ],
)
def test_licence_expressions(policy: Policy, expr: str, ok: bool) -> None:
    assert licence_ok(expr, policy.allowed_runtime, policy.aliases) is ok


def test_mpl_is_dev_only(policy: Policy) -> None:
    assert evaluate(_c("MPL-2.0", runtime=False), policy) is None
    reason = evaluate(_c("MPL-2.0", runtime=True), policy)
    assert reason is not None and "runtime" in reason


def test_lgpl_only_for_listed_packages(policy: Policy) -> None:
    listed = Policy(
        allowed_runtime=policy.allowed_runtime,
        allowed_dev_extra=policy.allowed_dev_extra,
        lgpl_allowed={"pyside6": "dynamically linked Qt"},
        aliases=policy.aliases,
        overrides=policy.overrides,
    )
    assert evaluate(_c("LGPL-3.0-only", name="pyside6"), listed) is None
    assert evaluate(_c("LGPL-3.0-only", name="other"), listed) is not None


def test_override_replaces_metadata(policy: Policy) -> None:
    overridden = Policy(
        allowed_runtime=policy.allowed_runtime,
        allowed_dev_extra=policy.allowed_dev_extra,
        lgpl_allowed=policy.lgpl_allowed,
        aliases=policy.aliases,
        overrides={"python": {"weird": {"licence": "MIT", "source": "https://x"}}, "npm": {}},
    )
    assert evaluate(_c("UNKNOWN", name="weird"), overridden) is None


def test_python_components_marks_runtime() -> None:
    data = json.dumps(
        [
            {"Name": "Pydantic", "Version": "2.0", "License": "MIT"},
            {"Name": "pytest", "Version": "9.0", "License": "MIT License"},
        ]
    )
    comps = {c.name: c for c in python_components(data, runtime_names={"pydantic"})}
    assert comps["pydantic"].runtime is True
    assert comps["pytest"].runtime is False


def test_npm_components_from_lockfile() -> None:
    lock = {
        "packages": {
            "": {"name": "evra-frontend"},
            "node_modules/react": {"version": "19.3.0", "license": "MIT"},
            "node_modules/vitest": {"version": "5.0.1", "license": "MIT", "dev": True},
            "node_modules/@scope/pkg": {"version": "1.0.0"},
        }
    }
    comps = {c.name: c for c in npm_components(lock)}
    assert comps["react"].runtime is True
    assert comps["vitest"].runtime is False
    assert comps["@scope/pkg"].licence == ""


def test_model_components_and_register() -> None:
    catalogue = {
        "models": [
            {
                "id": "vad",
                "source": {"type": "url", "url": "https://example"},
                "licence": "MIT",
                "files": [],
                "size_mb": 2,
                "loaded": "during_meeting",
                "attribution": "Silero VAD (MIT).",
            }
        ]
    }
    [model] = model_components(catalogue)
    assert model.kind == "model" and model.runtime is True
    register = render_register([model, _c("MIT", name="pydantic")])
    assert "Silero VAD (MIT)." in register
    assert "| pydantic | 1.0 | MIT |" in register


def test_the_engine_and_ollama_models_are_gated_too() -> None:
    catalogue = {
        "models": [],
        "engine": {
            "id": "ollama",
            "source": {"type": "url", "url": "https://github.com/ollama/ollama/releases"},
            "licence": "MIT",
        },
        "llm_models": [
            {
                "id": "gemma4:12b",
                "source": {"type": "ollama", "url": "https://ollama.com/library/gemma4"},
                "licence": "Apache-2.0",
            },
            {"id": "custom:4b", "source": {"type": "ollama", "url": "x"}, "licence": "Custom"},
        ],
    }
    names = {c.name: c.licence for c in model_components(catalogue)}
    assert names == {"ollama": "MIT", "gemma4:12b": "Apache-2.0", "custom:4b": "Custom"}


def test_the_voice_engine_and_every_voice_are_gated_too(policy: Policy) -> None:
    import yaml

    text = (ROOT / "src" / "evra" / "models.yaml").read_text(encoding="utf-8")
    models = {c.name: c for c in model_components(yaml.safe_load(text))}
    ids = ["pocket-tts-int8", "voice-1", "voice-2", "voice-3", "voice-4"]
    assert set(ids) <= models.keys()
    assert [models[i].licence for i in ids] == ["CC-BY-4.0", *["CC0-1.0"] * 4]
    assert all(models[i].attribution and evaluate(models[i], policy) is None for i in ids)


def test_artwork_from_a_font_is_listed_with_its_attribution(policy: Policy) -> None:
    catalogue = {
        "artwork": [
            {
                "id": "yellowtail",
                "used_in": ["src/evra/ui/app.ico"],
                "source": "https://github.com/google/fonts/tree/main/apache/yellowtail",
                "licence": "Apache-2.0",
                "attribution": "The icon lettering is redrawn from Yellowtail (Apache-2.0).",
            }
        ]
    }
    [art] = artwork_components(catalogue)
    assert art.kind == "artwork" and art.runtime is True
    assert evaluate(art, policy) is None
    register = render_register([art, _c("MIT", name="pydantic")], policy)
    assert "## Artwork" in register
    assert (
        "| yellowtail | https://github.com/google/fonts/tree/main/apache/yellowtail |" in register
    )
    assert "redrawn from Yellowtail (Apache-2.0)." in register


def test_the_repo_lists_the_font_behind_the_icon_and_the_wordmark() -> None:
    import yaml

    catalogue = yaml.safe_load((ROOT / "tools" / "artwork.yaml").read_text(encoding="utf-8"))
    used_in = {path for a in catalogue["artwork"] for path in a["used_in"]}
    assert {"src/evra/ui/app.ico", "frontend/src/components/Wordmark.tsx"} <= used_in
    assert all((ROOT / path).is_file() for path in used_in)  # the register never names a lost file
    assert all(art.licence for art in artwork_components(catalogue))


def test_register_shows_overridden_licence(policy: Policy) -> None:
    overridden = Policy(
        allowed_runtime=policy.allowed_runtime,
        allowed_dev_extra=policy.allowed_dev_extra,
        lgpl_allowed=policy.lgpl_allowed,
        aliases=policy.aliases,
        overrides={"python": {"weird": {"licence": "MIT", "source": "https://x"}}, "npm": {}},
    )
    register = render_register([_c("UNKNOWN", name="weird")], overridden)
    assert "| weird | 1.0 | MIT |" in register
    assert "UNKNOWN" not in register


def _binary(folder: Path, name: str, content: bytes) -> Path:
    path = folder / name
    path.write_bytes(b"MZ\x00\x00" + content + b"\x00")
    return path


def test_a_binary_carrying_espeak_ng_is_reported(policy: Policy, tmp_path: Path) -> None:
    dll = _binary(tmp_path, "speech.dll", b"\x00espeak_Initialize\x00ESPEAK_DATA_PATH\x00")
    [(package, path, library)] = scan_native([("some-speech", dll)], policy.native_markers)
    assert (package, path) == ("some-speech", dll)  # one row, however many markers hit
    assert (library.name, library.licence) == ("espeak-ng", "GPL-3.0-or-later")


# Written out here, not read from the policy, so that dropping or misspelling a marker fails.
@pytest.mark.parametrize(
    "marker",
    [
        b"espeak_Initialize",
        b"espeak_ng_",
        b"phonemize_eSpeak",
        b"ESPEAK_DATA_PATH",
        b"The espeak-ng library has not been initialized",
        b"Wrong version of espeak-ng-data",
    ],
)
def test_each_espeak_ng_marker_is_enough_alone(
    policy: Policy, tmp_path: Path, marker: bytes
) -> None:
    dll = _binary(tmp_path, "speech.dll", marker)
    [(_, _, library)] = scan_native([("some-speech", dll)], policy.native_markers)
    assert library.name == "espeak-ng"


@pytest.mark.parametrize(
    "content",
    [b"OfflineSpeakerDiarization", b"has_espeak", b"espeak-ng is no longer used"],
)
def test_the_word_espeak_alone_is_not_espeak_ng(
    policy: Policy, tmp_path: Path, content: bytes
) -> None:
    dll = _binary(tmp_path, "speech.dll", content)
    assert scan_native([("some-speech", dll)], policy.native_markers) == []


def test_a_policy_without_native_markers_has_none(tmp_path: Path) -> None:
    path = tmp_path / "policy.yaml"
    path.write_text("allowed_runtime: [MIT]\nallowed_dev_extra: []\n", encoding="utf-8")
    assert Policy.load(path).native_markers == ()


def test_native_files_finds_the_speech_binaries() -> None:
    found = native_files()
    assert any(n == "sherpa-onnx" and p.name.startswith("_sherpa_onnx") for n, p in found)
    assert any(n == "sherpa-onnx-core" and p.name == "onnxruntime.dll" for n, p in found)
    assert all(p.suffix.lower() in {".dll", ".pyd", ".so"} for _, p in found)
    assert len({p for _, p in found}) == len(found)  # each file once


def _installed(folder: Path, name: str, record: str | None) -> PathDistribution:
    """A dist-info folder as an installer leaves it; `record` is its RECORD file, if any."""
    info = folder / f"{name}-1.0.dist-info"
    info.mkdir()
    (info / "METADATA").write_text(f"Name: {name}\nVersion: 1.0\n", encoding="utf-8")
    if record is not None:
        (info / "RECORD").write_text(record, encoding="utf-8")
    return PathDistribution(info)


def test_what_cannot_be_scanned_is_noted(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _binary(tmp_path, "here.dll", b"")
    dists = [
        _installed(tmp_path, "no-list", None),
        _installed(tmp_path, "half-gone", "here.dll,,\ngone.pyd,,\ngone.py,,\n"),
    ]
    monkeypatch.setattr(importlib.metadata, "distributions", lambda: dists)
    notes: list[str] = []
    assert native_files(notes) == [("half-gone", (tmp_path / "here.dll").resolve())]
    assert notes == [
        "half-gone: listed file gone.pyd is not on disk, so it was not scanned",
        "no-list: no file list, so its files were not scanned",
    ]


def test_the_gate_prints_notes_without_failing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dll = _binary(tmp_path, "speech.dll", b"")

    def files(notes: list[str]) -> list[tuple[str, Path]]:
        notes.append("some-package: no file list, so its files were not scanned")
        return [("some-speech", dll)]

    assert _run_gate(monkeypatch, tmp_path, [], files) == 0
    out = capsys.readouterr().out
    assert "note: some-package: no file list, so its files were not scanned" in out
    assert "0 problems" in out


def _run_gate(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    files: list[tuple[str, Path]],
    finder: Callable[[list[str]], list[tuple[str, Path]]] | None = None,
) -> int:
    """main() with no packages to list and a current register, so only the native scan can fail."""
    register = tmp_path / "register.md"
    register.write_text(render_register([]), encoding="utf-8", newline="\n")
    monkeypatch.setattr(license_gate, "REGISTER", register)
    monkeypatch.setattr(license_gate, "collect", lambda: [])
    monkeypatch.setattr(license_gate, "native_files", finder or (lambda notes: files))
    return license_gate.main([])


def test_the_gate_fails_on_a_marked_binary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dll = _binary(tmp_path, "speech.dll", b"espeak_ng_Synthesize")
    assert _run_gate(monkeypatch, tmp_path, [("some-speech", dll)]) == 1
    out = capsys.readouterr().out
    assert "FAIL native:some-speech speech.dll - contains espeak-ng (GPL-3.0-or-later)" in out
    assert "1 native files, 1 problems" in out


def test_the_gate_passes_a_clean_binary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    dll = _binary(tmp_path, "speech.dll", b"OfflineSpeakerDiarization")
    assert _run_gate(monkeypatch, tmp_path, [("some-speech", dll)]) == 0
    assert "1 native files, 0 problems" in capsys.readouterr().out


def test_the_gate_fails_when_the_scan_finds_no_native_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run_gate(monkeypatch, tmp_path, []) == 1
    assert "FAIL native: no native file found" in capsys.readouterr().out
