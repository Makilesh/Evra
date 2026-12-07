from structlog.testing import capture_logs

from evra.ui.titlebar import (
    DWMWA_BORDER_COLOR,
    DWMWA_CAPTION_COLOR,
    DWMWA_TEXT_COLOR,
    TitleBar,
    colorref,
)


class Dwm:
    """DwmSetWindowAttribute: records each call, answering S_OK unless told to fail."""

    def __init__(self, result: int = 0) -> None:
        self.calls: list[tuple[int, int, int]] = []
        self.result = result

    def __call__(self, hwnd: int, attribute: int, value: int) -> int:
        self.calls.append((hwnd, attribute, value))
        return self.result


def test_a_colour_goes_to_windows_as_a_colorref() -> None:
    assert colorref("#131A15") == 0x00151A13
    assert colorref("#e7efdb") == 0x00DBEFE7


def test_the_title_bar_takes_the_pages_pad_and_ink_once_it_has_a_window() -> None:
    dwm = Dwm()
    bar = TitleBar(set_attribute=dwm)
    assert bar.show(dark=True) is False  # no window yet: kept for it
    assert dwm.calls == []
    bar.attach(77)
    assert dwm.calls == [
        (77, DWMWA_CAPTION_COLOR, colorref("#131A15")),
        (77, DWMWA_TEXT_COLOR, colorref("#E3EADB")),
        (77, DWMWA_BORDER_COLOR, colorref("#131A15")),
    ]
    dwm.calls.clear()
    assert bar.show(dark=False) is True
    assert dwm.calls == [
        (77, DWMWA_CAPTION_COLOR, colorref("#E7EFDB")),
        (77, DWMWA_TEXT_COLOR, colorref("#16231A")),
        (77, DWMWA_BORDER_COLOR, colorref("#E7EFDB")),
    ]


def test_a_windows_that_cannot_colour_its_title_bar_keeps_its_own() -> None:
    bar = TitleBar(set_attribute=Dwm(result=-2147024809))  # E_INVALIDARG before Windows 11
    bar.attach(77)
    with capture_logs() as logs:
        assert bar.show(dark=True) is False
    assert [entry["event"] for entry in logs] == ["title_bar_not_coloured"]
