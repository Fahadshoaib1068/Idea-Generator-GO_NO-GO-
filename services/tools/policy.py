"""URL safety: which URLs M5 may fetch at all.

Checked for the requested URL **and for every redirect hop**, so a redirect can
never leave the allow-list. Blocks:

- schemes other than https (http too, unless ``require_https`` is false)
- user:password@ in URLs, non-default ports
- hosts not on the allow-list (exact match)
- IP literals, and host names that resolve to private, loopback, link-local,
  multicast or reserved addresses (SSRF / DNS-rebinding protection)
"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from services.tools.config import DomainRule, ToolLayerConfig

Resolver = Callable[[str], Awaitable[list[str]]]


class BlockedError(Exception):
    """The request is not allowed; ``reason`` is a short machine-readable code."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.detail = detail


@dataclass(frozen=True)
class CheckedUrl:
    url: str
    host: str
    path_and_query: str
    rule: DomainRule


async def system_resolver(host: str) -> list[str]:
    loop = asyncio.get_running_loop()
    infos = await loop.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return sorted({str(info[4][0]) for info in infos})


def _is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return not (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


class UrlPolicy:
    def __init__(self, config: ToolLayerConfig, resolver: Resolver = system_resolver) -> None:
        self._config = config
        self._resolver = resolver

    async def check(self, url: str, *, allow_internal: bool = False) -> CheckedUrl:
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError as exc:
            raise BlockedError("unsafe_url", "malformed URL") from exc
        scheme = parts.scheme.lower()
        allowed_schemes = {"https"} if self._config.require_https else {"https", "http"}
        if scheme not in allowed_schemes:
            raise BlockedError("unsafe_url", f"scheme {scheme or '(none)'} not allowed")
        if parts.username or parts.password:
            raise BlockedError("unsafe_url", "credentials in URL")
        host = (parts.hostname or "").lower().rstrip(".")
        if not host:
            raise BlockedError("unsafe_url", "no host")
        if port is not None and port != {"https": 443, "http": 80}[scheme]:
            raise BlockedError("unsafe_url", f"port {port} not allowed")
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise BlockedError("unsafe_url", "IP-address URLs are not allowed")

        rule = self._config.rule_for(host)
        if rule is None:
            raise BlockedError("domain_not_allowed", host)
        if rule.internal_only and not allow_internal:
            raise BlockedError("domain_not_allowed", f"{host} is internal to M5")

        try:
            addresses = await self._resolver(host)
        except OSError as exc:
            raise BlockedError("dns_failure", host) from exc
        if not addresses or not all(_is_public(a) for a in addresses):
            raise BlockedError("unsafe_destination", f"{host} resolves to a non-public address")

        path = parts.path or "/"
        if parts.query:
            path = f"{path}?{parts.query}"
        return CheckedUrl(url=parts.geturl(), host=host, path_and_query=path, rule=rule)
