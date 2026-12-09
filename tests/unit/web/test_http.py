import socket
import urllib.error
import urllib.request

import pytest

from evra.web.http import HttpReply, WebError, WebHttp, public_url

PUBLIC = "93.184.216.34"


def resolve(host: str) -> list[str]:
    return {"evil.example": ["10.0.0.5"]}.get(host, [PUBLIC])


class Opener:
    def __init__(self, *replies: HttpReply | Exception) -> None:
        self.replies = list(replies)
        self.requests: list[urllib.request.Request] = []

    def __call__(self, request: urllib.request.Request, timeout: float) -> HttpReply:
        self.requests.append(request)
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


def test_caps_the_body() -> None:
    http, _ = make(ok(b"x" * 2_000_001))
    with pytest.raises(WebError) as err:
        http.get_page("http://example.com/")
    assert err.value.code == "too_big"


def test_body_at_the_cap_is_fine() -> None:
    http, _ = make(ok(b"x" * 2_000_000))
    assert len(http.get_page("http://example.com/").body) == 2_000_000


def test_get_page_skips_non_text() -> None:
    http, _ = make(ok(b"%PDF", "application/pdf"))
    with pytest.raises(WebError) as err:
        http.get_page("http://example.com/")
    assert err.value.code == "not_text"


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
