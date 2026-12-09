"""Guarded HTTP for Web answers: standard library only, no proxies, redirects followed by hand.

Every URL, including each redirect target, must be a public http(s) address. A pasted link can
therefore never reach this PC's own services (Ollama on 127.0.0.1), the LAN or a cloud metadata
address. Bodies are capped; nothing here logs a URL or page text.
"""

from __future__ import annotations

import ipaddress
import json
import socket
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import urlencode, urljoin, urlsplit

from evra import __version__
from evra.constants import APP_NAME, REPO_URL

USER_AGENT = f"{APP_NAME}/{__version__} (+{REPO_URL})"

ErrorCode = Literal["blocked", "timeout", "http", "too_big", "not_text", "bad_reply", "offline"]


class WebError(Exception):
    def __init__(self, code: ErrorCode) -> None:
        super().__init__(code)
        self.code: ErrorCode = code


@dataclass(frozen=True)
class HttpReply:
    """One reply. For a 3xx reply, `url` holds the Location header (otherwise the URL asked)."""

    status: int
    url: str
    content_type: str
    body: bytes


Resolve = Callable[[str], list[str]]
Open = Callable[[urllib.request.Request, float], HttpReply]


def default_resolve(host: str) -> list[str]:
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return [str(info[4][0]) for info in infos]


def _is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_global


def _check(url: str, resolve: Resolve) -> bool:
    """True when `url` is public http(s). Raises OSError when its host cannot be resolved."""
    try:
        parts = urlsplit(url)
        host = parts.hostname
        _ = parts.port  # raises on a bad port
    except ValueError:
        return False
    if parts.scheme not in ("http", "https") or not host:
        return False
    if host == "localhost" or host.endswith(".localhost"):
        return False
    try:
        ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        pass
    else:
        return _is_public(host)
    addresses = resolve(host)
    return bool(addresses) and all(_is_public(a) for a in addresses)


def public_url(url: str, resolve: Resolve) -> bool:
    """True when `url` is http(s) and every address its host has is a public one."""
    try:
        return _check(url, resolve)
    except OSError:
        return False


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None  # urllib then raises HTTPError for the 3xx


def _opener(max_bytes: int) -> Open:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirects())

    def open_url(request: urllib.request.Request, timeout: float) -> HttpReply:
        try:
            with opener.open(request, timeout=timeout) as response:
                return HttpReply(
                    response.status,
                    request.full_url,
                    response.headers.get("Content-Type", ""),
                    response.read(max_bytes + 1),
                )
        except urllib.error.HTTPError as err:
            if 300 <= err.code < 400:
                location = err.headers.get("Location", "")
                return HttpReply(err.code, location, "", b"")
            return HttpReply(err.code, request.full_url, "", b"")

    return open_url


class WebHttp:
    def __init__(
        self,
        *,
        resolve: Resolve = default_resolve,
        open_url: Open | None = None,
        timeout_s: float = 10.0,
        max_bytes: int = 2_000_000,
        max_redirects: int = 3,
    ) -> None:
        self._resolve = resolve
        self._open = open_url if open_url is not None else _opener(max_bytes)
        self._timeout = timeout_s
        self._max_bytes = max_bytes
        self._max_redirects = max_redirects

    def get_json(self, url: str, params: Mapping[str, str | int]) -> Any:
        full = f"{url}?{urlencode(params)}" if params else url
        reply = self._fetch(full)
        try:
            return json.loads(reply.body)
        except ValueError as err:
            raise WebError("bad_reply") from err

    def get_page(self, url: str) -> HttpReply:
        reply = self._fetch(url)
        kind = reply.content_type.split(";", 1)[0].strip().lower()
        if not (kind.startswith("text/") or kind == "application/xhtml+xml"):
            raise WebError("not_text")
        return reply

    def _fetch(self, url: str) -> HttpReply:
        current = url
        for _ in range(self._max_redirects + 1):
            try:
                allowed = _check(current, self._resolve)
            except OSError as err:
                raise WebError("offline") from err
            if not allowed:
                raise WebError("blocked")
            request = urllib.request.Request(
                current, headers={"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
            )
            try:
                reply = self._open(request, self._timeout)
            except TimeoutError as err:
                raise WebError("timeout") from err
            except urllib.error.URLError as err:
                if isinstance(err.reason, TimeoutError):
                    raise WebError("timeout") from err
                raise WebError("offline") from err
            except OSError as err:
                raise WebError("offline") from err
            if 300 <= reply.status < 400:
                if not reply.url:
                    raise WebError("http")
                current = urljoin(current, reply.url)
                continue
            if reply.status >= 400 or reply.status < 200:
                raise WebError("http")
            if len(reply.body) > self._max_bytes:
                raise WebError("too_big")
            return reply
        raise WebError("http")
