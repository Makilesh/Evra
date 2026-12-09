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
