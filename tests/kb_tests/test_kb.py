"""M6 knowledge base and M6i ingestion, offline: SQLite, an in-memory vector
store, a hashing embedder and fusion-order reranking (no models, no network).

The real models and Chroma are exercised by the retrieval quality gate
(eval/retrieval)."""

from __future__ import annotations

import re
from collections.abc import AsyncIterator
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import AnyHttpUrl
from sqlalchemy import func, select

from schemas.api import SearchFilters, SearchRequest
from schemas.cards import IdeaCard, Stage
from schemas.common import EVIDENCE_ID_PATTERN, Source
from services.kb.chunking import CHUNK_CHARS, chunk_card
from services.kb.ingest import Ingestor, read_snapshot
from services.kb.keyword import BM25Index, tokenize
from services.kb.main import create_kb_app
from services.kb.repository import canonical_url
from services.kb.retriever import rrf
from services.kb.runtime import KbRuntime, KbSettings, build_runtime
from services.storage.models import CardSourceRecord, IngestionRun

pytestmark = pytest.mark.anyio

TODAY = date(2026, 11, 30)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def card(
    native: str,
    name: str,
    summary: str,
    *,
    source: Source = Source.HACKERNEWS,
    url: str | None = None,
    text: str = "",
    tags: list[str] | None = None,
    published: date | None = date(2026, 6, 1),
) -> IdeaCard:
    return IdeaCard(
        id=f"card_{native}",
        name=name,
        summary=summary,
        niche_tags=tags or [],
        stage=Stage.LAUNCHED,
        source=source,
        url=AnyHttpUrl(url or f"https://example.com/{native}"),
        published_at=published,
        fetched_at=TODAY,
        text=text,
    )


CARDS = [
    card(
        "flash",
        "Cardly",
        "Turn lecture notes into spaced-repetition flashcards",
        text="Students spend hours making flashcards before exams. Cardly reads notes.",
        tags=["education"],
    ),
    card(
        "invoice",
        "InvoiceBot",
        "Automatic invoices for freelancers",
        source=Source.GITHUB,
        text="Freelancers lose money chasing unpaid invoices. Sends reminders.",
        tags=["fintech", "freelance"],
        published=date(2025, 1, 10),
    ),
    card(
        "plant",
        "PlantPal",
        "Reminds you to water your houseplants",
        source=Source.PRODUCTHUNT,
        text="Houseplant care schedule with watering reminders.",
        tags=["home"],
    ),
    card(
        "kanban",
        "Taskboard",
        "Kanban board for tiny teams",
        source=Source.GITHUB,
        text="A lightweight kanban board for teams of two to five people.",
        tags=["productivity"],
    ),
]


@pytest.fixture
async def runtime(tmp_path: Path) -> AsyncIterator[KbRuntime]:
    settings = KbSettings.model_validate(
        {
            "database_url": f"sqlite+aiosqlite:///{(tmp_path / 'kb.db').as_posix()}",
            "vector_store": "memory",
            "kb_embedder": "hashing",
            "kb_reranker": "none",
            "log_json": False,
        }
    )
    rt = await build_runtime(settings, create_tables=True)
    yield rt
    await rt.close()


# --- chunking, URLs, BM25, fusion ------------------------------------------------------


def test_chunks_keep_card_ids_and_headline_is_c0() -> None:
    long = card("long", "LongApp", "Short summary", text=" ".join(["word"] * 400) + ".")
    chunks = chunk_card(long)
    assert chunks[0].chunk_id == "card_long#c0" and chunks[0].quote == "Short summary"
    assert len(chunks) > 2
    for i, chunk in enumerate(chunks):
        assert chunk.chunk_id == f"card_long#c{i}" and chunk.card_id == "card_long"
        assert re.fullmatch(EVIDENCE_ID_PATTERN, chunk.chunk_id)
        assert len(chunk.quote) <= CHUNK_CHARS + 1


def test_card_without_extra_text_is_one_chunk() -> None:
    assert [c.chunk_id for c in chunk_card(card("x", "X", "Only a headline"))] == ["card_x#c0"]


def test_canonical_url_ignores_cosmetic_differences() -> None:
    assert canonical_url("https://www.Cardly.io/?utm_source=hn#top") == canonical_url(
        "http://cardly.io"
    )
    assert canonical_url("https://github.com/a/b") != canonical_url("https://github.com/a/c")


def test_bm25_ranks_exact_terms_and_respects_filters() -> None:
    index = BM25Index()
    index.build([("a", "invoices for freelancers"), ("b", "flashcards for exams")])
    assert index.search("freelancer invoices", 5)[0][0] == "a"
    assert index.search("flashcards", 5, allowed={"a"}) == []
    assert tokenize("The Node.js app, for C++!") == ["node.js", "node", "js", "app", "c++"]
    assert tokenize("beekeeper-studio") == ["beekeeper-studio", "beekeeper", "studio"]


def test_reciprocal_rank_fusion_rewards_agreement() -> None:
    fused = rrf([["x", "y", "z"], ["y", "w"]], k=60)
    assert fused[0][0] == "y"
    assert {item for item, _ in fused} == {"x", "y", "z", "w"}


# --- ingestion ---------------------------------------------------------------------------


async def count(rt: KbRuntime, model: Any) -> int:
    async with rt.sessions() as session:
        return int(await session.scalar(select(func.count()).select_from(model)) or 0)


async def test_ingestion_is_repeatable_without_duplicates(runtime: KbRuntime) -> None:
    first = await runtime.ingestor().ingest(CARDS)
    chunks = runtime.store.count()
    second = await runtime.ingestor().ingest(CARDS)
    assert (first.added, first.dropped) == (4, 0)
    assert (second.added, second.updated, second.dropped) == (0, 0, 4)
    assert runtime.store.count() == chunks, "no duplicate chunks"
    assert await count(runtime, IngestionRun) == 6, "one row per source per run"


async def test_same_product_on_another_platform_becomes_a_sighting(runtime: KbRuntime) -> None:
    await runtime.ingestor().ingest(CARDS)
    again = card(
        "flash_ph",
        "Cardly",
        "Flashcards from notes",
        source=Source.PRODUCTHUNT,
        url="https://www.example.com/flash/?utm_source=producthunt",
    )
    report = await runtime.ingestor().ingest([again])
    assert (report.added, report.updated) == (0, 1)
    async with runtime.sessions() as session:
        platforms = set(
            await session.scalars(
                select(CardSourceRecord.platform).where(CardSourceRecord.card_id == "card_flash")
            )
        )
    assert platforms == {"hackernews", "producthunt"}


async def test_changed_card_is_updated_and_reembedded(runtime: KbRuntime) -> None:
    await runtime.ingestor().ingest(CARDS)
    changed = CARDS[0].model_copy(update={"text": "Now also generates quizzes from slides."})
    report = await runtime.ingestor().ingest([changed])
    assert report.updated == 1
    texts = [r.text for r in runtime.store.all_records() if r.card_id == "card_flash"]
    assert any("quizzes" in t for t in texts)
    assert not any("Students spend hours" in t for t in texts), "old chunks replaced"


async def test_duplicates_inside_one_batch_and_invalid_lines(
    runtime: KbRuntime, tmp_path: Path
) -> None:
    snapshot = tmp_path / "cards.jsonl"
    lines = [c.model_dump_json() for c in CARDS] + [CARDS[0].model_dump_json(), "{broken"]
    snapshot.write_text("\n".join(lines) + "\n", encoding="utf-8")
    cards, invalid = read_snapshot(snapshot)
    report = await runtime.ingestor().ingest(cards, invalid=invalid)
    assert (report.added, report.dropped, report.invalid) == (4, 1, 1)


async def test_orphan_chunks_from_an_interrupted_run_are_removed(runtime: KbRuntime) -> None:
    ingestor: Ingestor = runtime.ingestor()
    orphan = card("ghost", "Ghost", "Indexed but never committed")
    runtime.store.upsert(ingestor._records(orphan), runtime.embedder.embed(["x"]))
    report = await ingestor.ingest(CARDS)
    assert report.orphans_removed == 1
    assert all(r.card_id != "card_ghost" for r in runtime.store.all_records())


# --- hybrid search -------------------------------------------------------------------------


async def test_search_returns_citable_evidence_one_hit_per_card(runtime: KbRuntime) -> None:
    await runtime.ingestor().ingest(CARDS)
    response = await runtime.retriever().search(SearchRequest(query="flashcards for exam revision"))
    assert response.hits[0].evidence.card_id == "card_flash"
    cards = [h.evidence.card_id for h in response.hits]
    assert len(cards) == len(set(cards))
    for hit in response.hits:
        assert re.fullmatch(EVIDENCE_ID_PATTERN, hit.evidence.evidence_id)
        assert hit.evidence.evidence_id.startswith(hit.evidence.card_id + "#")


async def test_exact_product_name_is_found_by_keyword_search(runtime: KbRuntime) -> None:
    await runtime.ingestor().ingest(CARDS)
    response = await runtime.retriever().search(SearchRequest(query="PlantPal", top_k=1))
    assert response.hits[0].evidence.card_id == "card_plant"


async def test_filters_by_source_niche_and_date(runtime: KbRuntime) -> None:
    await runtime.ingestor().ingest(CARDS)
    retriever = runtime.retriever()

    async def ids(filters: SearchFilters) -> set[str]:
        response = await retriever.search(SearchRequest(query="tool", filters=filters, top_k=10))
        return {h.evidence.card_id for h in response.hits}

    assert await ids(SearchFilters(sources=[Source.GITHUB])) <= {"card_invoice", "card_kanban"}
    assert await ids(SearchFilters(niches=["Education"])) <= {"card_flash"}
    after = datetime(2026, 1, 1, tzinfo=UTC)
    assert "card_invoice" not in await ids(SearchFilters(published_after=after))
    assert await ids(SearchFilters(niches=["no-such-niche"])) == set()


async def test_cache_hit_then_new_index_version_after_ingestion(runtime: KbRuntime) -> None:
    await runtime.ingestor().ingest(CARDS[:2])
    retriever = runtime.retriever()
    request = SearchRequest(query="houseplant watering")
    first = await retriever.search(request)
    second = await retriever.search(request)
    assert (first.cache_hit, second.cache_hit) == (False, True)

    await runtime.ingestor().ingest(CARDS)
    await retriever.refresh(force=True)
    third = await retriever.search(request)
    assert not third.cache_hit, "the index version is part of the key"
    assert third.hits[0].evidence.card_id == "card_plant"


# --- service -------------------------------------------------------------------------------


async def test_service_search_cards_stats_and_ready(runtime: KbRuntime) -> None:
    await runtime.ingestor().ingest(CARDS)
    app = create_kb_app(runtime.settings, runtime=runtime)
    with TestClient(app) as client:
        body = client.post("/search", json={"query": "freelancer invoices", "top_k": 2}).json()
        assert body["hits"][0]["evidence"]["card_id"] == "card_invoice"
        assert client.post("/search", json={"query": ""}).status_code == 422

        found = client.get("/cards/card_invoice").json()
        assert found["card"]["name"] == "InvoiceBot" and found["platforms"] == ["github"]
        assert client.get("/cards/card_missing").status_code == 404

        stats = client.get("/stats").json()
        assert stats["cards"] == 4 and stats["chunks_in_vector_store"] >= 4
        assert set(stats["sources"]) == {"hackernews", "github", "producthunt"}
        assert stats["coverage"]["niche_tags"] == 5
        assert stats["reranker"] == "fusion-order"
        assert client.get("/ready").json()["checks"] == {
            "database": "ok",
            "vector_store": "ok",
        }


# --- orchestrator integration ---------------------------------------------------------------


async def test_orchestrator_search_goes_to_m6_and_deep_search_is_delegated(
    runtime: KbRuntime,
) -> None:
    import httpx

    from services.kb.client import KbEvidenceRetriever
    from services.orchestrator.agents import TransientAgentError
    from services.orchestrator.mocks import MockEvidenceRetriever

    await runtime.ingestor().ingest(CARDS)
    app = create_kb_app(runtime.settings, runtime=runtime)
    with TestClient(app):  # runs the lifespan (index refresh)
        retriever = KbEvidenceRetriever(
            "http://kb", MockEvidenceRetriever(), transport=httpx.ASGITransport(app=app)
        )
        reply = await retriever.search(SearchRequest(query="kanban for small teams", top_k=3))
        assert reply.value.hits[0].evidence.card_id == "card_kanban"
        assert reply.usage.cost_usd == 0.0
        deep = await retriever.deep_search(SearchRequest(query="kanban"))
        assert deep.value.hits, "deep search still comes from the delegate"

    down = KbEvidenceRetriever(
        "http://kb",
        MockEvidenceRetriever(),
        transport=httpx.MockTransport(lambda _: httpx.Response(503)),
    )
    with pytest.raises(TransientAgentError):
        await down.search(SearchRequest(query="x"))
