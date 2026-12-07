import re
import struct
import sys
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from webview.util import is_local_url

from evra.bridge.events import EventBus
from evra.config import Theme
from evra.paths import REPO_ROOT
from evra.ui.titlebar import TitleBar
from evra.ui.window import (
    DEV_SERVER_URL,
    PAD_DARK,
    PAD_LIGHT,
    UiNotBuiltError,
    centred,
    open_main_window,
    place_window,
    resolve_ui_url,
    themed_url,
    window_background,
    windows_prefers_dark,
)


def test_dev_mode_uses_vite_dev_server() -> None:
    assert resolve_ui_url(dev=True) == DEV_SERVER_URL == "http://127.0.0.1:5173"


def test_built_mode_uses_file_url(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
    url = resolve_ui_url(dev=False, web_dir=tmp_path)
    assert url.startswith("file:///")
    assert url.endswith("/index.html")


def test_file_url_encodes_spaces_and_unicode(tmp_path: Path) -> None:
    web = tmp_path / "GEN AI" / "Mākil"
    web.mkdir(parents=True)
    (web / "index.html").write_text("<html></html>", encoding="utf-8")
    url = resolve_ui_url(dev=False, web_dir=web)
    assert " " not in url
    assert "GEN%20AI" in url
    assert url.isascii()


def test_missing_build_raises_with_hint(tmp_path: Path) -> None:
    with pytest.raises(UiNotBuiltError, match="npm --prefix frontend run build"):
        resolve_ui_url(dev=False, web_dir=tmp_path)


def test_our_urls_never_start_pywebviews_http_server(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<html></html>", encoding="utf-8")
    assert not is_local_url(resolve_ui_url(dev=False, web_dir=tmp_path))
    assert not is_local_url(resolve_ui_url(dev=True))


class _FakeEvent:
    """A pywebview window event: handlers are added with +=."""

    def __init__(self) -> None:
        self.handlers: list[object] = []

    def __iadd__(self, handler: object) -> "_FakeEvent":
        self.handlers.append(handler)
        return self

    def fire(self) -> None:
        for handler in self.handlers:
            handler()  # type: ignore[operator]


class _FakeWindow:
    def __init__(self, kwargs: dict[str, object]) -> None:
        self.kwargs = kwargs
        self.events = SimpleNamespace(before_show=_FakeEvent())
        self.handle = 4321  # the WinForms form's HWND


class _FakeWebview:
    """Stands in for the pywebview module so no real window opens."""

    def __init__(self) -> None:
        self.windows: list[_FakeWindow] = []
        self.started: dict[str, object] | None = None
        self.log: list[str] = []
        self.settings: dict[str, object] = {"ALLOW_FILE_URLS": True}  # pywebview's default
        self.started_with: dict[str, object] = {}

    def create_window(self, title: str, **kwargs: object) -> _FakeWindow:
        window = _FakeWindow({"title": title, **kwargs})
        self.windows.append(window)
        self.log.append("create")
        return window

    def start(self, **kwargs: object) -> None:
        self.started = kwargs
        self.started_with = dict(self.settings)


def _open(
    tmp_path: Path,
    fake: _FakeWebview,
    *,
    theme: Theme = "light",
    url: str = "file:///x/index.html",
    place: Callable[[_FakeWindow], None] | None = None,
    title_bar: TitleBar | None = None,
) -> dict[str, object]:
    """Open Evra's window on the stand-in; what it was created with."""
    from evra.bridge.api import BridgeApi
    from tests.unit.test_bridge import StubControl

    bus = EventBus()
    open_main_window(
        url=url,
        api=BridgeApi(
            app_name="Evra",
            version="0",
            bus=bus,
            control=StubControl(),
            db_path=tmp_path / "evra.db",
        ),
        bus=bus,
        debug=False,
        storage_dir=tmp_path / "data" / "webview",
        theme=theme,
        webview=fake,
        place=place or (lambda window: fake.log.append("place")),
        title_bar=title_bar,
        handle_of=lambda window: window.handle,
    )
    return fake.windows[0].kwargs


def test_file_urls_are_off_before_the_window_starts(tmp_path: Path) -> None:
    """The page is one file and reads no other (its policy allows none): WebView2 gets no
    --allow-file-access-from-files, so a page can't read the PC's files."""
    fake = _FakeWebview()
    _open(tmp_path, fake)
    assert fake.started_with["ALLOW_FILE_URLS"] is False


def test_webview_profile_lives_in_given_dir_not_temp(tmp_path: Path) -> None:
    fake = _FakeWebview()
    _open(tmp_path, fake)
    assert fake.started is not None
    storage = tmp_path / "data" / "webview"
    assert fake.started["storage_path"] == str(storage)
    assert fake.started["private_mode"] is True
    assert not fake.started.get("http_server")
    assert storage.is_dir()


def test_evra_opens_its_main_window(tmp_path: Path) -> None:
    """One window, first run or not: the welcome is a card inside it."""
    fake = _FakeWebview()
    created = _open(tmp_path, fake)
    assert (created["width"], created["height"], created["min_size"]) == (1100, 720, (720, 480))
    assert not created.get("frameless") and not created.get("hidden")
    assert fake.log == ["create"]


def test_the_window_is_placed_as_it_is_shown(tmp_path: Path) -> None:
    # Windows would cascade it: pywebview asks WinForms to centre it too late
    fake = _FakeWebview()
    _open(tmp_path, fake)
    fake.windows[0].events.before_show.fire()
    assert fake.log == ["create", "place"]


def test_a_window_that_cannot_be_placed_still_opens(tmp_path: Path) -> None:
    def broken(_: _FakeWindow) -> None:
        raise OSError("no screen")

    fake = _FakeWebview()
    _open(tmp_path, fake, place=broken)
    fake.windows[0].events.before_show.fire()  # logged, never raised into pywebview
    assert fake.started is not None


class _Bar(TitleBar):
    def __init__(self) -> None:
        super().__init__(set_attribute=lambda hwnd, attribute, value: 0)
        self.seen: list[tuple[str, object]] = []

    def attach(self, hwnd: int) -> None:
        self.seen.append(("attach", hwnd))
        super().attach(hwnd)

    def show(self, *, dark: bool) -> bool:
        self.seen.append(("show", dark))
        return super().show(dark=dark)


def test_the_title_bar_takes_the_opening_themes_colours_as_the_window_shows(tmp_path: Path) -> None:
    bar = _Bar()
    fake = _FakeWebview()
    _open(tmp_path, fake, theme="dark", title_bar=bar)
    assert bar.seen == []
    fake.windows[0].events.before_show.fire()
    assert bar.seen == [("show", True), ("attach", 4321)]


def test_a_window_is_centred_inside_the_work_area_of_its_screen() -> None:
    screen = (0, 0, 1920, 1040)  # a 1080p screen above its taskbar
    assert centred(screen, (960, 520), (1380, 930)) == (270, 55)
    assert centred(screen, (1800, 900), (1380, 930)) == (540, 110)  # kept on the screen
    assert centred(screen, (960, 520), (2000, 1200)) == (0, 0)  # too big: its top left in reach
    assert centred((-1920, 0, 0, 1040), (-960, 520), (1380, 930)) == (-1650, 55)  # screen 2


def test_placing_a_window_off_windows_does_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    place_window(object())  # no form, no Win32: nothing is touched


def test_the_window_shows_the_app_icon(tmp_path: Path) -> None:
    from evra.ui.window import APP_ICON

    fake = _FakeWebview()
    _open(tmp_path, fake)
    assert fake.started is not None
    assert fake.started["icon"] == str(APP_ICON)


def test_the_app_icon_has_every_size_windows_draws() -> None:
    """Title bar 16, taskbar 24, Start 32 and Explorer 48, their 125-200 % steps, and 256."""
    from evra.ui.window import APP_ICON

    data = APP_ICON.read_bytes()
    reserved, kind, count = struct.unpack_from("<HHH", data)
    assert (reserved, kind) == (0, 1)
    sizes = {data[6 + 16 * i] or 256 for i in range(count)}
    assert {16, 20, 24, 30, 32, 36, 40, 48, 64, 96, 256} <= sizes


def test_the_app_id_is_set_before_the_window_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import evra.ui.window as window

    fake = _FakeWebview()
    monkeypatch.setattr(window, "set_taskbar_identity", lambda: fake.log.append("app id"))
    _open(tmp_path, fake)
    assert fake.log == ["app id", "create"]
    assert fake.started is not None


@pytest.mark.skipif(sys.platform != "win32", reason="the Windows taskbar")
def test_the_taskbar_shows_the_app_as_itself_not_as_python() -> None:
    """Without its own app ID, Windows groups the window with python.exe and may show its icon."""
    import ctypes

    from evra.constants import APP_USER_MODEL_ID
    from evra.ui.window import set_taskbar_identity

    set_taskbar_identity()
    got = ctypes.c_wchar_p()
    result = ctypes.windll.shell32.GetCurrentProcessExplicitAppUserModelID(ctypes.byref(got))
    try:
        assert result == 0
        assert got.value == APP_USER_MODEL_ID
    finally:
        ctypes.windll.ole32.CoTaskMemFree(got)


def test_window_background_follows_the_chosen_theme() -> None:
    assert window_background("light", windows_dark=lambda: True) == PAD_LIGHT
    assert window_background("dark", windows_dark=lambda: False) == PAD_DARK
    assert window_background("system", windows_dark=lambda: True) == PAD_DARK
    assert window_background("system", windows_dark=lambda: False) == PAD_LIGHT


def test_reading_the_windows_app_mode_never_fails() -> None:
    assert windows_prefers_dark() in (True, False)


def test_window_background_is_the_pages_pad_colour() -> None:
    css = (REPO_ROOT / "frontend" / "src" / "index.css").read_text(encoding="utf-8")
    light, dark = re.findall(r"--pad:\s*(#[0-9a-fA-F]{6})", css)[:2]
    assert (light.upper(), dark.upper()) == (PAD_LIGHT, PAD_DARK)


def test_the_page_learns_a_dark_theme_from_its_url() -> None:
    page = "file:///D:/GEN%20AI/Evra/src/evra/ui/web/index.html"
    assert themed_url(page, "light") == page
    assert themed_url(page, "dark") == page + "#theme=dark"
    assert themed_url(page, "system") == page + "#theme=system"
    assert themed_url(DEV_SERVER_URL, "dark") == DEV_SERVER_URL + "#theme=dark"
    assert not is_local_url(themed_url(page, "dark"))


def test_dotnet_still_opens_the_page_when_the_theme_is_dark() -> None:
    """pywebview loads the URL through System.Uri, which escapes a file URL's "?" into the file
    name (WebView2 then shows an error page); a "#" fragment comes through untouched."""
    pytest.importorskip("pythonnet")
    import clr  # noqa: F401  (starts .NET, as pywebview does)
    from System import Uri  # type: ignore[import-not-found]

    uri = Uri(themed_url("file:///D:/GEN%20AI/Evra/src/evra/ui/web/index.html", "dark"))
    assert uri.AbsolutePath.endswith("/index.html")
    assert uri.Fragment == "#theme=dark"


def test_a_dark_window_opens_dark_with_no_light_flash(tmp_path: Path) -> None:
    created = _open(tmp_path, _FakeWebview(), theme="dark")
    assert created["background_color"] == PAD_DARK
    assert created["url"] == "file:///x/index.html#theme=dark"


def test_a_window_that_matches_windows_opens_on_its_pad(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import evra.ui.window as window

    monkeypatch.setattr(window, "windows_prefers_dark", lambda: True)
    created = _open(tmp_path, _FakeWebview(), theme="system")
    assert created["background_color"] == PAD_DARK
    assert created["url"] == "file:///x/index.html#theme=system"


def test_a_light_window_opens_on_the_light_pad(tmp_path: Path) -> None:
    created = _open(tmp_path, _FakeWebview(), theme="light")
    assert created["background_color"] == PAD_LIGHT
    assert created["url"] == "file:///x/index.html"


def test_windows_refuse_local_path_urls(tmp_path: Path) -> None:
    fake = _FakeWebview()
    with pytest.raises(RuntimeError, match="HTTP server"):
        _open(tmp_path, fake, url="web/index.html")
    assert fake.windows == [] and fake.started is None
