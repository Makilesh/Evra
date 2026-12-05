"""Evra's pywebview windows (BUILD.md §4.3): on first run the welcome window, then the main
window. Never start pywebview's HTTP server (D6)."""

from __future__ import annotations

import contextlib
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlencode, urlsplit, urlunsplit

import structlog

from evra.bridge.api import BridgeApi
from evra.bridge.events import EventBus
from evra.config import Theme
from evra.constants import APP_NAME

log = structlog.get_logger(__name__)

DEV_SERVER_URL = "http://127.0.0.1:5173"
WEB_DIR = Path(__file__).parent / "web"
# The pad (`--pad` in frontend/src/index.css). WebView2 shows this colour until the page paints
# and while the window resizes, so it is the pad of the theme the page opens in.
PAD_LIGHT = "#E7EFDB"
PAD_DARK = "#131A15"
# The rail's green (`--chip`): the welcome window opens on it, as its cover is drawn in it.
CHIP_LIGHT = "#CDDCBD"
CHIP_DARK = "#1B251D"
MAIN_SIZE = (1100, 720)
MAIN_MIN_SIZE = (720, 480)
# Smaller than the main window and fixed, so it reads as a window of its own (DESIGN.md, Welcome).
WELCOME_SIZE = (920, 620)
# How long the main window may take to load before it is shown anyway: its page paints first.
MAIN_LOAD_WAIT_S = 10.0
MAIN_READY_WAIT_S = 2.0

WindowKind = Literal["main", "welcome"]
# Places a window before it shows (place_window; a stand-in in tests): place(window, size, near).
Place = Callable[[Any, "tuple[int, int] | None", Any], None]
_SWP_NOZORDER, _SWP_NOACTIVATE = 0x0004, 0x0010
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


def place_window(window: Any, size: tuple[int, int] | None = None, near: Any = None) -> None:
    """Centre a window on its screen before it shows, or on the window `near` (the welcome
    window, which the owner may have dragged to another screen). pywebview asks WinForms to
    centre its windows but makes the form's handle first, so Windows has already put it where
    it cascades new windows, and the ask comes too late. `size` gives a frameless window its
    size back: pywebview sizes the form with Windows' frame on, then takes the frame off, and
    WinForms keeps what was inside (905 by 583 for 920 by 620 at 150%). In this screen's
    pixels, as pywebview's own resize (GetDpiForWindow); never shown from here."""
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
    width, height = box.right - box.left, box.bottom - box.top
    if size is not None:
        scale = user32.GetDpiForWindow(hwnd) / 96
        width, height = int(size[0] * scale), int(size[1] * scale)
    anchor = int(near.native.Handle.ToInt32()) if near is not None else hwnd
    info = MonitorInfo()
    info.cbSize = ctypes.sizeof(MonitorInfo)
    screen = user32.MonitorFromWindow(anchor, _MONITOR_DEFAULTTONEAREST)
    if not user32.GetMonitorInfoW(screen, info):
        log.warning("window_not_placed")
        return
    work = info.rcWork
    if near is not None:
        user32.GetWindowRect(anchor, ctypes.byref(box))
        middle = ((box.left + box.right) // 2, (box.top + box.bottom) // 2)
    else:
        middle = ((work.left + work.right) // 2, (work.top + work.bottom) // 2)
    area = (work.left, work.top, work.right, work.bottom)
    x, y = centred(area, middle, (width, height))
    if not user32.SetWindowPos(hwnd, None, x, y, width, height, _SWP_NOZORDER | _SWP_NOACTIVATE):
        log.warning("window_not_placed")


def window_background(
    theme: Theme,
    *,
    windows_dark: Callable[[], bool] = windows_prefers_dark,
    kind: WindowKind = "main",
) -> str:
    dark = theme == "dark" or (theme == "system" and windows_dark())
    if kind == "welcome":
        return CHIP_DARK if dark else CHIP_LIGHT
    return PAD_DARK if dark else PAD_LIGHT


def themed_url(url: str, theme: Theme, *, kind: WindowKind = "main") -> str:
    """The page reads `#theme=dark` or `#theme=system`, and `window=welcome`, before its first
    paint, so it never flashes the wrong theme or the wrong window. Light and the main window
    are the page's defaults and need nothing. A fragment, not a query: pywebview hands the URL
    to .NET's System.Uri, which escapes a file URL's "?" into the file name."""
    params: dict[str, str] = {"theme": theme} if theme != "light" else {}
    if kind == "welcome":
        params["window"] = "welcome"
    if not params:
        return url
    return urlunsplit(urlsplit(url)._replace(fragment=urlencode(params)))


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


class AppWindows:
    """Evra's windows (DECISIONS 2026-12-05, "A welcome window opens first"). Until setup is
    behind the owner, the welcome window opens instead of the main one: frameless, fixed and
    smaller, as other apps' first-run windows are. Its end opens the main window and then
    closes it, so the app runs on; closing it first ends the app, as closing the main window
    does. Bridge calls land here on their own threads."""

    def __init__(
        self, *, theme: Callable[[], Theme], webview: Any = None, place: Place = place_window
    ) -> None:
        self._theme = theme  # the theme now: the welcome window may have changed it
        self._module = webview  # pywebview, imported on first use; a stand-in in tests
        self._place = place
        self._lock = threading.Lock()
        self._url = ""
        self._api: BridgeApi | None = None
        self._bus: EventBus | None = None
        self._welcome: Any = None
        self._main: Any = None
        self._opening = False
        self._main_ready = threading.Event()

    def open(
        self,
        *,
        url: str,
        api: BridgeApi,
        bus: EventBus,
        debug: bool,
        storage_dir: Path,
        theme: Theme,
        first_run: bool,
    ) -> None:
        """Open the first window and run until the last window closes. `storage_dir` holds the
        WebView2 profile (D23: never %TEMP%); private mode still wipes it on close."""
        webview = self._webview()
        self._url, self._api, self._bus = url, api, bus
        kind: WindowKind = "welcome" if first_run else "main"
        window = self._create(kind, theme)
        size = WELCOME_SIZE if first_run else None
        # before_show runs on the GUI thread between making the form and showing it
        window.events.before_show += lambda: self._put(window, size, None)
        with self._lock:
            if first_run:
                self._welcome = window
            else:
                self._main = window
        if first_run:  # however it closes (its button, Alt+F4, the swap), it is gone
            window.events.closed += self._forget_welcome
        bus.attach(window)
        storage_dir.mkdir(parents=True, exist_ok=True)
        webview.start(debug=debug, private_mode=True, storage_path=str(storage_dir))

    def open_main(self) -> bool:
        """The welcome window is done: open the main window and close the welcome window once
        it shows. Returns at once; False when there is no welcome window to leave."""
        with self._lock:
            welcome = self._welcome
            if welcome is None or self._main is not None or self._opening:
                return False
            self._opening = True
        threading.Thread(target=self._swap, args=(welcome,), name="open-main", daemon=True).start()
        return True

    def main_ready(self) -> None:
        """The main window's page has drawn the app: it can be shown."""
        self._main_ready.set()

    def minimize(self) -> bool:
        """The welcome window's own minimise button (it has no frame of Windows')."""
        window = self._welcome
        if window is None:
            return False
        window.minimize()
        return True

    def close(self) -> bool:
        """The welcome window's own close button: with no other window open, Evra closes."""
        with self._lock:
            window, self._welcome = self._welcome, None
        if window is None:
            return False
        window.destroy()
        return True

    def _forget_welcome(self) -> None:
        with self._lock:
            self._welcome = None

    def _put(self, window: Any, size: tuple[int, int] | None, near: Any) -> None:
        """Place a window; one that can't be placed still opens, where Windows put it."""
        try:
            self._place(window, size, near)
        except Exception as exc:
            log.warning("window_not_placed", error=type(exc).__name__)

    def _swap(self, welcome: Any) -> None:
        """Open the main window hidden, show it once its page has drawn the app, then close
        the welcome window. If the welcome window closed meanwhile, Evra was closed: the main
        window closes too, so no hidden window keeps the app running."""
        main: Any = None
        try:
            self._main_ready.clear()  # only the new window's page may say it is ready
            main = self._create("main", self._theme(), hidden=True)
            if not main.events.loaded.wait(MAIN_LOAD_WAIT_S):
                log.warning("main_window_slow", waited_s=MAIN_LOAD_WAIT_S)
            self._main_ready.wait(MAIN_READY_WAIT_S)
            if self._welcome is welcome:
                # made while pywebview runs, it was shown and hidden at once: placed while hidden,
                # it opens where the welcome window is
                self._put(main, None, welcome)
                main.show()
        except Exception as exc:  # the welcome window stays, and says it couldn't open
            log.exception("main_window_not_opened", error=type(exc).__name__)
            if main is not None:  # never left hidden, keeping a closed Evra running
                with contextlib.suppress(Exception):
                    main.destroy()
            with self._lock:
                self._opening = False
            if self._bus is not None:
                self._bus.emit("window.failed", {})
            return
        with self._lock:
            closed = self._welcome is not welcome
            if not closed:
                self._main, self._welcome = main, None
            self._opening = False
        if closed:
            main.destroy()
            return
        if self._bus is not None:
            self._bus.attach(main)
        welcome.destroy()

    def _create(self, kind: WindowKind, theme: Theme, *, hidden: bool = False) -> Any:
        from webview.util import is_local_url

        url = themed_url(self._url, theme, kind=kind)
        if is_local_url(url):
            raise RuntimeError(f"refusing {url!r}: it would start pywebview's HTTP server")
        background = window_background(theme, windows_dark=windows_prefers_dark, kind=kind)
        if kind == "welcome":
            width, height = WELCOME_SIZE
            window = self._webview().create_window(
                APP_NAME,
                url=url,
                js_api=self._api,
                width=width,
                height=height,
                resizable=False,
                frameless=True,
                easy_drag=False,  # dragged by its cover, its rail's head and its top strip
                background_color=background,
            )
        else:
            width, height = MAIN_SIZE
            window = self._webview().create_window(
                APP_NAME,
                url=url,
                js_api=self._api,
                width=width,
                height=height,
                min_size=MAIN_MIN_SIZE,
                hidden=hidden,
                background_color=background,
            )
        if window is None:
            raise RuntimeError("pywebview did not create a window")
        return window

    def _webview(self) -> Any:
        if self._module is None:
            import webview  # here: loads pythonnet/WebView2 only when a window is needed

            self._module = webview
        return self._module


def open_windows(
    *,
    url: str,
    api: BridgeApi,
    bus: EventBus,
    debug: bool,
    storage_dir: Path,
    theme: Theme,
    windows: AppWindows,
    first_run: bool,
) -> None:
    """Open Evra's first window (the welcome window on first run) and run until the last one
    closes."""
    windows.open(
        url=url,
        api=api,
        bus=bus,
        debug=debug,
        storage_dir=storage_dir,
        theme=theme,
        first_run=first_run,
    )
