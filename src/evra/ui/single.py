"""One copy of Evra per data folder. A second one would send reminders twice, and take the first
one's running recording for one that a crash left behind: it shows the first one's window instead,
and ends. Windows' own named objects: no file to go stale, no port."""

from __future__ import annotations

import hashlib
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import structlog

from evra.constants import APP_NAME

log = structlog.get_logger(__name__)

LEAVING_S = 30.0  # a first copy that is closing: how long the second waits for it
_WAIT_OBJECT_0, _WAIT_ABANDONED = 0, 0x80
_EVENT_MODIFY_STATE = 0x0002
_ASFW_ANY = 0xFFFFFFFF


class OnlyCopy:
    """Held while this copy runs. Released when it ends, however it ends."""

    def __init__(self, kernel: Any = None, mutex: Any = None, show: Any = None) -> None:
        self._kernel, self._mutex, self._show = kernel, mutex, show
        self._over = False
        self._watching: threading.Thread | None = None

    def on_second(self, show: Callable[[], None]) -> None:
        """Call `show`, on a thread of its own, each time another copy is started."""
        if self._show is None:
            return

        def watch() -> None:
            while not self._over:
                if self._kernel.WaitForSingleObject(self._show, 500) == _WAIT_OBJECT_0:
                    try:
                        show()
                    except Exception as exc:  # the next start must still be heard
                        log.warning("window_not_shown", error=type(exc).__name__)

        self._watching = threading.Thread(target=watch, name="second-copy", daemon=True)
        self._watching.start()

    def leaving(self) -> None:
        """The window is closed: a copy started now waits for this one to end, then opens."""
        self._over = True
        if self._watching is not None:
            self._watching.join(2.0)
        if self._show is not None:
            self._kernel.CloseHandle(self._show)
            self._show = None

    def release(self) -> None:
        self.leaving()
        if self._mutex is not None:
            self._kernel.ReleaseMutex(self._mutex)
            self._kernel.CloseHandle(self._mutex)
            self._mutex = None


def claim(data_dir: Path, *, leaving_s: float = LEAVING_S) -> OnlyCopy | None:
    """None when another copy runs on this folder: its window was asked to show."""
    if sys.platform != "win32":
        return OnlyCopy()
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    for name in ("CreateMutexW", "CreateEventW", "OpenEventW"):
        getattr(kernel, name).restype = wintypes.HANDLE
    kernel.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.CreateEventW.argtypes = (wintypes.LPVOID, *(wintypes.BOOL,) * 2, wintypes.LPCWSTR)
    kernel.OpenEventW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    for name in ("SetEvent", "CloseHandle", "ReleaseMutex"):
        getattr(kernel, name).argtypes = (wintypes.HANDLE,)
    folder = str(data_dir.resolve()).casefold().encode("utf-8")
    name = f"Local\\{APP_NAME}-{hashlib.sha256(folder).hexdigest()[:16]}"
    mutex = kernel.CreateMutexW(None, False, name)
    if not mutex:
        return OnlyCopy()  # Windows refused: better two copies than none
    mine = (_WAIT_OBJECT_0, _WAIT_ABANDONED)
    waited = 0.0
    while kernel.WaitForSingleObject(mutex, 250) not in mine:
        waited += 0.25
        show = kernel.OpenEventW(_EVENT_MODIFY_STATE, False, f"{name}-show")
        if show:
            # Windows lets only the program in front bring a window to the front, or one it names
            ctypes.windll.user32.AllowSetForegroundWindow(wintypes.DWORD(_ASFW_ANY))
            kernel.SetEvent(show)
            kernel.CloseHandle(show)
        if show or waited >= leaving_s:
            kernel.CloseHandle(mutex)
            return None
    return OnlyCopy(kernel, mutex, kernel.CreateEventW(None, False, False, f"{name}-show"))
