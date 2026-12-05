import re
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest
from webview.util import is_local_url

from evra.bridge.events import EventBus
from evra.config import Theme
from evra.paths import REPO_ROOT
from evra.ui.window import (
    CHIP_DARK,
    CHIP_LIGHT,
    DEV_SERVER_URL,
    PAD_DARK,
    PAD_LIGHT,
    WELCOME_SIZE,
    AppWindows,
    UiNotBuiltError,
    centred,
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
    def __init__(self, log: list[str], name: str, kwargs: dict[str, object]) -> None:
        self.kwargs, self.name, self._log = kwargs, name, log
        self.events = SimpleNamespace(
            loaded=threading.Event(), closed=_FakeEvent(), before_show=_FakeEvent()
        )
        self.events.loaded.set()  # its page has loaded
        self.scripts: list[str] = []

    def run_js(self, script: str) -> None:
        self.scripts.append(script)

    def show(self) -> None:
        self._log.append(f"show {self.name}")

    def minimize(self) -> None:
        self._log.append(f"minimize {self.name}")

    def destroy(self) -> None:
        self._log.append(f"destroy {self.name}")
        self.events.closed.fire()


class _FakeWebview:
    """Stands in for the pywebview module so no real window opens."""

    def __init__(self, *, windows_before_failing: int | None = None) -> None:
        self.windows: list[_FakeWindow] = []
        self.started: dict[str, object] | None = None
        self.log: list[str] = []
        self._fail_after = windows_before_failing

    def create_window(self, title: str, **kwargs: object) -> _FakeWindow:
        if self._fail_after is not None and len(self.windows) >= self._fail_after:
            raise RuntimeError("WebView2 failed")
        name = "welcome" if kwargs.get("frameless") else "main"
        window = _FakeWindow(self.log, name, {"title": title, **kwargs})
        self.windows.append(window)
        self.log.append(f"create {name}")
        return window

    def start(self, **kwargs: object) -> None:
        self.started = kwargs

    def created(self, name: str) -> dict[str, object]:
        [window] = [w for w in self.windows if w.name == name]
        return window.kwargs


def _open(
    tmp_path: Path,
    fake: _FakeWebview,
    *,
    theme: Theme = "light",
    first_run: bool = False,
    url: str = "file:///x/index.html",
    theme_now: Callable[[], Theme] | None = None,
    place: Callable[[_FakeWindow, tuple[int, int] | None, _FakeWindow | None], None] | None = None,
) -> tuple[AppWindows, EventBus]:
    from evra.bridge.api import BridgeApi
    from tests.unit.test_bridge import StubControl

    def placed(window: _FakeWindow, size: tuple[int, int] | None, near: _FakeWindow | None) -> None:
        at = f" at {size[0]}x{size[1]}" if size else ""
        fake.log.append(f"place {window.name}{at}" + (f" near {near.name}" if near else ""))

    bus = EventBus()
    windows = AppWindows(theme=theme_now or (lambda: theme), webview=fake, place=place or placed)
    windows.open(
        url=url,
        api=BridgeApi(
            app_name="Evra",
            version="0",
            bus=bus,
            control=StubControl(),
            db_path=tmp_path / "evra.db",
            windows=windows,
        ),
        bus=bus,
        debug=False,
        storage_dir=tmp_path / "data" / "webview",
        theme=theme,
        first_run=first_run,
    )
    return windows, bus


def _swapped() -> None:
    """Wait for the welcome window to hand over to the main window."""
    for thread in threading.enumerate():
        if thread.name == "open-main":
            thread.join(10)


def test_webview_profile_lives_in_given_dir_not_temp(tmp_path: Path) -> None:
    fake = _FakeWebview()
    _open(tmp_path, fake)
    assert fake.started is not None
    storage = tmp_path / "data" / "webview"
    assert fake.started["storage_path"] == str(storage)
    assert fake.started["private_mode"] is True
    assert not fake.started.get("http_server")
    assert storage.is_dir()


def test_after_setup_the_main_window_opens_first(tmp_path: Path) -> None:
    fake = _FakeWebview()
    _open(tmp_path, fake)
    created = fake.created("main")
    assert (created["width"], created["height"], created["min_size"]) == (1100, 720, (720, 480))
    assert not created.get("frameless") and not created.get("hidden")
    assert fake.log == ["create main"]


def test_on_first_run_the_welcome_window_opens_instead(tmp_path: Path) -> None:
    fake = _FakeWebview()
    _open(tmp_path, fake, first_run=True)
    created = fake.created("welcome")
    assert (created["width"], created["height"]) == WELCOME_SIZE
    assert created["frameless"] is True and created["resizable"] is False
    assert created["easy_drag"] is False  # dragged by its own regions: its fields stay usable
    assert created["url"] == "file:///x/index.html#window=welcome"
    assert created["background_color"] == CHIP_LIGHT
    assert fake.log == ["create welcome"]


def test_the_first_window_is_placed_as_it_is_shown(tmp_path: Path) -> None:
    # Windows would cascade it, and pywebview leaves a frameless window short by Windows' frame
    fake = _FakeWebview()
    _open(tmp_path, fake, first_run=True)
    fake.windows[0].events.before_show.fire()
    assert fake.log == ["create welcome", "place welcome at 920x620"]
    fake = _FakeWebview()
    _open(tmp_path, fake)
    fake.windows[0].events.before_show.fire()
    assert fake.log == ["create main", "place main"]


def test_a_window_that_cannot_be_placed_still_opens(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import evra.ui.window as window

    monkeypatch.setattr(window, "MAIN_READY_WAIT_S", 0.05)

    def broken(*_: object) -> None:
        raise OSError("no screen")

    fake = _FakeWebview()
    windows, _ = _open(tmp_path, fake, first_run=True, place=broken)
    fake.windows[0].events.before_show.fire()
    windows.open_main()
    _swapped()
    assert fake.log[-2:] == ["show main", "destroy welcome"]


def test_a_window_is_centred_inside_the_work_area_of_its_screen() -> None:
    screen = (0, 0, 1920, 1040)  # a 1080p screen above its taskbar
    assert centred(screen, (960, 520), (1380, 930)) == (270, 55)
    assert centred(screen, (1800, 900), (1380, 930)) == (540, 110)  # kept on the screen
    assert centred(screen, (960, 520), (2000, 1200)) == (0, 0)  # too big: its top left in reach
    assert centred((-1920, 0, 0, 1040), (-960, 520), (1380, 930)) == (-1650, 55)  # screen 2


def test_placing_a_window_off_windows_does_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sys, "platform", "linux")
    place_window(object(), WELCOME_SIZE)  # no form, no Win32: nothing is touched


def test_a_dark_welcome_window_opens_on_the_dark_rail_colour(tmp_path: Path) -> None:
    fake = _FakeWebview()
    _open(tmp_path, fake, first_run=True, theme="dark")
    created = fake.created("welcome")
    assert created["background_color"] == CHIP_DARK
    assert created["url"] == "file:///x/index.html#theme=dark&window=welcome"


def test_leaving_the_welcome_window_shows_the_main_window_then_closes_it(
    tmp_path: Path,
) -> None:
    fake = _FakeWebview()
    windows, bus = _open(tmp_path, fake, first_run=True)
    assert windows.open_main() is True
    deadline = time.monotonic() + 5
    while len(fake.windows) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    time.sleep(0.05)
    assert "show main" not in fake.log  # hidden until its page has drawn the app
    windows.main_ready()
    _swapped()
    assert fake.log == [
        "create welcome",
        "create main",
        "place main near welcome",  # hidden, so it opens where the welcome window is
        "show main",
        "destroy welcome",
    ]
    assert fake.created("main")["hidden"] is True
    bus.emit("recording.state", {"state": "idle"})  # events now go to the main window
    welcome, main = fake.windows
    assert (len(welcome.scripts), len(main.scripts)) == (0, 1)
    assert windows.open_main() is False  # once
    assert windows.minimize() is False and windows.close() is False  # no welcome window now


def test_the_main_window_shows_anyway_if_its_page_never_says(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import evra.ui.window as window

    monkeypatch.setattr(window, "MAIN_READY_WAIT_S", 0.05)
    fake = _FakeWebview()
    windows, _ = _open(tmp_path, fake, first_run=True)
    windows.open_main()
    _swapped()
    assert fake.log[-2:] == ["show main", "destroy welcome"]


def test_the_main_window_opens_in_the_theme_chosen_in_the_welcome_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import evra.ui.window as window

    monkeypatch.setattr(window, "MAIN_READY_WAIT_S", 0.05)
    theme: list[Theme] = ["light"]
    fake = _FakeWebview()
    windows, _ = _open(tmp_path, fake, first_run=True, theme_now=lambda: theme[0])
    theme[0] = "dark"
    windows.open_main()
    _swapped()
    created = fake.created("main")
    assert created["url"] == "file:///x/index.html#theme=dark"
    assert created["background_color"] == PAD_DARK


def test_a_main_window_that_fails_leaves_the_welcome_window_open(tmp_path: Path) -> None:
    fake = _FakeWebview(windows_before_failing=1)
    windows, _ = _open(tmp_path, fake, first_run=True)
    windows.open_main()
    _swapped()
    [welcome] = fake.windows
    assert "destroy welcome" not in fake.log
    assert any("window.failed" in script for script in welcome.scripts)
    assert windows.open_main() is True  # it can be tried again
    _swapped()


def test_closing_the_welcome_window_while_the_main_one_opens_closes_evra(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """No hidden main window may keep a closed Evra running."""
    import evra.ui.window as window

    monkeypatch.setattr(window, "MAIN_READY_WAIT_S", 0.2)
    fake = _FakeWebview()
    windows, _ = _open(tmp_path, fake, first_run=True)
    windows.open_main()
    deadline = time.monotonic() + 5
    while len(fake.windows) < 2:
        assert time.monotonic() < deadline
        time.sleep(0.01)
    fake.windows[0].destroy()  # Alt+F4 on the welcome window
    _swapped()
    assert fake.log == ["create welcome", "create main", "destroy welcome", "destroy main"]


def test_the_welcome_windows_own_buttons(tmp_path: Path) -> None:
    fake = _FakeWebview()
    windows, _ = _open(tmp_path, fake, first_run=True)
    assert windows.minimize() is True
    assert windows.close() is True
    assert fake.log == ["create welcome", "minimize welcome", "destroy welcome"]
    assert windows.open_main() is False  # closed: nothing to leave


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


def _created(tmp_path: Path, theme: Theme) -> dict[str, object]:
    fake = _FakeWebview()
    _open(tmp_path, fake, theme=theme)
    return fake.created("main")


def test_a_dark_window_opens_dark_with_no_light_flash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = _created(tmp_path, "dark")
    assert created["background_color"] == PAD_DARK
    assert created["url"] == "file:///x/index.html#theme=dark"


def test_a_window_that_matches_windows_opens_on_its_pad(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import evra.ui.window as window

    monkeypatch.setattr(window, "windows_prefers_dark", lambda: True)
    created = _created(tmp_path, "system")
    assert created["background_color"] == PAD_DARK
    assert created["url"] == "file:///x/index.html#theme=system"


def test_a_light_window_opens_on_the_light_pad(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    created = _created(tmp_path, "light")
    assert created["background_color"] == PAD_LIGHT
    assert created["url"] == "file:///x/index.html"


def test_windows_refuse_local_path_urls(tmp_path: Path) -> None:
    fake = _FakeWebview()
    with pytest.raises(RuntimeError, match="HTTP server"):
        _open(tmp_path, fake, url="web/index.html", first_run=True)
    assert fake.windows == [] and fake.started is None
