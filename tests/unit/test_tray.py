"""Closing to the tray, one copy, and starting with Windows, on stand-ins for WinForms and the
registry. The real ones were tried in `spikes/tray`."""

import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from evra.ui import startup
from evra.ui.single import claim
from evra.ui.tray import Tray


class Event(list[Callable[[], Any]]):
    def __iadd__(self, handler: Any) -> "Event":  # type: ignore[override,misc]
        self.append(handler)
        return self


class Window:
    def __init__(self) -> None:
        self.events = SimpleNamespace(loaded=Event(), closing=Event())
        self.native = SimpleNamespace(WindowState="Normal")
        self.calls: list[str] = []
        self.destroyed = threading.Event()

    def hide(self) -> None:
        self.calls.append("hide")

    def show(self) -> None:
        self.calls.append("show")

    def restore(self) -> None:
        self.calls.append("restore")

    def destroy(self) -> None:
        self.destroyed.set()


class Icon:
    def __init__(self) -> None:
        self.Visible, self.shown = True, []  # type: ignore[var-annotated]

    def ShowBalloonTip(self, ms: int) -> None:
        self.shown.append((self.BalloonTipTitle, self.BalloonTipText))  # type: ignore[attr-defined]

    def Dispose(self) -> None:
        self.Visible = False


def made(stays: bool, *, first: bool = False, works: bool = True) -> Any:
    def make(*_: Any) -> Icon:
        if not works:
            raise OSError("no tray")
        return icon

    icon, window, hidden = Icon(), Window(), threading.Event()
    opened: list[list[str]] = []
    threads: list[threading.Thread] = []
    tray = Tray(
        stays=lambda: stays,
        hidden=hidden.set,
        opened=lambda ids: (opened.append(ids), threads.append(threading.current_thread())),
        first_time=lambda: first,
        make=make,
        on_gui=lambda _, call: call(),
    )
    tray.attach(window, Path("x.ico"))
    window.events.loaded[0]()
    return SimpleNamespace(
        tray=tray, icon=icon, window=window, hidden=hidden, opened=opened, threads=threads
    )


def test_closing_hides_the_window_while_a_reminder_waits() -> None:
    t = made(True)
    assert t.tray.closing() is False and t.window.calls == ["hide"]
    assert t.hidden.wait(2) and t.icon.Visible  # what runs is ended, off the GUI thread
    t.tray.quit()
    assert t.window.destroyed.wait(2)
    assert t.tray.closing() is True and not t.icon.Visible  # Quit means it


def test_closing_closes_with_nothing_waiting_or_no_icon() -> None:
    for t in (made(False), made(True, works=False)):
        assert t.tray.closing() is True and t.window.calls == [] and not t.hidden.is_set()


def test_a_clicked_notification_opens_evra_at_its_tasks() -> None:
    t = made(True)
    assert t.tray.notify("T" * 80, "x" * 400, ["t1"])
    title, text = t.icon.shown[0]
    assert (len(title), len(text)) == (63, 250)
    t.tray.clicked()
    until = time.monotonic() + 5
    while not t.threads and time.monotonic() < until:
        time.sleep(0.01)
    assert t.threads[0] is not threading.current_thread()  # the page is told by the GUI thread
    assert t.window.calls == ["show"] and t.opened == [["t1"]]
    t.window.native.WindowState = "Minimized"
    t.tray.open()
    assert t.window.calls[1:] == ["restore", "show"]
    t.tray.gone()
    assert not t.tray.notify("a", "b", [])  # closing: it is sent at the next start


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' named objects")
def test_a_second_copy_shows_the_first_and_one_started_while_it_leaves_takes_over(
    tmp_path: Path,
) -> None:
    got: list[Any] = []

    def elsewhere(run: Callable[[], Any]) -> Any:  # a mutex is its thread's own
        thread = threading.Thread(target=lambda: got.append(run()))
        thread.start()
        return thread

    first, shown = claim(tmp_path), threading.Event()
    assert first is not None
    fails = [True]

    def show() -> None:
        if fails and fails.pop():
            raise AttributeError("no window yet")
        shown.set()

    first.on_second(show)
    elsewhere(lambda: claim(tmp_path)).join(5)
    while fails:
        time.sleep(0.01)
    got.clear()
    elsewhere(lambda: claim(tmp_path)).join(5)
    assert got == [None] and shown.wait(5)
    other = claim(tmp_path / "other")
    assert other is not None  # another folder, another Evra
    other.release()
    first.leaving()
    waiting = elsewhere(lambda: claim(tmp_path))
    first.release()
    waiting.join(5)
    assert got[1] is not None


@pytest.mark.skipif(sys.platform != "win32", reason="the registry")
def test_starting_with_windows_is_one_value(monkeypatch: pytest.MonkeyPatch) -> None:
    values: dict[str, str] = {}

    class Key:
        def __enter__(self) -> "Key":
            return self

        def __exit__(self, *_: object) -> None: ...

    def query(_: Key, name: str) -> str:
        if name not in values:
            raise FileNotFoundError(name)
        return values[name]

    fake = SimpleNamespace(
        HKEY_CURRENT_USER=0,
        REG_SZ=1,
        OpenKey=lambda *_: Key(),
        CreateKey=lambda *_: Key(),
        QueryValueEx=query,
        SetValueEx=lambda _, name, _0, _1, value: values.update({name: value}),
        DeleteValue=lambda _, name: values.pop(name),
    )
    monkeypatch.setitem(sys.modules, "winreg", fake)
    assert not startup.starts_with_windows()
    assert startup.start_with_windows(True) and startup.starts_with_windows()
    assert values["Evra"].endswith(" -m evra run --in-tray")
    assert startup.start_with_windows(False) and values == {}
    assert startup.start_with_windows(False)  # off already


def test_a_second_copy_started_before_the_window_is_there_shows_it_then() -> None:
    window, icon = Window(), Icon()
    tray = Tray(
        stays=lambda: True,
        hidden=lambda: None,
        opened=lambda ids: None,
        make=lambda *_: icon,
        on_gui=lambda _, call: call(),
    )
    asked = threading.Thread(target=tray.open_for_second)
    asked.start()
    tray.attach(window, Path("x.ico"))
    assert window.calls == []
    window.events.loaded[0]()
    asked.join(5)
    assert window.calls == ["show"]
