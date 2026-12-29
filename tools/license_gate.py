"""Licence gate (BUILD.md §9.2): Python + npm packages, models and artwork; writes
THIRD_PARTY_LICENSES.md.

It also looks inside the native binaries the Python packages install, since a wheel's label says
nothing about what was linked into them. Only libraries with markers in the policy are found.

Usage:
    uv run python tools/license_gate.py                    # check (CI and tools/check.py)
    uv run python tools/license_gate.py --write-register   # regenerate THIRD_PARTY_LICENSES.md
"""

from __future__ import annotations

import argparse
import csv
import importlib.metadata
import json
import re
import shutil
import subprocess
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import yaml

ROOT = Path(__file__).resolve().parents[1]
REGISTER = ROOT / "THIRD_PARTY_LICENSES.md"
Kind = Literal["python", "npm", "model", "artwork"]
NATIVE_SUFFIXES = frozenset({".dll", ".pyd", ".so"})


@dataclass(frozen=True)
class Component:
    kind: Kind
    name: str
    version: str
    licence: str
    runtime: bool
    attribution: str = ""


@dataclass(frozen=True)
class NativeLibrary:
    """A library no shipped binary may hold, and the strings only its own code leaves in one."""

    name: str
    licence: str
    markers: tuple[bytes, ...]


@dataclass(frozen=True)
class Policy:
    allowed_runtime: frozenset[str]
    allowed_dev_extra: frozenset[str]
    lgpl_allowed: Mapping[str, str]
    aliases: Mapping[str, str]
    overrides: Mapping[str, Mapping[str, Mapping[str, str]]] = field(default_factory=dict)
    native_markers: tuple[NativeLibrary, ...] = ()

    @classmethod
    def load(cls, path: Path) -> Policy:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls(
            allowed_runtime=frozenset(raw["allowed_runtime"]),
            allowed_dev_extra=frozenset(raw["allowed_dev_extra"]),
            lgpl_allowed=dict(raw.get("lgpl_allowed") or {}),
            aliases=dict(raw.get("aliases") or {}),
            overrides={k: dict(v or {}) for k, v in (raw.get("overrides") or {}).items()},
            native_markers=tuple(
                NativeLibrary(
                    name, str(entry["licence"]), tuple(m.encode("ascii") for m in entry["markers"])
                )
                for name, entry in (raw.get("native_markers") or {}).items()
            ),
        )


def _normalise_name(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


class _ParseError(ValueError):
    pass


def _tokenise(expression: str, aliases: Mapping[str, str]) -> list[str]:
    # Replace free-text aliases first: some contain parentheses, e.g. "ISC License (ISCL)".
    for alias in sorted(aliases, key=len, reverse=True):
        expression = expression.replace(alias, aliases[alias])
    parts = re.split(r"(\(|\)|;|\s+AND\s+|\s+OR\s+)", expression)
    tokens: list[str] = []
    for part in (p.strip() for p in parts):
        if part:
            tokens.append("AND" if part == ";" else part)
    return tokens


def licence_ok(expression: str, allowed: frozenset[str], aliases: Mapping[str, str]) -> bool:
    """Evaluate an SPDX-style expression (AND binds tighter than OR; ';' means AND).

    Fails closed: anything that does not parse is not allowed.
    """
    expression = expression.strip()
    if not expression:
        return False
    if aliases.get(expression, expression) in allowed:
        return True
    tokens = _tokenise(expression, aliases)
    pos = 0

    def peek() -> str | None:
        return tokens[pos] if pos < len(tokens) else None

    def take() -> str:
        nonlocal pos
        if pos >= len(tokens):
            raise _ParseError("unexpected end")
        pos += 1
        return tokens[pos - 1]

    def atom() -> bool:
        token = take()
        if token == "(":
            value = either()
            if take() != ")":
                raise _ParseError("expected )")
            return value
        if token in {")", "AND", "OR"}:
            raise _ParseError(f"unexpected {token}")
        return token in allowed

    def both() -> bool:
        value = atom()
        while peek() == "AND":
            take()
            value = atom() and value  # evaluate both sides so parse errors surface
        return value

    def either() -> bool:
        value = both()
        while peek() == "OR":
            take()
            value = both() or value
        return value

    try:
        result = either()
    except _ParseError:
        return False
    return result and pos == len(tokens)


def effective_licence(component: Component, policy: Policy) -> str:
    override = policy.overrides.get(component.kind, {}).get(component.name)
    return override["licence"] if override else component.licence


def evaluate(component: Component, policy: Policy) -> str | None:
    licence = effective_licence(component, policy)
    if "LGPL" in licence.upper() and component.name in policy.lgpl_allowed:
        return None
    allowed = policy.allowed_runtime
    if not component.runtime:
        allowed = allowed | policy.allowed_dev_extra
    if licence_ok(licence, allowed, policy.aliases):
        return None
    use = "runtime" if component.runtime else "dev"
    return f"licence {licence!r} is not allowed for {use} use"


def python_components(pip_licenses_json: str, runtime_names: set[str]) -> list[Component]:
    runtime = {_normalise_name(n) for n in runtime_names}
    out: list[Component] = []
    for row in json.loads(pip_licenses_json):
        name = _normalise_name(row["Name"])
        out.append(Component("python", name, row["Version"], row["License"], name in runtime))
    return out


def npm_components(lock: Mapping[str, Any]) -> list[Component]:
    out: list[Component] = []
    for key, meta in lock.get("packages", {}).items():
        if not key.startswith("node_modules/"):
            continue
        name = key.rsplit("node_modules/", 1)[1]
        licence = meta.get("license", "")
        if isinstance(licence, dict):  # very old package.json style {"type": "MIT"}
            licence = str(licence.get("type", ""))
        out.append(
            Component("npm", name, str(meta.get("version", "")), str(licence), not meta.get("dev"))
        )
    return out


def model_components(catalogue: Mapping[str, Any]) -> list[Component]:
    """Everything Evra downloads: the speech models, its speaking voices and their engine, the AI
    engine (Ollama's official build, for a PC without Ollama) and the Ollama models first-run
    setup may pull."""
    entries = [*(catalogue.get("models") or []), *(catalogue.get("llm_models") or [])]
    if speech := catalogue.get("speech_output"):
        entries += [speech["engine"], *speech["voices"]]
    if catalogue.get("engine"):
        entries.append(catalogue["engine"])
    return [
        Component(
            "model",
            str(m["id"]),
            str(m.get("source", {}).get("repo") or m.get("source", {}).get("url", "")),
            str(m["licence"]),
            True,
            str(m.get("attribution", "")),
        )
        for m in entries
    ]


def artwork_components(catalogue: Mapping[str, Any]) -> list[Component]:
    """Third-party work inside Evra's own artwork (tools/artwork.yaml), such as the font the app
    icon's lettering is redrawn from. Listed like a model: its source, licence and attribution."""
    return [
        Component(
            "artwork",
            str(a["id"]),
            str(a["source"]),
            str(a["licence"]),
            True,
            str(a.get("attribution", "")),
        )
        for a in catalogue.get("artwork") or []
    ]


def native_files(notes: list[str] | None = None) -> list[tuple[str, Path]]:
    """(package, path) of every native binary an installed Python package lists as its file.

    What could not be scanned is added to `notes`, one line each. RECORD is read directly because
    `Distribution.files` silently drops listed files that are missing.
    """
    found: dict[Path, str] = {}
    skipped: set[str] = set()
    for dist in importlib.metadata.distributions():
        name = _normalise_name(dist.metadata["Name"])
        record = dist.read_text("RECORD")
        files: list[str]
        if record is not None:
            files = [row[0] for row in csv.reader(record.splitlines()) if row]
        elif dist.files is not None:  # an egg-info install
            files = [str(file) for file in dist.files]
        else:
            skipped.add(f"{name}: no file list, so its files were not scanned")
            continue
        for file in files:
            if Path(file).suffix.lower() not in NATIVE_SUFFIXES:
                continue
            path = Path(str(dist.locate_file(file))).resolve()
            if path.is_file():
                found[path] = name
            else:
                skipped.add(f"{name}: listed file {file} is not on disk, so it was not scanned")
    if notes is not None:
        notes += sorted(skipped)
    return sorted((name, path) for path, name in found.items())


def scan_native(
    files: Sequence[tuple[str, Path]], libraries: Sequence[NativeLibrary]
) -> list[tuple[str, Path, NativeLibrary]]:
    """One row per file and library whose markers the file's bytes hold."""
    hits: list[tuple[str, Path, NativeLibrary]] = []
    for package, path in files:
        data = path.read_bytes()
        hits += [(package, path, lib) for lib in libraries if any(m in data for m in lib.markers)]
    return hits


def render_register(components: Sequence[Component], policy: Policy | None = None) -> str:
    lines = [
        "# Third-party licences",
        "",
        "Generated by `tools/license_gate.py --write-register`. Do not edit by hand.",
        "",
    ]
    sections: tuple[tuple[Kind, str], ...] = (
        ("model", "Models"),
        ("python", "Python packages"),
        ("npm", "npm packages"),
        ("artwork", "Artwork"),
    )

    def licence(c: Component) -> str:
        return effective_licence(c, policy) if policy else c.licence

    for kind, title in sections:
        rows = sorted((c for c in components if c.kind == kind and c.runtime), key=lambda c: c.name)
        if not rows:
            continue
        lines += [f"## {title}", ""]
        if kind in ("model", "artwork"):
            head = "Model" if kind == "model" else "Artwork"
            lines += [f"| {head} | Source | Licence | Attribution |", "| --- | --- | --- | --- |"]
            lines += [f"| {c.name} | {c.version} | {licence(c)} | {c.attribution} |" for c in rows]
        else:
            lines += ["| Package | Version | Licence |", "| --- | --- | --- |"]
            lines += [f"| {c.name} | {c.version} | {licence(c)} |" for c in rows]
        lines.append("")
    return "\n".join(lines)


def _run(argv: list[str]) -> str:
    return subprocess.run(argv, check=True, capture_output=True, text=True, cwd=ROOT).stdout


def _runtime_python_names() -> set[str]:
    uv = shutil.which("uv") or "uv"
    text = _run(
        [
            uv,
            "export",
            "--no-dev",
            "--no-hashes",
            "--no-emit-project",
            "--format",
            "requirements-txt",
        ]
    )
    names = set()
    for line in text.splitlines():
        match = re.match(r"^([A-Za-z0-9_.-]+)==", line.strip())
        if match:
            names.add(match.group(1))
    return names


def collect(root: Path = ROOT) -> list[Component]:
    pip_json = _run([sys.executable, "-m", "piplicenses", "--format=json", "--from=mixed"])
    comps = python_components(pip_json, _runtime_python_names())
    lock_file = root / "frontend" / "package-lock.json"
    if lock_file.exists():
        comps += npm_components(json.loads(lock_file.read_text(encoding="utf-8")))
    catalogue = (
        yaml.safe_load((root / "src" / "evra" / "models.yaml").read_text(encoding="utf-8")) or {}
    )
    comps += model_components(catalogue)
    artwork = root / "tools" / "artwork.yaml"
    if artwork.exists():
        comps += artwork_components(yaml.safe_load(artwork.read_text(encoding="utf-8")) or {})
    return comps


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write-register", action="store_true")
    args = parser.parse_args(argv)

    policy = Policy.load(ROOT / "tools" / "license_policy.yaml")
    comps = [c for c in collect() if c.name != "evra"]
    failures = [(c, r) for c in comps if (r := evaluate(c, policy)) is not None]
    for comp, reason in failures:
        print(f"FAIL {comp.kind}:{comp.name} {comp.version} - {reason}")

    register = render_register(comps, policy)
    if args.write_register:
        REGISTER.write_text(register, encoding="utf-8", newline="\n")
        print(f"wrote {REGISTER.name}")
    elif not REGISTER.exists() or REGISTER.read_text(encoding="utf-8") != register:
        print("FAIL THIRD_PARTY_LICENSES.md is stale: run tools/license_gate.py --write-register")
        failures.append((Component("python", "register", "", "", False), "stale"))

    notes: list[str] = []
    binaries = native_files(notes)
    for note in notes:
        print(f"note: {note}")
    hits = scan_native(binaries, policy.native_markers)
    for package, path, library in hits:
        print(f"FAIL native:{package} {path.name} - contains {library.name} ({library.licence})")
    problems = len(failures) + len(hits)
    if not binaries:  # numpy alone has several, so an empty list means the scan is broken
        print("FAIL native: no native file found in the installed packages, so nothing was scanned")
        problems += 1

    print(
        f"licence gate: {len(comps)} components, {len(binaries)} native files, {problems} problems"
    )
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
