from evra.web.page import page_text

HTML = (
    b"<html><head><title>Okapi - Wiki</title></head><body>"
    b"<nav>Menu items here now</nav><main><h1>Okapi</h1>"
    b"<p>The okapi is a forest giraffe of the Congo.</p>"
    b"<script>var x = 'script words here now';</script>"
    b"</main><footer>Footer words appear here today</footer></body></html>"
)


def test_prefers_main_and_drops_navigation() -> None:
    title, text = page_text(HTML, "text/html; charset=utf-8")
    assert title == "Okapi - Wiki"
    assert "The okapi is a forest giraffe of the Congo." in text
    assert "Menu" not in text and "Footer" not in text and "script" not in text


def test_title_falls_back_to_h1() -> None:
    title, _ = page_text(
        b"<body><h1>Okapi facts</h1><p>Four words are here.</p></body>", "text/html"
    )
    assert title == "Okapi facts"


def test_caps_words() -> None:
    body = ("<p>" + " ".join(["word"] * 3000) + "</p>").encode()
    _, text = page_text(body, "text/html")
    assert len(text.split()) == 1500


def test_plain_text_passes_through() -> None:
    title, text = page_text(b"Just some plain  text\nhere.", "text/plain")
    assert title == ""
    assert text == "Just some plain text here."


def test_drops_short_fragments() -> None:
    _, text = page_text(
        b"<body><p>Too short</p><p>This one is long enough.</p></body>", "text/html"
    )
    assert text == "This one is long enough."


def test_never_raises_on_odd_input() -> None:
    for body in (
        b"",
        b"\x00\xff garbage <<<",
        b"<nav>Menu items here now</nav>",
        b"<form>x</form>",
        b"<script>var a = 1;</script>",
        b"<!-- c -->",
    ):
        title, text = page_text(body, "text/html")
        assert isinstance(title, str) and isinstance(text, str)
    assert page_text(b"<nav>Menu items here now please</nav>", "text/html") == ("", "")


def test_footnote_marks_are_dropped_from_html() -> None:
    body = b'<body><p>Moon<sup class="reference">[2]</sup> orbits Earth[13] every month.</p></body>'
    _, text = page_text(body, "text/html")
    assert "[" not in text and "orbits Earth" in text


def test_footnote_marks_are_dropped_from_plain_text() -> None:
    _, text = page_text(b"Moon [2] orbits Earth[13] often.", "text/plain")
    assert "[" not in text and text.startswith("Moon orbits Earth")


def test_exponents_survive() -> None:
    _, text = page_text(
        b"<body><p>It weighs 10<sup>6</sup> tonnes in total.</p></body>", "text/html"
    )
    assert "10" in text and "6" in text and "[" not in text
