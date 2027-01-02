"""Evra's icon beside the clock, its notifications, and what closing the window does: with a
reminder waiting Evra stays there, hidden (chat tasks design §6). Tried in `spikes/tray`: hiding and
showing held 15 times of 15, and the page kept running. WinForms through pythonnet, which pywebview
has loaded: `clr` is imported only once the window has."""

from __future__ import annotations

import threading
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import structlog

from evra.constants import APP_NAME

log = structlog.get_logger(__name__)

TITLE_MAX, TEXT_MAX = 63, 250  # Windows' limits are 63 and 255
OPENS_S = 60.0
STAYING = (
    f"{APP_NAME} is still here",
    "It stays by the clock to send your reminders. To close it, right-click its icon and choose"
    " Quit.",
)


def cut(text: str, most: int) -> str:
    return text if len(text) <= most else text[: most - 1].rstrip() + "…"


def make_icon(window: Any, icon: Path, tray: Tray) -> Any:
    """The icon and its menu, on the GUI thread. Its close handler comes after pywebview's: when
    Windows shuts down, or ends the program, Evra must never stay."""
    import clr

    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.Drawing")
    import System.Windows.Forms as Forms
    from System.Drawing import Icon

    made = Forms.NotifyIcon()
    made.Icon = Icon(str(icon))
    made.Text = APP_NAME
    menu = Forms.ContextMenuStrip()
    menu.Items.Add("Open").Click += lambda *_: tray.open()
    menu.Items.Add("Quit").Click += lambda *_: tray.quit()
    made.ContextMenuStrip = menu
    made.BalloonTipClicked += lambda *_: tray.clicked()

    def click(_: Any, event: Any) -> None:
        if event.Button == Forms.MouseButtons.Left:  # the right one opens the menu
            tray.open()

    def ending(_: Any, event: Any) -> None:
        if event.CloseReason in (
            Forms.CloseReason.WindowsShutDown,
            Forms.CloseReason.TaskManagerClosing,
        ):
            event.Cancel = False
            tray.gone()

    made.MouseClick += click
    window.native.FormClosing += ending
    made.Visible = True
    return made


def on_gui_thread(window: Any, call: Callable[[], None]) -> None:
    from System import Func, Type

    window.native.Invoke(Func[Type](call))


class Tray:
    """`stays`: whether closing the window should keep Evra. `hidden` runs, off the GUI thread,
    once it is hidden. `opened` gets the ids of a clicked notification's tasks."""

    def __init__(
        self,
        *,
        stays: Callable[[], bool],
        hidden: Callable[[], None],
        opened: Callable[[list[str]], object],
        first_time: Callable[[], bool] = lambda: False,
        start_hidden: bool = False,
        make: Callable[[Any, Path, Tray], Any] = make_icon,
        on_gui: Callable[[Any, Callable[[], None]], None] = on_gui_thread,
    ) -> None:
        self._stays, self._hidden, self._opened = stays, hidden, opened
        self._first_time = first_time
        self.start_hidden = start_hidden
        self.is_hidden = False  # by the X; not as Evra starts by the clock
        self._make, self._on_gui = make, on_gui
        self._window: Any = None
        self._icon: Any = None
        self._ready = threading.Event()  # the window can be shown
        self._shown: list[str] = []  # the last notification's tasks

    def attach(self, window: Any, icon: Path) -> None:
        self._window = window

        def loaded() -> None:
            if self._icon is not None:
                return  # the page was loaded again

            def make() -> None:
                self._icon = self._make(window, icon, self)

            try:
                self._on_gui(window, make)
            except Exception as exc:  # no icon: closing the window closes Evra, as before
                log.warning("no_tray_icon", error=type(exc).__name__)
                if self.start_hidden:
                    window.show()
            self._ready.set()

        window.events.loaded += loaded
        window.events.closing += self.closing

    def closing(self) -> bool:
        """pywebview's close, on the GUI thread: False keeps the window, hidden."""
        try:
            stays = self._icon is not None and self._stays()
        except Exception as exc:
            log.warning("tray_not_asked", error=type(exc).__name__)
            stays = False
        if not stays:
            self.gone()
            return True
        self._window.hide()
        self.is_hidden = True
        threading.Thread(target=self._after_hiding, name="hidden", daemon=True).start()
        return False

    def _after_hiding(self) -> None:
        if self._first_time():
            self.notify(*STAYING, [])
        self._hidden()

    def open_for_second(self) -> None:
        """Another copy was started, maybe before this one's window is there to show."""
        self._ready.wait(OPENS_S)
        self.open()

    def open(self) -> None:
        if self._window is None:
            return
        self.is_hidden = False
        if str(self._window.native.WindowState) == "Minimized":
            self._window.restore()  # only then: it would shrink a maximised window
        self._window.show()

    def quit(self) -> None:
        self._stays = lambda: False
        # on a thread: pywebview waits for the GUI thread, which runs this menu
        threading.Thread(target=self._window.destroy, name="quit", daemon=True).start()

    def gone(self) -> None:
        """Take the icon away: Windows leaves a dead one there otherwise."""
        icon, self._icon = self._icon, None
        if icon is not None:
            icon.Visible = False
            icon.Dispose()

    def clicked(self) -> None:
        self.open()
        if self._shown:
            # on a thread: telling the page waits for the GUI thread, which runs this click
            shown = list(self._shown)
            threading.Thread(target=self._opened, args=(shown,), name="opened", daemon=True).start()

    def notify(self, title: str, text: str, ids: Sequence[str]) -> bool:
        """Show a notification. False when it could not be: no icon yet, or Evra is closing."""
        shown = False

        def show() -> None:
            nonlocal shown
            if self._icon is None:
                return
            self._shown = list(ids)
            self._icon.BalloonTipTitle = cut(title, TITLE_MAX)
            self._icon.BalloonTipText = cut(text, TEXT_MAX)
            self._icon.ShowBalloonTip(10_000)  # the longer form wants a .NET enum, not a number
            shown = True

        if self._icon is None:
            return False
        try:
            self._on_gui(self._window, show)
        except Exception as exc:
            log.warning("notification_not_shown", error=type(exc).__name__)
        return shown
