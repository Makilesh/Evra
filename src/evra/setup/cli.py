"""`evra setup`: first-run setup from a terminal. Without a choice it looks at the PC and lists
the setups; with one (`evra setup light`) it downloads and checks it, as the window does."""

from __future__ import annotations

import argparse
import math
import sys
import threading
from collections.abc import Callable, Mapping
from typing import Any

from evra.config import Settings, load_settings, save_settings
from evra.constants import APP_NAME
from evra.logging_setup import configure_logging
from evra.paths import AppPaths
from evra.setup.catalog import load
from evra.setup.engine import engine_for
from evra.setup.recommend import TRANSCRIPTS
from evra.setup.service import SetupService

MB = 1_000_000
STEP_NAMES = {
    "speech": "speech models",
    "engine": "AI engine",
    "note_model": "note model",
    "embedding_model": "search model",
    "check": "check",
}


def _gb(mb: int) -> str:
    """Decimal GB, as models are published and disks sold: "9.9 GB", "165 GB"."""
    return f"{mb / 1000:.0f} GB" if mb >= 100_000 else f"{mb / 1000:.1f} GB"


def _memory_gb(ram_mb: int) -> int:
    """Memory as sold: Windows reports a little less than the 16 or 32 GB on the box."""
    return math.ceil(ram_mb / 1024 / 2) * 2


def describe(found: Mapping[str, Any]) -> list[str]:
    """The check as lines: the PC, the engine, then each setup."""
    pc, engine = found["pc"], found["engine"]
    card = f"{pc['gpu']} ({pc['gpu_mb'] / 1024:.0f} GB)" if pc["gpu"] else "no graphics card for AI"
    lines = [
        f"This PC: {card}, {_memory_gb(pc['ram_mb'])} GB memory, {_gb(pc['free_mb'])} free on disk",
    ]
    if engine["kind"] == "external":
        lines.append(f"AI engine: Ollama {engine['found']}, already on this PC")
    elif engine["available"]:
        lines.append(f"AI engine: {APP_NAME}'s own copy of Ollama")
        if engine["installed"] and not engine["found"]:
            lines.append("  (Ollama is installed here but not running: start it and look again")
            lines.append(f"  to use it instead of a copy of {APP_NAME}'s own)")
        elif engine["found"]:
            lines.append(f"  (the Ollama here, {engine['found']}, is older than {APP_NAME} needs)")
    else:
        lines.append("AI engine: none for this kind of PC; transcripts only")
    lines.append("")
    for option in found["options"]:
        mark = "*" if option["id"] == found["recommended"] else " "
        if option["id"] == TRANSCRIPTS:
            where = "recordings and transcripts, no AI notes"
        elif option["runs_on"] == "gpu":
            where = f"{option['note_model']} on the graphics card"
        elif option["runs_on"] == "cpu":
            where = f"{option['note_model']} on the processor (notes take minutes)"
        else:
            where = f"{option['note_model']}: too much for this PC"
        disk = "" if option["fits_disk"] else ", not enough disk space"
        lines.append(
            f"{mark} {option['id']:<12} {where}; downloads {_gb(option['download_mb'])}{disk}"
        )
    return lines


class Printer:
    """The service's events as lines: each step as it starts and ends, bytes now and then."""

    def __init__(self, write: Callable[[str], None]) -> None:
        self._write = write
        self._states: dict[str, str] = {}
        self._lock = threading.Lock()

    def __call__(self, name: str, payload: Mapping[str, Any]) -> None:
        with self._lock:
            if name == "setup.progress" and payload["total"]:
                done, total = payload["done"], payload["total"]
                self._write(f"  {done / MB:,.0f} of {total / MB:,.0f} MB ({done / total:.0%})")
            elif name == "setup.state":
                for step in payload["steps"]:
                    if self._states.get(step["id"]) != step["state"]:
                        self._states[step["id"]] = step["state"]
                        label = STEP_NAMES.get(step["kind"], step["kind"])
                        if step["model"]:
                            label += f" {step['model']}"
                        if step["state"] != "waiting":
                            self._write(f"{label}: {step['state']}")


def setup_command(args: argparse.Namespace, paths: AppPaths) -> int:
    paths.ensure()
    configure_logging(paths.log_dir, debug=False)
    catalog = load()
    engine = engine_for(paths, catalog.engine.release)
    held = {"settings": load_settings(paths.settings_file)}

    def change(edit: Callable[[Settings], Settings]) -> bool:
        held["settings"] = edit(load_settings(paths.settings_file))
        try:
            save_settings(paths.settings_file, held["settings"])
        except OSError:
            return False
        return True

    service = SetupService(
        paths=paths,
        catalog=catalog,
        engine=engine,
        settings=lambda: held["settings"],
        change_settings=change,
        emit=Printer(lambda line: print(line, flush=True)),
    )
    try:
        found = service.check()
        for line in describe(found):
            print(line)
        if not args.profile:
            print(f"\nTo set one up: evra setup {found['recommended']}")
            return 0
        started = service.start(args.profile)
        if not started["ok"]:
            print(f"Not started: {started['reason']}", file=sys.stderr)
            return 2
        try:
            while not service.wait(0.5):
                pass
        except KeyboardInterrupt:
            service.stop()
            service.wait(30)
        run = service.state()["run"]
        if run["state"] == "done":
            notes = run["result"].get("notes") or {}
            print(
                f"Set up: {args.profile}"
                + (f", note model on the {notes['place']}" if notes else "")
            )
            if lighter := run["result"].get("lighter"):
                print(f"Notes may be slow here; a lighter setup: evra setup {lighter}")
            return 0
        print(
            f"Setup {run['state']}" + (f": {run['failure']}" if run["failure"] else ""),
            file=sys.stderr,
        )
        return 1
    finally:
        engine.stop()
