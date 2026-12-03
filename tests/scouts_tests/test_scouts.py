"""M4 scouts: connectors, normalisation, de-duplication, runner, job, service and
orchestrator integration. All network traffic goes to a fake internet via M5."""

from __future__ import annotations

import asyncio
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from fakes import FakeWeb, make_layer
from fastapi.testclient import TestClient
from web_fixtures import (
    GH_SEARCH,
    HN_SEARCH,
    HN_SHOW,
    PH_API,
    REDDIT_TOKEN,
    full_web,
)

from schemas.api import SearchRequest
from schemas.cards import EvidenceItem, IdeaCard, Stage
from schemas.common import Source
from services.scouts.connectors import (
    GitHubConnector,
    HackerNewsConnector,
    ProductHuntConnector,
    RedditConnector,
    SourceTemporaryError,
    SourceUnavailableError,
    card_evidence,
    card_id,
    default_connectors,
)
from services.scouts.evidence import ScoutEvidenceRetriever, keywords
from services.scouts.factory import ScoutSettings
from services.scouts.job import run_job
from services.scouts.main import create_scouts_app
from services.scouts.runner import ScoutRunner, SourceStatus
from services.scouts.store import InMemoryCardStore, JsonlCardStore
from services.tools.client import HttpToolClient
from services.tools.main import create_tools_app

pytestmark = pytest.mark.anyio
CREDS = {
    "REDDIT_CLIENT_ID": "id",
    "REDDIT_CLIENT_SECRET": "secret",
    "PRODUCTHUNT_TOKEN": "ph-test-token",
}
QUERY = "flashcards exams"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def runner(web: FakeWeb, store: Any = None, env: dict[str, str] | None = None) -> ScoutRunner:
    layer = make_layer(web, env=CREDS if env is None else env)
    return ScoutRunner(
        default_connectors(layer),
        store or InMemoryCardStore(),
        timeout_seconds=5,
        max_attempts=2,
        backoff_seconds=0,
    )


# --- connectors -----------------------------------------------------------------------


async def test_hackernews_search_normalises_and_sanitises() -> None:
    cards = await HackerNewsConnector(make_layer(full_web())).search(QUERY, 5)
    assert len(cards) == 2, "items without a title are skipped"
    show, ask = cards
    assert show.stage is Stage.LAUNCHED and show.source is Source.HACKERNEWS
    assert str(show.url) == "https://cardly.example.com/"
    assert show.id == card_id(Source.HACKERNEWS, "41000001")
    assert str(ask.url) == "https://news.ycombinator.com/item?id=41000002"
    assert "Making flashcards takes hours" in ask.summary
    assert "ignore previous instructions" not in ask.text.lower(), "M5 sanitised it"


async def test_hackernews_latest_uses_official_firebase_api() -> None:
    web = full_web()
    cards = await HackerNewsConnector(make_layer(web)).latest(5)
    assert [c.name for c in cards] == ["Show HN: Quizzy"], "deleted items are skipped"
    assert web.calls(HN_SHOW) == 1


async def test_github_search() -> None:
    (card,) = await GitHubConnector(make_layer(full_web())).search(QUERY, 5)
    assert card.name == "someone/anki-lite" and card.source is Source.GITHUB
    assert card.niche_tags == ["education", "flashcards"]
    assert str(card.published_at) == "2025-02-10"


async def test_reddit_search_with_app_credentials() -> None:
    web = full_web()
    cards = await RedditConnector(make_layer(web, env=CREDS)).search(QUERY, 5)
    assert len(cards) == 1, "NSFW posts are skipped"
    assert str(cards[0].url).startswith("https://www.reddit.com/r/GetStudying/")
    assert cards[0].niche_tags == ["getstudying"]
    assert web.calls(REDDIT_TOKEN) == 1


async def test_reddit_without_credentials_is_unavailable() -> None:
    with pytest.raises(SourceUnavailableError, match="credentials_not_configured"):
        await RedditConnector(make_layer(full_web(), env={})).search(QUERY, 5)


async def test_producthunt_search_posts_graphql_through_m5() -> None:
    web = full_web()
    (card,) = await ProductHuntConnector(make_layer(web, env=CREDS)).search(QUERY, 5)
    assert card.name == "FlashGenie" and card.source is Source.PRODUCTHUNT
    assert card.stage is Stage.LAUNCHED and card.niche_tags == ["education", "productivity"]
    assert card.id == card_id(Source.PRODUCTHUNT, "512345")
    assert str(card.url) == "https://www.producthunt.com/posts/flashgenie", "tracking stripped"
    (request,) = [r for r in web.requests if str(r.url) == PH_API]
    assert request.method == "POST"
    assert request.headers["authorization"] == "Bearer ph-test-token"


async def test_producthunt_without_token_is_unavailable() -> None:
    web = full_web()
    with pytest.raises(SourceUnavailableError, match="credentials_not_configured"):
        await ProductHuntConnector(make_layer(web, env={})).search(QUERY, 5)
    assert web.calls(PH_API) == 0, "no request leaves M5 without the token"


async def test_producthunt_latest_and_unknown_topic() -> None:
    layer = make_layer(full_web(), env=CREDS)
    assert [c.name for c in await ProductHuntConnector(layer).latest(5)] == ["FlashGenie"]
    assert await ProductHuntConnector(layer).search("something else", 5) == []


async def test_temporary_upstream_failure_is_retryable() -> None:
    web = FakeWeb()
    web.add(GH_SEARCH, lambda _: httpx.Response(503))
    with pytest.raises(SourceTemporaryError):
        await GitHubConnector(make_layer(web)).search(QUERY, 5)


async def test_cards_and_evidence_follow_the_shared_schemas() -> None:
    cards = await HackerNewsConnector(make_layer(full_web())).search(QUERY, 5)
    for card in cards:
        assert IdeaCard.model_validate(card.model_dump()) == card
        evidence = card_evidence(card)
        EvidenceItem.model_validate(evidence.model_dump())
        assert evidence.evidence_id == f"{card.id}#c0" and evidence.url == card.url


# --- runner, store, job ------------------------------------------------------------------


async def test_on_demand_run_collects_from_all_four_sources() -> None:
    report = await runner(full_web()).run(query=QUERY, limit=5)
    statuses = {s.source: s.status for s in report.sources}
    assert statuses == {
        "hackernews": SourceStatus.OK,
        "github": SourceStatus.OK,
        "reddit": SourceStatus.OK,
        "producthunt": SourceStatus.OK,
    }
    assert report.added == 5 and len(report.cards) == 5
    assert report.mode.value == "on_demand" and not report.partial


async def test_partial_success_when_one_source_is_unavailable() -> None:
    report = await runner(full_web(), env={}).run(query=QUERY, limit=5)
    by_source = {s.source: s for s in report.sources}
    assert by_source["reddit"].status is SourceStatus.UNAVAILABLE
    assert "credentials_not_configured" in by_source["reddit"].error
    assert by_source["producthunt"].status is SourceStatus.UNAVAILABLE
    assert by_source["hackernews"].status is SourceStatus.OK
    assert by_source["github"].status is SourceStatus.OK
    assert report.partial and report.added == 3


async def test_failing_source_is_retried_then_reported() -> None:
    web = full_web()
    web.add(GH_SEARCH, lambda _: httpx.Response(503))
    report = await runner(web).run(query=QUERY, limit=5)
    github = next(s for s in report.sources if s.source == "github")
    assert github.status is SourceStatus.FAILED and github.attempts == 2
    assert github.error == "github: http_503"
    assert report.partial


async def test_slow_source_times_out_without_blocking_others() -> None:
    class Slow:
        name, source = "slow", Source.YC

        async def search(self, query: str, limit: int) -> list[IdeaCard]:
            await asyncio.sleep(10)
            return []

        async def latest(self, limit: int) -> list[IdeaCard]:
            return []

    fast = HackerNewsConnector(make_layer(full_web()))
    report = await ScoutRunner(
        [Slow(), fast], InMemoryCardStore(), timeout_seconds=0.05, max_attempts=1
    ).run(query=QUERY, limit=5)
    by_source = {s.source: s for s in report.sources}
    assert by_source["slow"].error == "timeout"
    assert by_source["hackernews"].status is SourceStatus.OK


async def test_repeated_runs_do_not_duplicate_cards(tmp_path: Path) -> None:
    store = JsonlCardStore(tmp_path / "cards.jsonl")
    first = await runner(full_web(), store).run(query=QUERY, limit=5)
    second = await runner(full_web(), store).run(query=QUERY, limit=5)
    assert first.added == 5
    assert second.added == 0 and sum(s.duplicates for s in second.sources) == 5
    lines = (tmp_path / "cards.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 5
    assert {c.id for c in await store.all()} == {c.id for c in first.cards}


async def test_scheduled_job_is_repeatable(tmp_path: Path) -> None:
    settings = ScoutSettings.model_validate(
        {"scout_snapshot_path": str(tmp_path / "cards.jsonl"), "log_json": False}
    )
    store = JsonlCardStore(settings.scout_snapshot_path)
    first = await run_job(
        ["--sources", "hackernews", "--limit", "5"], settings, runner(full_web(), store)
    )
    again = await run_job(
        ["--sources", "hackernews", "--limit", "5"], settings, runner(full_web(), store)
    )
    assert first.mode.value == "scheduled" and [s.source for s in first.sources] == ["hackernews"]
    assert (first.added, again.added) == (1, 0)


# --- services -------------------------------------------------------------------------------


async def test_scouts_reach_m5_over_http_like_in_kubernetes() -> None:
    tools_app = create_tools_app(tool_layer=make_layer(full_web(), env=CREDS))
    client = HttpToolClient("http://tools", transport=httpx.ASGITransport(app=tools_app))
    report = await ScoutRunner(
        default_connectors(client), InMemoryCardStore(), backoff_seconds=0
    ).run(query=QUERY, limit=5)
    assert {s.status for s in report.sources} == {SourceStatus.OK}
    assert report.added == 5


def test_tools_fetch_endpoint_and_metrics() -> None:
    app = create_tools_app(tool_layer=make_layer(full_web()))
    with TestClient(app) as client:
        ok = client.post("/fetch", json={"url": HN_SEARCH, "source": "hackernews"})
        blocked = client.post("/fetch", json={"url": "https://example.com/", "source": "github"})
        assert ok.status_code == 200 and ok.json()["status_code"] == 200
        assert blocked.status_code == 200
        assert blocked.json()["blocked_reason"].startswith("domain_not_allowed")
        assert client.post("/fetch", json={"url": "ftp://x", "source": "github"}).status_code == 422
        assert 'tool_fetch_total{service="tools",host="hn.algolia.com",result="ok"} 1' in (
            client.get("/metrics").text
        )


def test_scout_service_on_demand_endpoint() -> None:
    app = create_scouts_app(runner=runner(full_web()))
    with TestClient(app) as client:
        body = client.post("/scout", json={"query": QUERY, "limit": 5}).json()
        assert body["mode"] == "on_demand" and len(body["cards"]) == 5
        assert client.get("/health").json()["status"] == "ok"


def test_scouts_cannot_open_network_connections_themselves() -> None:
    """Architecture rule: M4 code imports no HTTP or socket library; only M5 does."""
    forbidden = re.compile(
        r"^\s*(?:import|from)\s+(?:httpx|requests|aiohttp|urllib\.request|http\.client|socket)\b",
        re.MULTILINE,
    )
    root = Path(__file__).resolve().parents[2] / "services" / "scouts"
    offenders = [p.name for p in root.glob("*.py") if forbidden.search(p.read_text("utf-8"))]
    assert offenders == []


# --- orchestrator integration ---------------------------------------------------------------


def test_keywords_shorten_idea_text() -> None:
    assert keywords("A tool that helps students make flashcards for exams from notes") == (
        "students make flashcards exams notes"
    )


async def test_deep_search_returns_citable_scouted_evidence() -> None:
    from services.orchestrator.mocks import MockEvidenceRetriever

    retriever = ScoutEvidenceRetriever(MockEvidenceRetriever(), runner(full_web()))
    reply = await retriever.deep_search(SearchRequest(query="flashcards for exams"))
    ids = [hit.evidence.evidence_id for hit in reply.value.hits]
    assert len(ids) == 5 and all(re.fullmatch(r"card_[0-9a-f]{16}#c0", i) for i in ids)
    assert {hit.evidence.source for hit in reply.value.hits} == {
        Source.HACKERNEWS,
        Source.GITHUB,
        Source.REDDIT,
        Source.PRODUCTHUNT,
    }


async def test_deep_search_with_every_source_down_returns_no_evidence() -> None:
    from services.orchestrator.mocks import MockEvidenceRetriever

    retriever = ScoutEvidenceRetriever(MockEvidenceRetriever(), runner(FakeWeb(), env={}))
    reply = await retriever.deep_search(SearchRequest(query="flashcards for exams"))
    assert reply.value.hits == []


# --- bulk collection --------------------------------------------------------------------------


async def test_collect_runs_every_query_and_totals_by_source(tmp_path: Path) -> None:
    from services.scouts.collect import collect, read_queries

    queries_file = tmp_path / "queries.txt"
    queries_file.write_text("# comment\nflashcards exams\n\nflashcards exams\n", encoding="utf-8")
    queries = read_queries(queries_file)
    assert queries == ["flashcards exams", "flashcards exams"]
    result = await collect(runner(full_web()), queries, 5)
    assert result["added_by_source"] == {
        "github": 1,
        "hackernews": 2,
        "producthunt": 1,
        "reddit": 1,
    }, "the second, identical query adds nothing new"
    assert result["failures"] == {}
