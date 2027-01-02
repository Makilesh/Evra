"""Evra's pywebview window (BUILD.md §4.3). One window, first run or not: on first run the page
shows the welcome inside it, as a card over the app (DECISIONS 2026-12-06). Never start
pywebview's HTTP server (D6)."""

from __future__ import annotations

import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import structlog

from evra.bridge.api import BridgeApi
from evra.bridge.events import EventBus
from evra.config import Theme
from evra.constants import APP_NAME, APP_USER_MODEL_ID
from evra.ui.titlebar import TitleBar
from evra.ui.tray import Tray

log = structlog.get_logger(__name__)

DEV_SERVER_URL = "http://127.0.0.1:5173"
WEB_DIR = Path(__file__).parent / "web"
# The app icon: the E alone below 64 px, the whole name from 64 px up (DECISIONS.md D27).
APP_ICON = Path(__file__).parent / "app.ico"
# The pad (`--pad` in frontend/src/index.css). WebView2 shows this colour until the page paints
# and while the window resizes, so it is the pad of the theme the page opens in.
PAD_LIGHT = "#E7EFDB"
PAD_DARK = "#131A15"
MAIN_SIZE = (1100, 720)
MAIN_MIN_SIZE = (720, 480)
_SWP_NOZORDER, _SWP_NOACTIVATE, _SWP_NOSIZE = 0x0004, 0x0010, 0x0001
_MONITOR_DEFAULTTONEAREST = 2
_PERSONALIZE_KEY = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"


def windows_prefers_dark() -> bool:
    """Windows' app mode (AppsUseLightTheme = 0 is dark): the setting WebView2 reports to the
    page as `prefers-color-scheme`. False when it cannot be read."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _PERSONALIZE_KEY) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
    except OSError:
        return False
    return bool(value == 0)


def centred(
    work: tuple[int, int, int, int], middle: tuple[int, int], size: tuple[int, int]
) -> tuple[int, int]:
    """Where a window of `size` goes to sit centred on `middle`, kept inside `work` (left, top,
    right, bottom: a screen's work area, the taskbar left clear). Too big for it, it keeps the
    work area's top left corner, so its own top and left stay in reach."""
    left, top, right, bottom = work
    width, height = size
    x = max(left, min(middle[0] - width // 2, right - width))
    y = max(top, min(middle[1] - height // 2, bottom - height))
    return x, y


def place_window(window: Any) -> None:
    """Centre the window on its screen before it shows. pywebview asks WinForms to centre its
    windows but makes the form's handle first, so Windows has already put it where it cascades
    new windows, and the ask comes too late. Never shown from here."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    class MonitorInfo(ctypes.Structure):
        _fields_ = (
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        )

    user32 = ctypes.windll.user32
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    user32.MonitorFromWindow.argtypes = (wintypes.HWND, wintypes.DWORD)
    user32.GetMonitorInfoW.argtypes = (wintypes.HMONITOR, ctypes.POINTER(MonitorInfo))
    user32.GetWindowRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    hwnd = int(window.native.Handle.ToInt32())
    box = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(box))
    info = MonitorInfo()
    info.cbSize = ctypes.sizeof(MonitorInfo)
    screen = user32.MonitorFromWindow(hwnd, _MONITOR_DEFAULTTONEAREST)
    if not user32.GetMonitorInfoW(screen, info):
        log.warning("window_not_placed")
        return
    work = info.rcWork
    middle = ((work.left + work.right) // 2, (work.top + work.bottom) // 2)
    size = (box.right - box.left, box.bottom - box.top)
    x, y = centred((work.left, work.top, work.right, work.bottom), middle, size)
    flags = _SWP_NOZORDER | _SWP_NOACTIVATE | _SWP_NOSIZE
    if not user32.SetWindowPos(hwnd, None, x, y, 0, 0, flags):
        log.warning("window_not_placed")


def opens_dark(theme: Theme, *, windows_dark: Callable[[], bool] = windows_prefers_dark) -> bool:
    """The page opens dark: chosen, or Match Windows with Windows in dark mode."""
    return theme == "dark" or (theme == "system" and windows_dark())


def window_background(
    theme: Theme, *, windows_dark: Callable[[], bool] = windows_prefers_dark
) -> str:
    return PAD_DARK if opens_dark(theme, windows_dark=windows_dark) else PAD_LIGHT


def native_handle(window: Any) -> int:
    """The WinForms form's HWND (pywebview's `window.native`), read on the GUI thread."""
    return int(window.native.Handle.ToInt32())


def themed_url(url: str, theme: Theme) -> str:
    """The page reads `#theme=dark` or `#theme=system` before its first paint, so it never
    flashes the wrong theme. Light is the page's default and needs nothing. A fragment, not a
    query: pywebview hands the URL to .NET's System.Uri, which escapes a file URL's "?" into
    the file name."""
    if theme == "light":
        return url
    return urlunsplit(urlsplit(url)._replace(fragment=f"theme={theme}"))


def set_taskbar_identity() -> None:
    """Give the process its own taskbar ID, so Windows shows the window as the app, with the
    app's icon, instead of grouping it under python.exe."""
    if sys.platform != "win32":
        return
    import ctypes

    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)


class UiNotBuiltError(RuntimeError):
    pass


def resolve_ui_url(*, dev: bool, web_dir: Path = WEB_DIR) -> str:
    if dev:
        return DEV_SERVER_URL
    index = web_dir / "index.html"
    if not index.is_file():
        raise UiNotBuiltError(
            f"The UI is not built ({index} is missing). Run: npm --prefix frontend run build"
        )
    return index.resolve().as_uri()


def open_main_window(
    *,
    url: str,
    api: BridgeApi,
    bus: EventBus,
    debug: bool,
    storage_dir: Path,
    theme: Theme,
    webview: Any = None,
    place: Callable[[Any], None] = place_window,
    title_bar: TitleBar | None = None,
    tray: Tray | None = None,
    handle_of: Callable[[Any], int] = native_handle,
) -> None:
    """Open Evra's window and run until it closes. `storage_dir` holds the WebView2 profile
    (D23: never %TEMP%); private mode still wipes it on close. The title bar, when given, takes
    the page's colours as the window shows (the page's own theme from then on). `tray`, when
    given, decides what closing the window does. `webview`,
    `place` and `handle_of` are stand-ins in tests."""
    if webview is None:
        import webview  # here: loads pythonnet/WebView2 only when a window is needed
    from webview.util import is_local_url

    url = themed_url(url, theme)
    if is_local_url(url):
        raise RuntimeError(f"refusing {url!r}: it would start pywebview's HTTP server")
    set_taskbar_identity()
    width, height = MAIN_SIZE
    window = webview.create_window(
        APP_NAME,
        url=url,
        js_api=api,
        width=width,
        height=height,
        min_size=MAIN_MIN_SIZE,
        background_color=window_background(theme, windows_dark=windows_prefers_dark),
        hidden=tray is not None and tray.start_hidden,
    )
    if window is None:
        raise RuntimeError("pywebview did not create a window")

    def put() -> None:
        """Placed as it is shown (on the GUI thread); one that can't be placed still opens,
        where Windows put it."""
        try:
            place(window)
        except Exception as exc:
            log.warning("window_not_placed", error=type(exc).__name__)
        if title_bar is None:
            return
        try:
            title_bar.show(dark=opens_dark(theme))
            title_bar.attach(handle_of(window))
        except Exception as exc:
            log.warning("title_bar_not_coloured", error=type(exc).__name__)

    window.events.before_show += put
    if tray is not None:
        tray.attach(window, APP_ICON)
    bus.attach(window)
    storage_dir.mkdir(parents=True, exist_ok=True)
    # The page is one file and reads no other (its Content Security Policy allows none): no
    # --allow-file-access-from-files, so nothing the page shows can read the PC's files.
    webview.settings["ALLOW_FILE_URLS"] = False
    # pywebview 6.2.1 documents icon= as GTK and Qt only, but its WinForms window loads it too.
    webview.start(debug=debug, private_mode=True, storage_path=str(storage_dir), icon=str(APP_ICON))
