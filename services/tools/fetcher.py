"""M5 Tool Layer: the single controlled exit to the internet.

``ToolLayer.fetch`` is the only code in the system that opens outbound HTTP
connections to public sites. For each request it:

1. validates the URL (scheme, credentials, port, allow-list, public DNS);
2. answers from the cache when it can (hits and misses are counted);
3. checks robots.txt for domains that require it;
4. waits for the per-domain rate limit;
5. sends the request with a timeout and no automatic redirects; every
   redirect hop is validated again, so redirects cannot leave the allow-list;
6. retries network errors and 5xx with backoff, honours 429 + Retry-After;
7. reads at most ``max_response_bytes``;
8. sanitises the body (HTML -> text, JSON value by value, injected
   instructions neutralised) and caches successful responses.

Failures never raise to the caller: they come back as ``FetchResponse`` with
``blocked_reason`` (policy refused it) or ``error`` (allowed but failed).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import time
from collections import Counter
from datetime import UTC, datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx
from pydantic import AnyHttpUrl

from schemas.api import FetchMethod, FetchRequest, FetchResponse
from services.storage.cache import Cache, CacheStats, InMemoryCache
from services.tools.auth import AuthProvider, CredentialsMissingError
from services.tools.config import ToolLayerConfig
from services.tools.policy import BlockedError, CheckedUrl, Resolver, UrlPolicy, system_resolver
from services.tools.ratelimit import Clock, DomainRateLimiter, Sleep, parse_retry_after
from services.tools.sanitizer import sanitize_json, sanitize_text

logger = logging.getLogger(__name__)

_SECRET_PARAMS = {"token", "access_token", "key", "api_key", "apikey", "client_secret", "sig"}
_TEXT_TYPES = ("text/", "application/json", "application/xml", "application/xhtml+xml")
_RETRYABLE = {500, 502, 503, 504}
CACHE_PREFIX = "v1:fetch:"


def redact(url: str) -> str:
    """URL for logs: secret-looking query values replaced."""
    parts = urlsplit(url)
    query = [
        (k, "REDACTED" if k.lower() in _SECRET_PARAMS else v) for k, v in parse_qsl(parts.query)
    ]
    return urlunsplit(parts._replace(query=urlencode(query)))


class _FetchFailure(Exception):
    def __init__(self, error: str, status_code: int = 0) -> None:
        super().__init__(error)
        self.error = error
        self.status_code = status_code


class ToolLayer:
    def __init__(
        self,
        config: ToolLayerConfig,
        *,
        cache: Cache | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        resolver: Resolver = system_resolver,
        clock: Clock = time.monotonic,
        sleep: Sleep = asyncio.sleep,
        env: dict[str, str] | None = None,
    ) -> None:
        self.config = config
        self.policy = UrlPolicy(config, resolver)
        self.cache = cache or InMemoryCache()
        self.cache_stats = CacheStats()
        self.limiter = DomainRateLimiter(clock, sleep)
        self.auth = AuthProvider(env)
        self.counts: Counter[tuple[str, str]] = Counter()
        self._sleep = sleep
        self._robots: dict[str, tuple[RobotFileParser | None, float]] = {}
        self._clock = clock
        self._client = httpx.AsyncClient(
            transport=transport,
            follow_redirects=False,
            timeout=httpx.Timeout(config.timeout_seconds),
            headers={"User-Agent": config.user_agent, "Accept-Encoding": "gzip, deflate"},
        )

    async def close(self) -> None:
        await self._client.aclose()

    # ------------------------------------------------------------------ public

    async def fetch(self, request: FetchRequest) -> FetchResponse:
        url = str(request.url)
        try:
            checked = await self.policy.check(url)
            if checked.rule.purpose != request.purpose.value:
                raise BlockedError(
                    "purpose_mismatch",
                    f"{checked.host} is a {checked.rule.purpose} host, "
                    f"not for purpose {request.purpose.value}",
                )
            if checked.rule.purpose == "source" and checked.rule.source is not request.source:
                served = checked.rule.source.value if checked.rule.source else "nothing"
                asked = request.source.value if request.source else "none"
                raise BlockedError(
                    "source_mismatch", f"{checked.host} serves {served}, not {asked}"
                )
            if request.method is FetchMethod.POST and not checked.rule.allow_post:
                raise BlockedError("method_not_allowed", f"POST is not allowed for {checked.host}")
        except BlockedError as exc:
            return self._blocked(url, exc)

        body_json = (
            json.dumps(request.json_body, sort_keys=True, separators=(",", ":"))
            if request.json_body is not None
            else ""
        )
        method = request.method.value.upper()
        key = (
            CACHE_PREFIX
            + hashlib.sha256(f"{method} {checked.url} {body_json}".strip().encode()).hexdigest()
        )
        if request.use_cache:
            raw = await self.cache.get(key)
            self.cache_stats.record("fetch", raw is not None)
            if raw is not None:
                self._count(checked.host, "cache_hit")
                cached = FetchResponse.model_validate_json(raw)
                return cached.model_copy(update={"from_cache": True})

        try:
            if checked.rule.robots and not await self._robots_allow(checked):
                raise BlockedError("robots_disallowed", checked.path_and_query)
            response = await self._get(checked, method, request.json_body)
        except BlockedError as exc:
            return self._blocked(url, exc)
        except _FetchFailure as exc:
            self._count(checked.host, "error")
            logger.warning("fetch failed", extra={"url": redact(url), "error": exc.error})
            return FetchResponse(
                url=AnyHttpUrl(url),
                status_code=exc.status_code,
                text="",
                error=exc.error,
                fetched_at=datetime.now(UTC),
            )

        self._count(checked.host, "ok" if response.ok else f"http_{response.status_code}")
        if response.ok and request.use_cache:
            await self.cache.set(key, response.model_dump_json(), self.config.cache_ttl_seconds)
        return response

    def render_metrics(self, service: str) -> str:
        lines = [
            "# HELP tool_fetch_total M5 fetches by host and result.",
            "# TYPE tool_fetch_total counter",
        ]
        for (host, result), count in sorted(self.counts.items()):
            lines.append(
                f'tool_fetch_total{{service="{service}",host="{host}",result="{result}"}} {count}'
            )
        return "\n".join(lines) + "\n" + self.cache_stats.render(service)

    # ----------------------------------------------------------------- helpers

    def _count(self, host: str, result: str) -> None:
        self.counts[(host, result)] += 1

    def _blocked(self, url: str, exc: BlockedError) -> FetchResponse:
        host = (urlsplit(url).hostname or "?").lower()
        self._count(host, f"blocked_{exc.reason}")
        logger.info("fetch blocked", extra={"url": redact(url), "reason": exc.reason})
        return FetchResponse(
            url=AnyHttpUrl(url),
            status_code=0,
            text="",
            blocked_reason=str(exc),
            fetched_at=datetime.now(UTC),
        )

    async def _send(
        self,
        checked: CheckedUrl,
        method: str = "GET",
        data: dict[str, str] | None = None,
        extra_headers: dict[str, str] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> tuple[httpx.Response, bytes]:
        cap = checked.rule.max_retry_after_seconds
        if cap is not None and self.limiter.pause_remaining(checked.host) > cap:
            # A model host still paused by an earlier 429: fail fast so the agent
            # uses its rules instead of queueing behind a long Retry-After.
            raise BlockedError("rate_limited", "host paused after 429")
        await self.limiter.acquire(checked.host, checked.rule.min_interval_seconds)
        headers = dict(extra_headers or {})
        try:
            headers.update(await self.auth.headers(checked.rule.auth, self._request_token))
        except CredentialsMissingError as exc:
            raise BlockedError("credentials_not_configured", str(exc)) from exc
        request = self._client.build_request(
            method, checked.url, headers=headers, data=data, json=json_body
        )
        try:
            response = await self._client.send(request, stream=True)
        except httpx.TimeoutException as exc:
            raise _FetchFailure("timeout") from exc
        except httpx.HTTPError as exc:
            raise _FetchFailure(f"network_error: {type(exc).__name__}") from exc
        try:
            body = bytearray()
            async for chunk in response.aiter_bytes():
                body.extend(chunk)
                if len(body) > self.config.max_response_bytes:
                    raise _FetchFailure("response_too_large", response.status_code)
        except httpx.HTTPError as exc:
            raise _FetchFailure(f"network_error: {type(exc).__name__}") from exc
        finally:
            await response.aclose()
        return response, bytes(body)

    async def _get(
        self, checked: CheckedUrl, method: str = "GET", json_body: dict[str, Any] | None = None
    ) -> FetchResponse:
        attempt = 0
        hops = 0
        current = checked
        while True:
            try:
                response, body = await self._send(current, method, json_body=json_body)
            except _FetchFailure as exc:
                if exc.error == "response_too_large" or attempt >= self.config.max_retries:
                    raise
                attempt += 1
                await self._sleep(self.config.retry_backoff_seconds * 2 ** (attempt - 1))
                continue

            status = response.status_code
            if status in (301, 302, 303, 307, 308):
                if method != "GET":
                    # A redirected POST would resend the body somewhere else: never follow it.
                    raise _FetchFailure("redirect_not_followed_for_post", status)
                location = response.headers.get("location")
                if not location:
                    raise _FetchFailure("redirect_without_location", status)
                hops += 1
                if hops > self.config.max_redirects:
                    raise _FetchFailure("too_many_redirects", status)
                target = urljoin(current.url, location)
                try:
                    current = await self.policy.check(target)
                except BlockedError as exc:
                    raise BlockedError("redirect_not_allowed", f"{exc.reason}: {target}") from exc
                continue

            if status == 429:
                wait = parse_retry_after(response.headers.get("retry-after"))
                wait = self.config.retry_backoff_seconds if wait is None else wait
                self.limiter.back_off(current.host, wait)
                cap = current.rule.max_retry_after_seconds
                cap = self.config.max_retry_after_seconds if cap is None else cap
                if attempt >= self.config.max_retries or wait > cap:
                    raise BlockedError("rate_limited", f"retry after {wait:.0f}s")
                attempt += 1
                continue

            if status in _RETRYABLE and attempt < self.config.max_retries:
                attempt += 1
                await self._sleep(self.config.retry_backoff_seconds * 2 ** (attempt - 1))
                continue

            return self._to_response(current, response, body)

    def _to_response(
        self, checked: CheckedUrl, response: httpx.Response, body: bytes
    ) -> FetchResponse:
        content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
        now = datetime.now(UTC)
        if not 200 <= response.status_code < 300:
            return FetchResponse(
                url=AnyHttpUrl(checked.url),
                status_code=response.status_code,
                content_type=content_type,
                text="",
                error=f"http_{response.status_code}",
                fetched_at=now,
            )
        if content_type and not content_type.startswith(_TEXT_TYPES):
            return FetchResponse(
                url=AnyHttpUrl(checked.url),
                status_code=response.status_code,
                content_type=content_type,
                text="",
                error="unsupported_content_type",
                fetched_at=now,
            )
        try:
            text = body.decode(response.encoding or "utf-8", errors="replace")
            if content_type == "application/json":
                cleaned = sanitize_json(text)
            else:
                cleaned = sanitize_text(
                    text, html="html" in content_type or "<html" in text[:500].lower()
                )
        except ValueError:
            return FetchResponse(
                url=AnyHttpUrl(checked.url),
                status_code=response.status_code,
                content_type=content_type,
                text="",
                error="malformed_response",
                fetched_at=now,
            )
        if cleaned.injections_removed:
            self._count(checked.host, "injection_neutralised")
            logger.warning(
                "instruction-like text removed",
                extra={"url": redact(checked.url), "count": cleaned.injections_removed},
            )
        return FetchResponse(
            url=AnyHttpUrl(checked.url),
            status_code=response.status_code,
            content_type=content_type,
            text=cleaned.text,
            sanitised=True,
            injections_removed=cleaned.injections_removed,
            fetched_at=now,
        )

    async def _robots_allow(self, checked: CheckedUrl) -> bool:
        """RFC 9309: 2xx -> obey rules; 4xx -> no rules (allowed); 5xx or network
        error -> assume full disallow. Cached per host."""
        cached = self._robots.get(checked.host)
        if cached and cached[1] > self._clock():
            parser = cached[0]
        else:
            parser = await self._load_robots(checked)
            self._robots[checked.host] = (
                parser,
                self._clock() + self.config.robots_cache_ttl_seconds,
            )
        if parser is None:
            return False
        return parser.can_fetch(self.config.user_agent, checked.url)

    async def _load_robots(self, checked: CheckedUrl) -> RobotFileParser | None:
        robots_url = f"https://{checked.host}/robots.txt"
        robots = CheckedUrl(
            url=robots_url, host=checked.host, path_and_query="/robots.txt", rule=checked.rule
        )
        parser = RobotFileParser()
        try:
            response, body = await self._send(robots)
        except _FetchFailure:
            return None
        if 400 <= response.status_code < 500:
            parser.parse([])
            return parser
        if not 200 <= response.status_code < 300:
            return None
        parser.parse(body.decode("utf-8", errors="replace").splitlines())
        return parser

    async def _request_token(
        self, url: str, headers: dict[str, str], form: dict[str, str]
    ) -> dict[str, Any]:
        checked = await self.policy.check(url, allow_internal=True)
        # The token endpoint itself carries no auth rule, so no recursion.
        bare = CheckedUrl(
            url=checked.url,
            host=checked.host,
            path_and_query=checked.path_and_query,
            rule=checked.rule.model_copy(update={"auth": None}),
        )
        response, body = await self._send(bare, "POST", data=form, extra_headers=headers)
        if response.status_code != 200:
            raise CredentialsMissingError(f"token endpoint answered {response.status_code}")
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise CredentialsMissingError("unexpected token response")
        return payload
