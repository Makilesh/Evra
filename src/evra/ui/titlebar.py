"""The window's title bar in the page's own colours, so the strip above the page is not Windows'
grey (Windows 11, build 22000 and later: DwmSetWindowAttribute's caption, text and border colours).

The page tells Python each time it turns light or dark (`BridgeApi.set_title_bar`); the window
paints the opening theme as it shows, before the page has loaded. Measured in
`spikes/title_bar_colour.py`: S_OK from the GUI thread and from any other; Windows can't read the
colours back. An older Windows refuses them and keeps its own title bar.
"""

from __future__ import annotations

import sys
import threading
from collections.abc import Callable

import structlog

log = structlog.get_logger(__name__)

DWMWA_BORDER_COLOR = 34
DWMWA_CAPTION_COLOR = 35
DWMWA_TEXT_COLOR = 36

# The pad and the ink of each theme (`--pad`, `--ink` in frontend/src/index.css).
DAY = ("#E7EFDB", "#16231A")
NIGHT = ("#131A15", "#E3EADB")


def colorref(hex_colour: str) -> int:
    """A colour, "#RRGGBB", as Windows' COLORREF: 0x00BBGGRR."""
    red, green, blue = (int(hex_colour[i : i + 2], 16) for i in (1, 3, 5))
    return red | green << 8 | blue << 16


def dwm_set(hwnd: int, attribute: int, value: int) -> int:
    """DwmSetWindowAttribute with a 4-byte value: its HRESULT (0 is S_OK); -1 off Windows."""
    if sys.platform != "win32":
        return -1
    import ctypes
    from ctypes import wintypes

    data = wintypes.DWORD(value)
    result: int = ctypes.windll.dwmapi.DwmSetWindowAttribute(
        wintypes.HWND(hwnd), attribute, ctypes.byref(data), ctypes.sizeof(data)
    )
    return result


class TitleBar:
    """The window's title bar: light or dark as the page is, painted once there is a window."""

    def __init__(self, *, set_attribute: Callable[[int, int, int], int] = dwm_set) -> None:
        self._set = set_attribute
        self._lock = threading.Lock()
        self._hwnd: int | None = None
        self._dark: bool | None = None

    def attach(self, hwnd: int) -> None:
        """The window, as it shows: painted at once in the theme it was told, if any."""
        with self._lock:
            self._hwnd = hwnd
            if self._dark is not None:
                self._paint()

    def show(self, *, dark: bool) -> bool:
        """The page is dark (or light): True once the title bar is too. With no window yet, the
        theme is kept for it."""
        with self._lock:
            self._dark = dark
            return self._hwnd is not None and self._paint()

    def _paint(self) -> bool:
        assert self._hwnd is not None and self._dark is not None
        caption, text = NIGHT if self._dark else DAY
        results = [
            self._set(self._hwnd, DWMWA_CAPTION_COLOR, colorref(caption)),
            self._set(self._hwnd, DWMWA_TEXT_COLOR, colorref(text)),
            self._set(self._hwnd, DWMWA_BORDER_COLOR, colorref(caption)),
        ]
        if any(result != 0 for result in results):
            log.info("title_bar_not_coloured", results=results)
            return False
        return True
