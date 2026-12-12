import http.client
import io
import socket
import urllib.error
import urllib.request
from email.message import Message

import pytest

from evra.web.http import HttpReply, WebError, WebHttp, _opener, guarded_connect, public_url

PUBLIC = "93.184.216.34"


def resolve(host: str) -> list[str]:
    return {"evil.example": ["10.0.0.5"]}.get(host, [PUBLIC])


class Opener:
    def __init__(self, *replies: HttpReply | Exception) -> None:
        self.replies = list(replies)
        self.requests: list[urllib.request.Request] = []
        self.text_only = False

    def __call__(
        self, request: urllib.request.Request, timeout: float, text_only: bool = False
    ) -> HttpReply:
        self.requests.append(request)
        self.text_only = text_only
        item = self.replies.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def ok(body: bytes = b"<p>hi</p>", ctype: str = "text/html") -> HttpReply:
    return HttpReply(200, "http://example.com/", ctype, body)


def make(*replies: HttpReply | Exception) -> tuple[WebHttp, Opener]:
    opener = Opener(*replies)
    return WebHttp(resolve=resolve, open_url=opener), opener


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:11434/api/tags",
        "http://localhost/",
        "http://192.168.1.1/",
        "http://[::1]/",
        "http://169.254.169.254/",
        "http://[::ffff:127.0.0.1]/",
        "file:///C:/x",
        "ftp://example.com/",
        "http://",
    ],
)
def test_refuses_private_and_local_hosts(url: str) -> None:
    http, opener = make(ok())
    with pytest.raises(WebError) as err:
        http.get_page(url)
    assert err.value.code == "blocked"
    assert opener.requests == []


def test_get_json_is_guarded_too() -> None:
    http, opener = make(ok(b"{}"))
    with pytest.raises(WebError) as err:
        http.get_json("http://127.0.0.1:11434/api/tags", {})
    assert err.value.code == "blocked"
    assert opener.requests == []


def test_refuses_a_host_that_resolves_private() -> None:
    http, opener = make(ok())
    with pytest.raises(WebError) as err:
        http.get_page("http://evil.example/")
    assert err.value.code == "blocked"
    assert opener.requests == []


def test_unresolvable_host_is_offline() -> None:
    def boom(host: str) -> list[str]:
        raise socket.gaierror("no")

    http = WebHttp(resolve=boom, open_url=Opener())
    with pytest.raises(WebError) as err:
        http.get_page("http://nowhere.example/")
    assert err.value.code == "offline"


def test_public_url() -> None:
    assert public_url("https://example.com/a", resolve)
    assert not public_url("http://10.1.2.3/", resolve)


def test_redirect_to_private_is_blocked() -> None:
    http, opener = make(HttpReply(302, "http://127.0.0.1/", "", b""))
    with pytest.raises(WebError) as err:
        http.get_page("http://example.com/")
    assert err.value.code == "blocked"
    assert len(opener.requests) == 1


def test_relative_redirect_is_followed() -> None:
    http, opener = make(HttpReply(301, "/next", "", b""), ok())
    http.get_page("http://example.com/start")
    assert opener.requests[1].full_url == "http://example.com/next"


def test_stops_after_three_redirects() -> None:
    hop = HttpReply(302, "http://example.com/again", "", b"")
    http, opener = make(hop, hop, hop, hop)
    with pytest.raises(WebError) as err:
        http.get_page("http://example.com/")
    assert err.value.code == "http"
    assert len(opener.requests) == 4


def test_long_page_is_read_up_to_the_cap() -> None:
    http, _ = make(ok(b"<p>start</p>" + b"x" * 2_000_001))
    reply = http.get_page("http://example.com/")
    assert reply.body.startswith(b"<p>start</p>")
    assert len(reply.body) == 2_000_000


def test_json_over_the_cap_is_still_too_big() -> None:
    http, _ = make(ok(b"[" + b"1," * 1_000_001 + b"1]", "application/json"))
    with pytest.raises(WebError) as err:
        http.get_json("https://api.example.com/x", {})
    assert err.value.code == "too_big"


def test_body_at_the_cap_is_fine() -> None:
    http, _ = make(ok(b"x" * 2_000_000))
    assert len(http.get_page("http://example.com/").body) == 2_000_000


def test_get_page_skips_non_text() -> None:
    http, _ = make(ok(b"%PDF", "application/pdf"))
    with pytest.raises(WebError) as err:
        http.get_page("http://example.com/")
    assert err.value.code == "not_text"


def test_real_opener_refuses_a_pdf_before_reading_the_body(monkeypatch: pytest.MonkeyPatch) -> None:
    reads: list[int] = []

    class Response(io.BytesIO):
        status = 200
        headers = {"Content-Type": "application/pdf"}  # noqa: RUF012

        def read(self, size: int = -1) -> bytes:
            reads.append(size)
            return super().read(size)

    def fake_open(self: object, request: object, timeout: float = 0) -> Response:
        return Response(b"%PDF-1.7 " + b"x" * 5000)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", fake_open)
    request = urllib.request.Request("http://example.com/a.pdf")
    with pytest.raises(WebError) as err:
        _opener(1000)(request, 1.0, True)
    assert err.value.code == "not_text" and reads == []
    assert _opener(1000)(request, 1.0, False).body  # other callers still read it
    assert reads == [1001]


def test_get_page_asks_the_opener_for_text_only() -> None:
    http, opener = make(ok())
    http.get_page("http://example.com/")
    assert opener.text_only is True
    http, opener = make(ok(b"{}", "application/json"))
    http.get_json("https://api.example.com/x", {})
    assert opener.text_only is False


def test_http_error_status() -> None:
    http, _ = make(HttpReply(404, "http://example.com/", "text/html", b""))
    with pytest.raises(WebError) as err:
        http.get_page("http://example.com/")
    assert err.value.code == "http"


def test_sends_the_user_agent() -> None:
    http, opener = make(ok(b"{}", "application/json"))
    http.get_json("https://api.example.com/x", {"q": "a b", "n": 3})
    request = opener.requests[0]
    agent = request.get_header("User-agent")
    assert agent.startswith("Evra/")
    assert "(+https://github.com/Makilesh/Evra)" in agent
    assert request.full_url == "https://api.example.com/x?q=a+b&n=3"


def test_get_json_parses() -> None:
    http, _ = make(ok(b'{"a": 1}', "application/json"))
    assert http.get_json("https://api.example.com/x", {}) == {"a": 1}


def test_get_json_bad_reply() -> None:
    http, _ = make(ok(b"<html>", "text/html"))
    with pytest.raises(WebError) as err:
        http.get_json("https://api.example.com/x", {})
    assert err.value.code == "bad_reply"


def test_timeout() -> None:
    for exc in (TimeoutError(), urllib.error.URLError(TimeoutError())):
        http, _ = make(exc)
        with pytest.raises(WebError) as err:
            http.get_page("http://example.com/")
        assert err.value.code == "timeout"


def test_url_error_is_offline() -> None:
    http, _ = make(urllib.error.URLError(OSError("down")))
    with pytest.raises(WebError) as err:
        http.get_page("http://example.com/")
    assert err.value.code == "offline"


class FakeSocket:
    def __init__(self, peer: str) -> None:
        self.peer = peer
        self.closed = False

    def getpeername(self) -> tuple[str, int]:
        return (self.peer, 80)

    def close(self) -> None:
        self.closed = True


def test_connect_guard_closes_a_socket_that_reached_a_private_peer() -> None:
    sock = FakeSocket("127.0.0.1")
    with pytest.raises(WebError) as err:
        guarded_connect(("rebind.example", 80), 5.0, None, create=lambda *a: sock)
    assert err.value.code == "blocked"
    assert sock.closed


def test_connect_guard_passes_a_public_peer() -> None:
    sock = FakeSocket(PUBLIC)
    got = guarded_connect(("example.com", 80), 5.0, None, create=lambda *a: sock)
    assert got is sock
    assert not sock.closed


def test_connect_guard_unwraps_a_mapped_peer() -> None:
    sock = FakeSocket("::ffff:10.0.0.1")
    with pytest.raises(WebError):
        guarded_connect(("x.example", 80), 5.0, None, create=lambda *a: sock)
    assert sock.closed


@pytest.mark.parametrize(
    "address",
    [
        "2002:7f00:1::1",
        "2001:0:4136:e378:8000:63bf:3fff:fdd2",
        "::127.0.0.1",
        "64:ff9b::7f00:1",
        "64:ff9b:1::1",
    ],
)
def test_ipv6_forms_that_embed_ipv4_are_refused(address: str) -> None:
    assert not public_url(f"http://[{address}]/", resolve)
    http, opener = make(ok())
    with pytest.raises(WebError) as err:
        http.get_page(f"http://[{address}]/")
    assert err.value.code == "blocked"
    assert opener.requests == []


def test_ordinary_global_ipv6_passes() -> None:
    assert public_url("http://[2606:4700:4700::1111]/", resolve)


def test_http_exceptions_become_bad_reply() -> None:
    for exc in (
        http.client.IncompleteRead(b"x"),
        http.client.BadStatusLine("x"),
        http.client.RemoteDisconnected("x"),
    ):
        web, _ = make(exc)
        with pytest.raises(WebError) as err:
            web.get_page("http://example.com/")
        assert err.value.code == "bad_reply"


def test_unicode_error_in_resolve_is_blocked() -> None:
    def bad(host: str) -> list[str]:
        raise UnicodeError("label empty or too long")

    web = WebHttp(resolve=bad, open_url=Opener())
    with pytest.raises(WebError) as err:
        web.get_page("http://a..example/")
    assert err.value.code == "blocked"
    assert not public_url("http://a..example/", bad)


def test_value_error_from_the_opener_is_blocked() -> None:
    web, _ = make(ValueError("bad url"))
    with pytest.raises(WebError) as err:
        web.get_page("http://example.com/")
    assert err.value.code == "blocked"


@pytest.mark.parametrize("host", ["localhost.", "a.localhost", "a.localhost.", "LOCALHOST"])
def test_localhost_names_are_refused_even_with_a_trailing_dot(host: str) -> None:
    assert not public_url(f"http://{host}/", resolve)


def test_http_error_replies_are_closed(monkeypatch: pytest.MonkeyPatch) -> None:
    closed: list[bool] = []

    class Body(io.BytesIO):
        def close(self) -> None:
            closed.append(True)
            super().close()

    def raise_404(self: object, request: object, timeout: float = 0) -> None:
        raise urllib.error.HTTPError("http://example.com/", 404, "x", Message(), Body(b""))

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", raise_404)
    reply = _opener(1000)(urllib.request.Request("http://example.com/"), 1.0)
    assert reply.status == 404
    assert closed


@pytest.mark.parametrize("location", ["http://[", "//[::1"])
def test_malformed_redirect_location_is_blocked(location: str) -> None:
    web, opener = make(HttpReply(302, location, "", b""))
    with pytest.raises(WebError) as err:
        web.get_page("http://example.com/")
    assert err.value.code == "blocked"
    assert len(opener.requests) == 1


def test_get_json_deeply_nested_body_is_bad_reply() -> None:
    web, _ = make(ok(b"[" * 100000, "application/json"))
    with pytest.raises(WebError) as err:
        web.get_json("https://api.example.com/x", {})
    assert err.value.code == "bad_reply"
