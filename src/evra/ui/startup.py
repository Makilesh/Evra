"""Starting with Windows: one value under the user's own Run key, written only by the Settings
switch. The key itself says whether it is on, so it can also be seen and cleared in Windows."""

from __future__ import annotations

import sys
from pathlib import Path

import structlog

from evra.constants import APP_ID, APP_NAME

log = structlog.get_logger(__name__)

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def start_command(executable: str = sys.executable) -> str:
    """Evra in the tray, with no console window."""
    windowed = Path(executable).with_name("pythonw.exe")
    python = windowed if windowed.is_file() else Path(executable)
    return f'"{python}" -m {APP_ID} run --in-tray'


def starts_with_windows(key: str = RUN_KEY) -> bool:
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
            winreg.QueryValueEx(opened, APP_NAME)
    except OSError:
        return False
    return True


def start_with_windows(on: bool, key: str = RUN_KEY) -> bool:
    """True once it is as asked."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as opened:
            if on:
                winreg.SetValueEx(opened, APP_NAME, 0, winreg.REG_SZ, start_command())
            elif starts_with_windows(key):
                winreg.DeleteValue(opened, APP_NAME)
    except OSError as exc:
        log.warning("start_with_windows_not_set", on=on, error=type(exc).__name__)
        return False
    return True
