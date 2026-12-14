"""SSRF-safe outbound HTTP (blueprint §14.3).

Validation happens at *connection time* inside a custom httpcore network
backend: the hostname is resolved once, every resolved address is checked
against private/loopback/link-local/metadata ranges, and the socket connects to
that same validated IP. This closes DNS-rebinding (validate-then-resolve-again)
gaps. Redirects are followed manually so every hop is re-validated. TLS still
verifies the certificate for the original hostname (SNI uses the URL host).

Environment proxies are deliberately ignored (``trust_env=False``): a proxy
would resolve names itself and bypass this check. If egress must go through a
proxy, that proxy has to enforce equivalent rules.
"""

from __future__ import annotations

import ipaddress
import socket
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urljoin, urlsplit

import anyio
import httpcore
import httpx

MAX_REDIRECTS = 3
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
ALLOWED_CONTENT_TYPES = (
    "text/html",
    "text/plain",
    "application/xhtml+xml",
    "application/json",
    "text/markdown",
)


class URLBlockedError(ValueError):
    pass


def ip_is_public(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or ip in ipaddress.ip_network("100.64.0.0/10")  # CGNAT
        or ip in ipaddress.ip_network("169.254.0.0/16")
    )  # cloud metadata


def check_url(
    url: str,
    *,
    allow_http: bool,
    allow_domains: Iterable[str] = (),
    deny_domains: Iterable[str] = (),
) -> str:
    parts = urlsplit(url)
    if parts.scheme not in (("https", "http") if allow_http else ("https",)):
        raise URLBlockedError(f"scheme '{parts.scheme}' not allowed")
    if not parts.hostname:
        raise URLBlockedError("URL has no host")
    if parts.username or parts.password:
        raise URLBlockedError("credentials in URLs are not allowed")
    host = parts.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".internal", ".local")):
        raise URLBlockedError("internal hostnames are not allowed")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and not ip_is_public(literal):
        raise URLBlockedError("private or reserved address")

    def matches(domains: Iterable[str]) -> bool:
        return any(host == d or host.endswith("." + d) for d in (x.lower() for x in domains))

    deny = list(deny_domains)
    allow = list(allow_domains)
    if deny and matches(deny):
        raise URLBlockedError("domain is on the deny list")
    if allow and not matches(allow):
        raise URLBlockedError("domain is not on the research allow list")
    return host


class SafeNetworkBackend(httpcore.AsyncNetworkBackend):
    """Resolve, validate, then connect to the validated IP (no second lookup)."""

    def __init__(self) -> None:
        self._inner = httpcore.AnyIOBackend()

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,  # noqa: ASYNC109 - signature fixed by httpcore
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        infos = await anyio.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        addrs = []
        for _family, _type, _proto, _canon, sockaddr in infos:
            ip = ipaddress.ip_address(sockaddr[0])
            if not ip_is_public(ip):
                raise httpcore.ConnectError(f"blocked non-public address for {host}")
            addrs.append(str(ip))
        if not addrs:
            raise httpcore.ConnectError(f"could not resolve {host}")
        return await self._inner.connect_tcp(
            addrs[0],
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


def safe_client(
    timeout_s: float = 15.0, *, user_agent: str = "AgentHive-Research/1.0"
) -> httpx.AsyncClient:
    transport = httpx.AsyncHTTPTransport(retries=0)
    # httpx does not expose network_backend; replace its pool with an equivalent one.
    transport._pool = httpcore.AsyncConnectionPool(
        ssl_context=httpx.create_ssl_context(),
        network_backend=SafeNetworkBackend(),
        max_connections=20,
    )
    return httpx.AsyncClient(
        transport=transport,
        timeout=timeout_s,
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": user_agent},
    )


@dataclass(frozen=True, slots=True)
class FetchResult:
    url: str
    status: int
    content_type: str
    text: str
    truncated: bool


async def safe_get(
    client: httpx.AsyncClient,
    url: str,
    *,
    allow_http: bool,
    allow_domains: Iterable[str] = (),
    deny_domains: Iterable[str] = (),
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> FetchResult:
    current = url
    for _hop in range(MAX_REDIRECTS + 1):
        check_url(
            current, allow_http=allow_http, allow_domains=allow_domains, deny_domains=deny_domains
        )
        async with client.stream("GET", current) as resp:
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get("location")
                if not location:
                    raise URLBlockedError("redirect without location")
                current = urljoin(current, location)
                continue
            ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
            if resp.status_code < 400 and ctype not in ALLOWED_CONTENT_TYPES:
                raise URLBlockedError(f"content type '{ctype}' not allowed")
            body = bytearray()
            truncated = False
            async for chunk in resp.aiter_bytes():
                body.extend(chunk)
                if len(body) > max_bytes:
                    truncated = True
                    del body[max_bytes:]
                    break
            encoding = resp.encoding or "utf-8"
            return FetchResult(
                url=str(resp.url),
                status=resp.status_code,
                content_type=ctype,
                text=body.decode(encoding, errors="replace"),
                truncated=truncated,
            )
    raise URLBlockedError("too many redirects")
