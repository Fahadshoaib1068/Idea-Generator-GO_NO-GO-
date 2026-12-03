"""M5 Tool Layer behaviour, entirely against a fake internet."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx
import pytest
from fakes import FakeClock, FakeWeb, make_layer, tool_config
from pydantic import AnyHttpUrl

from schemas.api import FetchMethod, FetchRequest
from schemas.common import Source
from services.storage.cache import InMemoryCache
from services.tools.config import DomainRule
from services.tools.fetcher import redact
from services.tools.ratelimit import parse_retry_after

pytestmark = pytest.mark.anyio

ALGOLIA = "https://hn.algolia.com/api/v1/search?query=notes"
GITHUB = "https://api.github.com/search/repositories?q=notes"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def req(url: str, source: Source = Source.HACKERNEWS, **kw: Any) -> FetchRequest:
    return FetchRequest(url=AnyHttpUrl(url), source=source, **kw)


def page(status: int, body: str = "", **headers: str) -> Any:
    return lambda _: httpx.Response(status, text=body, headers=headers)


# --- allow-list and URL safety ---------------------------------------------------


async def test_allowed_domain_is_fetched_and_sanitised() -> None:
    web = FakeWeb()
    web.json(ALGOLIA, {"hits": [{"title": "Notes app"}]})
    result = await make_layer(web).fetch(req(ALGOLIA))
    assert result.ok and result.status_code == 200
    assert result.sanitised and result.content_type == "application/json"
    assert '"Notes app"' in result.text
    assert web.requests[0].headers["user-agent"].startswith("idea-validator")


@pytest.mark.parametrize(
    ("url", "reason"),
    [
        ("https://example.com/x", "domain_not_allowed"),
        ("https://evil.hn.algolia.com/api", "domain_not_allowed"),  # exact host match only
        ("https://hn.algolia.com.evil.com/api", "domain_not_allowed"),
        ("http://hn.algolia.com/api/v1/search", "unsafe_url"),  # https only
        ("https://user:pw@hn.algolia.com/api", "unsafe_url"),
        ("https://hn.algolia.com:8443/api", "unsafe_url"),
        ("https://127.0.0.1/admin", "unsafe_url"),
        ("https://[::1]/admin", "unsafe_url"),
        ("https://www.reddit.com/r/startups.json", "domain_not_allowed"),  # M5-internal host
    ],
)
async def test_blocked_urls_never_reach_the_network(url: str, reason: str) -> None:
    web = FakeWeb()
    result = await make_layer(web).fetch(req(url, source=Source.HACKERNEWS))
    assert result.blocked_reason and result.blocked_reason.startswith(reason)
    assert result.status_code == 0 and not result.ok
    assert web.requests == []


async def test_host_resolving_to_private_address_is_blocked() -> None:
    async def rebinding(host: str) -> list[str]:
        return ["10.0.0.5"]

    web = FakeWeb()
    result = await make_layer(web, resolver=rebinding).fetch(req(ALGOLIA))
    assert result.blocked_reason.startswith("unsafe_destination")
    assert web.requests == []


async def test_source_must_match_the_domain() -> None:
    web = FakeWeb()
    result = await make_layer(web).fetch(req(GITHUB, source=Source.HACKERNEWS))
    assert result.blocked_reason.startswith("source_mismatch")


# --- redirects ---------------------------------------------------------------------


async def test_redirect_inside_allow_list_is_followed() -> None:
    web = FakeWeb()
    target = "https://hn.algolia.com/api/v1/search?query=notes&page=0"
    web.add(ALGOLIA, page(302, location=target))
    web.json(target, {"hits": []})
    result = await make_layer(web).fetch(req(ALGOLIA))
    assert result.ok and str(result.url) == target


async def test_redirect_cannot_leave_the_allow_list() -> None:
    web = FakeWeb()
    web.add(ALGOLIA, page(301, location="https://evil.example.com/steal"))
    result = await make_layer(web).fetch(req(ALGOLIA))
    assert result.blocked_reason.startswith("redirect_not_allowed")
    assert [str(r.url) for r in web.requests] == [ALGOLIA]


async def test_redirect_to_private_ip_is_blocked() -> None:
    web = FakeWeb()
    web.add(ALGOLIA, page(307, location="https://169.254.169.254/latest/meta-data"))
    result = await make_layer(web).fetch(req(ALGOLIA))
    assert result.blocked_reason.startswith("redirect_not_allowed")


async def test_redirect_loop_stops() -> None:
    web = FakeWeb()
    web.add(ALGOLIA, page(302, location=ALGOLIA))
    result = await make_layer(web).fetch(req(ALGOLIA))
    assert result.error == "too_many_redirects"
    assert web.calls(ALGOLIA) == 4  # first request + max_redirects (3)


# --- robots.txt ----------------------------------------------------------------------


def robots_config() -> Any:
    config = tool_config()
    domains = dict(config.domains)
    domains["hn.algolia.com"] = DomainRule(
        source=Source.HACKERNEWS, min_interval_seconds=0, robots=True
    )
    return config.model_copy(update={"domains": domains})


ROBOTS = "https://hn.algolia.com/robots.txt"


async def test_robots_disallow_is_respected_and_cached() -> None:
    web = FakeWeb()
    web.add(ROBOTS, page(200, "User-agent: *\nDisallow: /private\n"))
    web.json("https://hn.algolia.com/public", {"ok": True})
    layer = make_layer(web, config=robots_config())
    blocked = await layer.fetch(req("https://hn.algolia.com/private/data"))
    allowed = await layer.fetch(req("https://hn.algolia.com/public"))
    assert blocked.blocked_reason.startswith("robots_disallowed")
    assert allowed.ok
    assert web.calls(ROBOTS) == 1, "robots.txt is cached per host"
    assert web.calls("https://hn.algolia.com/private/data") == 0


@pytest.mark.parametrize(("status", "allowed"), [(404, True), (403, True), (503, False)])
async def test_robots_status_handling(status: int, allowed: bool) -> None:
    # RFC 9309: 4xx = no restrictions, 5xx = assume everything is disallowed.
    web = FakeWeb()
    web.add(ROBOTS, page(status))
    web.json("https://hn.algolia.com/public", {"ok": True})
    result = await make_layer(web, config=robots_config()).fetch(
        req("https://hn.algolia.com/public")
    )
    assert result.ok is allowed
    if not allowed:
        assert result.blocked_reason.startswith("robots_disallowed")


# --- rate limits, retries, timeouts, 429 ---------------------------------------------


async def test_per_domain_rate_limit_spaces_requests() -> None:
    web, clock = FakeWeb(), FakeClock()
    web.json(GITHUB, {"items": []})
    web.json(GITHUB + "&page=2", {"items": []})
    web.json(ALGOLIA, {"hits": []})
    layer = make_layer(web, clock)
    await layer.fetch(req(GITHUB, source=Source.GITHUB))
    await layer.fetch(req(ALGOLIA))  # another host: no wait
    await layer.fetch(req(GITHUB + "&page=2", source=Source.GITHUB))
    assert clock.sleeps == [pytest.approx(6.0)]  # api.github.com min interval
    assert layer.limiter.waited_seconds == {"api.github.com": pytest.approx(6.0)}


async def test_timeouts_are_retried_then_reported() -> None:
    web, clock = FakeWeb(), FakeClock()

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow", request=request)

    web.add(ALGOLIA, slow)
    result = await make_layer(web, clock).fetch(req(ALGOLIA))
    assert result.error == "timeout" and result.status_code == 0
    assert web.calls(ALGOLIA) == 3  # 1 + max_retries (2)
    assert 0.5 in clock.sleeps and 1.0 in clock.sleeps  # exponential backoff


async def test_server_errors_are_retried_until_success() -> None:
    web = FakeWeb()
    ok = httpx.Response(200, json={"hits": []})
    web.add(ALGOLIA, [page(503), page(502), lambda _: ok])
    result = await make_layer(web).fetch(req(ALGOLIA))
    assert result.ok and web.calls(ALGOLIA) == 3


async def test_network_errors_become_an_error_response() -> None:
    web = FakeWeb()

    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    web.add(ALGOLIA, refused)
    result = await make_layer(web).fetch(req(ALGOLIA))
    assert result.error == "network_error: ConnectError"


async def test_429_with_retry_after_waits_and_retries() -> None:
    web, clock = FakeWeb(), FakeClock()
    web.add(
        ALGOLIA,
        [page(429, **{"retry-after": "7"}), lambda _: httpx.Response(200, json={"hits": []})],
    )
    result = await make_layer(web, clock).fetch(req(ALGOLIA))
    assert result.ok
    assert pytest.approx(7.0, abs=0.01) in clock.sleeps


async def test_429_with_long_retry_after_gives_up_politely() -> None:
    web = FakeWeb()
    web.add(ALGOLIA, page(429, **{"retry-after": "3600"}))
    result = await make_layer(web).fetch(req(ALGOLIA))
    assert result.blocked_reason.startswith("rate_limited")
    assert web.calls(ALGOLIA) == 1


async def test_host_with_a_wait_cap_fails_fast_while_paused() -> None:
    """Model hosts (max_retry_after_seconds set): after a long 429 the next call is
    refused at once instead of queueing behind the pause, so agents use their rules."""
    config = tool_config()
    domains = dict(config.domains)
    domains["hn.algolia.com"] = DomainRule(
        source=Source.HACKERNEWS, min_interval_seconds=0, max_retry_after_seconds=5
    )
    web, clock = FakeWeb(), FakeClock()
    web.add(ALGOLIA, page(429, **{"retry-after": "240"}))
    layer = make_layer(web, clock, config.model_copy(update={"domains": domains}))
    first = await layer.fetch(req(ALGOLIA, use_cache=False))
    second = await layer.fetch(req(ALGOLIA, use_cache=False))
    assert first.blocked_reason.startswith("rate_limited")
    assert second.blocked_reason.startswith("rate_limited")
    assert web.calls(ALGOLIA) == 1 and clock.sleeps == []


def test_retry_after_parsing() -> None:
    from datetime import UTC, datetime

    now = datetime(2026, 11, 30, 12, 0, 0, tzinfo=UTC)
    assert parse_retry_after("120") == 120
    assert parse_retry_after("Mon, 30 Nov 2026 12:00:30 GMT", now) == pytest.approx(30)
    assert parse_retry_after("soon") is None and parse_retry_after(None) is None


# --- response handling ---------------------------------------------------------------


async def test_oversized_responses_are_cut_off() -> None:
    web = FakeWeb()
    web.add(ALGOLIA, page(200, "x" * 5000, **{"content-type": "text/plain"}))
    result = await make_layer(web, config=tool_config(max_response_bytes=1000)).fetch(req(ALGOLIA))
    assert result.error == "response_too_large" and result.text == ""


@pytest.mark.parametrize(
    ("headers", "body", "error"),
    [
        ({"content-type": "image/png"}, "\x89PNG", "unsupported_content_type"),
        ({"content-type": "application/json"}, "{not json", "malformed_response"),
    ],
)
async def test_unusable_bodies_are_rejected(headers: dict[str, str], body: str, error: str) -> None:
    web = FakeWeb()
    web.add(ALGOLIA, page(200, body, **headers))
    result = await make_layer(web).fetch(req(ALGOLIA))
    assert result.error == error


async def test_http_errors_are_reported_not_raised() -> None:
    web = FakeWeb()
    web.add(ALGOLIA, page(404, "gone"))
    result = await make_layer(web).fetch(req(ALGOLIA))
    assert (result.status_code, result.error, result.text) == (404, "http_404", "")


# --- cache --------------------------------------------------------------------------


async def test_cache_hit_miss_and_expiry() -> None:
    web, clock = FakeWeb(), FakeClock()
    web.json(ALGOLIA, {"hits": []})
    layer = make_layer(web, clock, cache=InMemoryCache(clock=clock))
    first = await layer.fetch(req(ALGOLIA))
    second = await layer.fetch(req(ALGOLIA))
    assert (first.from_cache, second.from_cache) == (False, True)
    assert web.calls(ALGOLIA) == 1
    metrics = layer.render_metrics("tools")
    assert 'namespace="fetch",result="hit"} 1' in metrics
    assert 'namespace="fetch",result="miss"} 1' in metrics
    assert 'host="hn.algolia.com",result="cache_hit"} 1' in metrics

    clock.now += layer.config.cache_ttl_seconds + 1
    third = await layer.fetch(req(ALGOLIA))
    assert not third.from_cache and web.calls(ALGOLIA) == 2, "expired entries are refetched"


async def test_cache_can_be_bypassed_and_errors_are_not_cached() -> None:
    web = FakeWeb()
    web.add(ALGOLIA, [page(404), lambda _: httpx.Response(200, json={"hits": []})])
    layer = make_layer(web)
    assert (await layer.fetch(req(ALGOLIA))).error == "http_404"
    assert (await layer.fetch(req(ALGOLIA))).ok  # 404 was not cached
    await layer.fetch(req(ALGOLIA, use_cache=False))
    assert web.calls(ALGOLIA) == 3


# --- credentials ----------------------------------------------------------------------


async def test_api_keys_are_sent_but_never_logged(caplog: pytest.LogCaptureFixture) -> None:
    web = FakeWeb()
    web.json(GITHUB, {"items": []})
    layer = make_layer(web, env={"GITHUB_TOKEN": "ghp_supersecret"})
    with caplog.at_level(logging.DEBUG):
        await layer.fetch(req(GITHUB, source=Source.GITHUB))
        await layer.fetch(req("https://example.com/?token=abc", source=Source.GITHUB))
    assert web.requests[0].headers["authorization"] == "Bearer ghp_supersecret"
    assert "ghp_supersecret" not in caplog.text
    assert redact("https://x.io/a?token=abc&q=1") == "https://x.io/a?token=REDACTED&q=1"


REDDIT = "https://oauth.reddit.com/search?q=notes"
TOKEN = "https://www.reddit.com/api/v1/access_token"


async def test_reddit_without_credentials_is_blocked_not_crashed() -> None:
    web = FakeWeb()
    result = await make_layer(web).fetch(req(REDDIT, source=Source.REDDIT))
    assert result.blocked_reason.startswith("credentials_not_configured")
    assert web.requests == []


async def test_reddit_app_token_is_fetched_once_and_used() -> None:
    web = FakeWeb()
    web.json(TOKEN, {"access_token": "tok123", "expires_in": 3600})
    web.json(REDDIT, {"data": {"children": []}})
    web.json(REDDIT + "&limit=5", {"data": {"children": []}})
    layer = make_layer(web, env={"REDDIT_CLIENT_ID": "id", "REDDIT_CLIENT_SECRET": "secret"})
    assert (await layer.fetch(req(REDDIT, source=Source.REDDIT))).ok
    assert (await layer.fetch(req(REDDIT + "&limit=5", source=Source.REDDIT))).ok
    assert web.calls(TOKEN) == 1
    token_request = next(r for r in web.requests if str(r.url) == TOKEN)
    assert token_request.method == "POST" and token_request.headers["authorization"].startswith(
        "Basic "
    )
    api_request = next(r for r in web.requests if str(r.url) == REDDIT)
    assert api_request.headers["authorization"] == "Bearer tok123"


# --- POST (GraphQL APIs) ------------------------------------------------------------------

PH = "https://api.producthunt.com/v2/api/graphql"
PH_ENV = {"PRODUCTHUNT_TOKEN": "ph-secret"}


def graphql(query: str = "{ posts { edges { node { id } } } }") -> dict[str, Any]:
    return {"query": query, "variables": {"first": 5}}


async def test_post_is_sent_with_json_body_and_token_to_allowed_host() -> None:
    web = FakeWeb()
    web.json(PH, {"data": {"posts": {"edges": []}}})
    layer = make_layer(web, env=PH_ENV)
    result = await layer.fetch(
        req(PH, source=Source.PRODUCTHUNT, method=FetchMethod.POST, json_body=graphql())
    )
    assert result.ok
    (sent,) = web.requests
    assert sent.method == "POST" and sent.headers["authorization"] == "Bearer ph-secret"
    assert json.loads(sent.content) == graphql()


async def test_post_is_refused_for_hosts_without_allow_post() -> None:
    web = FakeWeb()
    result = await make_layer(web).fetch(
        req(ALGOLIA, method=FetchMethod.POST, json_body={"query": "x"})
    )
    assert result.blocked_reason.startswith("method_not_allowed")
    assert web.requests == []


def test_json_body_requires_post() -> None:
    with pytest.raises(ValueError, match="only allowed with method=post"):
        req(PH, source=Source.PRODUCTHUNT, json_body={"query": "x"})


async def test_required_token_missing_blocks_before_any_request() -> None:
    web = FakeWeb()
    result = await make_layer(web, env={}).fetch(
        req(PH, source=Source.PRODUCTHUNT, method=FetchMethod.POST, json_body=graphql())
    )
    assert result.blocked_reason.startswith("credentials_not_configured")
    assert web.requests == []


async def test_post_cache_key_includes_the_body() -> None:
    web = FakeWeb()
    web.json(PH, {"data": {}})
    layer = make_layer(web, env=PH_ENV)
    first = req(PH, source=Source.PRODUCTHUNT, method=FetchMethod.POST, json_body=graphql("{ a }"))
    other = req(PH, source=Source.PRODUCTHUNT, method=FetchMethod.POST, json_body=graphql("{ b }"))
    assert not (await layer.fetch(first)).from_cache
    assert (await layer.fetch(first)).from_cache
    assert not (await layer.fetch(other)).from_cache, "a different body is a different request"
    assert web.calls(PH) == 2


async def test_redirected_post_is_not_followed() -> None:
    web = FakeWeb()
    web.add(PH, page(307, location="https://api.producthunt.com/v2/api/other"))
    result = await make_layer(web, env=PH_ENV).fetch(
        req(PH, source=Source.PRODUCTHUNT, method=FetchMethod.POST, json_body=graphql())
    )
    assert result.error == "redirect_not_followed_for_post"
    assert web.calls(PH) == 1
