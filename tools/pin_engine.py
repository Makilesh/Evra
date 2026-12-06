"""Pin a release of Ollama for Evra's own copy (`evra.setup.install`): write its manifest.

    uv run python tools/pin_engine.py 0.34.4 [--zip PATH]

Gets the release's Windows zip (or takes a copy already downloaded), checks it against the
SHA-256 GitHub publishes for it, and writes `src/evra/setup/manifests/ollama-windows-amd64-
<version>.json`: where each file sits in the zip and its SHA-256, which Evra checks every file it
fetches against. Then point `engine:` in `src/evra/models.yaml` at it, check that every model the
profiles name runs on that version, and re-run the engine spikes and the note bake-off.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import urllib.request
from collections.abc import Sequence
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from evra.modelstore import http_fetch, sha256_of  # noqa: E402
from evra.setup.install import (  # noqa: E402
    GROUPS,
    MANIFESTS,
    release_from_zip,
    write_release,
)

ASSET = "ollama-windows-amd64.zip"
API = "https://api.github.com/repos/ollama/ollama/releases/tags/v{version}"
SCRATCH = ROOT / "private" / "scratch" / "engine-pin"


def published(version: str) -> dict[str, Any]:
    """The release asset as GitHub lists it: its URL, size and digest."""
    request = urllib.request.Request(
        API.format(version=version), headers={"Accept": "application/vnd.github+json"}
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        release = json.load(response)
    asset: dict[str, Any] = next(a for a in release["assets"] if a["name"] == ASSET)
    return asset


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Pin an Ollama release for Evra's own copy")
    parser.add_argument("version", help="e.g. 0.34.4")
    parser.add_argument("--zip", type=Path, default=None, help="a copy already downloaded")
    args = parser.parse_args(argv)

    asset = published(args.version)
    digest = str(asset["digest"]).removeprefix("sha256:")
    zip_path: Path = args.zip or SCRATCH / f"ollama-windows-amd64-{args.version}.zip"
    if not zip_path.is_file():
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        print(f"downloading {asset['size'] / 1e6:.0f} MB to {zip_path}", flush=True)
        http_fetch(str(asset["browser_download_url"]), zip_path)
    if zip_path.stat().st_size != int(asset["size"]) or sha256_of(zip_path) != digest:
        print("the zip does not match the digest GitHub publishes: not pinned", file=sys.stderr)
        return 1

    release = release_from_zip(
        zip_path, version=args.version, url=str(asset["browser_download_url"]), sha256=digest
    )
    out = MANIFESTS / f"ollama-windows-amd64-{args.version}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    write_release(release, out)
    print(f"wrote {out.relative_to(ROOT).as_posix()}: {len(release.files)} files")
    for group in GROUPS:
        files = [f for f in release.files if f.group == group]
        packed, size = sum(f.packed for f in files), sum(f.size for f in files)
        print(
            f"  {group:9} {len(files):3} files {packed / 1e6:8.1f} MB to fetch {size / 1e6:8.1f} MB"
        )
    check = hashlib.sha256(out.read_bytes()).hexdigest()[:12]
    print(
        f"manifest sha256 {check}; now set engine.version: {args.version} in src/evra/models.yaml"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
