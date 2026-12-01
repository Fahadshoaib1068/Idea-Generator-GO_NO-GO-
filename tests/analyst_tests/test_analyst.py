"""M7 Niche and Trend Analyst: clustering, naming, time series, trend, gaps, the
analysis job, niche selection, the service and the orchestrator client.
Offline: SQLite, an in-memory vector store and a hashing embedder."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import date
from pathlib import Path

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from pydantic import AnyHttpUrl

from schemas import Goal, StudentProfile
from schemas.api import NicheSelectRequest
from schemas.cards import IdeaCard, Stage
from schemas.common import Source
from services.analyst.analysis import (
    analyse,
    classify_trend,
    find_gaps,
    is_demand,
    is_product,
    monthly_series,
    name_clusters,
    share_growth,
    spherical_kmeans,
)
from services.analyst.client import AnalystNicheClient
from services.analyst.job import run_analysis
from services.analyst.main import Settings, create_analyst_app
from services.analyst.selector import NicheSelector
from services.analyst.store import NicheRepository
from services.kb.embeddings import HashingEmbedder
from services.kb.runtime import KbRuntime, KbSettings, build_runtime

pytestmark = pytest.mark.anyio
TODAY = date(2026, 11, 30)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def card(
    n: int,
    name: str,
    source: Source = Source.GITHUB,
    published: date = date(2026, 6, 1),
    tags: list[str] | None = None,
    stage: Stage = Stage.UNKNOWN,
) -> IdeaCard:
    return IdeaCard(
        id=f"card_t{n:03d}",
        name=name,
        summary=name,
        niche_tags=tags or [],
        stage=Stage.LAUNCHED if source is not Source.HACKERNEWS else stage,
        source=source,
        url=AnyHttpUrl(f"https://example.com/{n}"),
        published_at=published,
        fetched_at=TODAY,
    )


def corpus() -> list[IdeaCard]:
    cards = []
    n = 0
    invoice = [
        "Invoice generator for freelancers with PDF export",
        "Freelance invoicing and payment reminders",
        "Simple invoices for freelancers and contractors",
        "Open source invoicing app for small business",
    ]
    for i, title in enumerate(invoice * 2):
        n += 1
        year = 2023 + (i % 2)
        cards.append(card(n, title, published=date(year, 3, 1), tags=["invoicing"]))
    for title in [
        "Ask HN: Is there a tool that chases unpaid freelance invoices?",
        "Ask HN: How do you manage invoices as a freelancer? Frustrating",
    ]:
        n += 1
        cards.append(card(n, title, Source.HACKERNEWS, date(2026, 10, 1)))
    plants = [
        "Houseplant watering reminder app",
        "Plant care schedule and watering tracker",
        "Garden plant identification and care app",
    ]
    for i, title in enumerate(plants * 3):
        n += 1
        cards.append(
            card(n, title, Source.PRODUCTHUNT, date(2026, 9 + i % 2, 1), tags=["plants", "home"])
        )
    for i in range(6):
        n += 1
        cards.append(
            card(
                n,
                f"Plant watering reminders and houseplant care, idea {i}",
                Source.HACKERNEWS,
                date(2026, 1 + i, 5),
            )
        )
    return cards


class TopicEmbedder:
    """Two clear topics plus a little hashed texture: stands in for a real model."""

    name = "topic-test"

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text, noise in zip(texts, HashingEmbedder(16).embed(texts), strict=True):
            low = text.lower()
            topic = [
                3.0 if "invoic" in low else 0.0,
                3.0 if any(w in low for w in ("plant", "water", "garden")) else 0.0,
            ]
            out.append(topic + [0.3 * v for v in noise])
        return out


def vectors(cards: list[IdeaCard]) -> np.ndarray:
    return np.array(TopicEmbedder().embed([f"{c.name}. {c.summary}" for c in cards]))


# --- pure analysis -------------------------------------------------------------------


def test_products_and_demand_are_told_apart() -> None:
    ask = card(1, "Ask HN: Is there a tool to track freelance invoices?", Source.HACKERNEWS)
    show = card(2, "Show HN: Invoicer", Source.HACKERNEWS, stage=Stage.LAUNCHED)
    hiring = card(3, "Ask HN: Who is hiring? Is there a remote job?", Source.HACKERNEWS)
    repo = card(4, "Frustrating invoices fixed", Source.GITHUB)
    assert is_demand(ask) and not is_product(ask)
    assert is_product(show) and not is_demand(show), "a launch is supply"
    assert not is_demand(hiring), "job threads are not demand"
    assert is_product(repo) and not is_demand(repo)


def test_kmeans_separates_topics_and_is_deterministic() -> None:
    cards = corpus()
    x = vectors(cards)
    labels, _ = spherical_kmeans(x, 2, seed=3)
    again, _ = spherical_kmeans(x, 2, seed=3)
    assert labels.tolist() == again.tolist()
    invoice = {int(labels[i]) for i, c in enumerate(cards) if "invoic" in c.name.lower()}
    plant = {int(labels[i]) for i, c in enumerate(cards) if "plant" in c.name.lower()}
    assert len(invoice) == 1 and len(plant) == 1 and invoice != plant


def test_cluster_names_use_distinctive_terms() -> None:
    cards = corpus()
    labels = [0 if "invoic" in c.name.lower() else 1 for c in cards]
    names = name_clusters(cards, labels)
    assert "invoicing" in names[0] or "invoices" in names[0]
    assert "plant" in names[1] or "plants" in names[1] or "watering" in names[1]


def test_monthly_series_splits_launches_and_mentions() -> None:
    series = monthly_series(corpus())
    assert series["2026-10"].mentions == 2  # the two Ask HN posts
    assert series["2026-09"].launches > 0
    assert list(series) == sorted(series)


def test_trend_from_share_of_activity() -> None:
    assert share_growth((10, 2), (100, 100)) > 0.25  # niche share grew a lot
    assert share_growth((2, 10), (100, 100)) < 0
    assert share_growth((1, 1), (100, 100)) == 0.0, "too few cards to call a trend"
    assert classify_trend(0.5, 3, 10) == "rising"
    assert classify_trend(0.0, 12, 10) == "saturated"
    assert classify_trend(-0.2, 3, 10) == "flat"


def test_gaps_cite_demand_and_count_nearby_products() -> None:
    cards = corpus()
    gaps = find_gaps(cards, vectors(cards), today=TODAY, near=0.8, group=0.8)
    assert gaps, "the invoicing complaints form a gap"
    top = gaps[0]
    assert top.evidence_ids and all(e.endswith("#c0") for e in top.evidence_ids)
    assert set(top.evidence_ids) <= {"card_t009#c0", "card_t010#c0"}
    assert top.supply >= 1, "invoicing products sit next to the complaint"


def test_analyse_names_every_niche_and_assigns_every_card() -> None:
    cards = corpus()
    results = analyse(cards, vectors(cards), today=TODAY)
    assert sum(r.size for r in results) == len(cards)
    assert {c for r in results for c in r.card_ids} == {c.id for c in cards}
    assert all(r.name and r.trend in {"rising", "flat", "saturated"} for r in results)
    assert len({r.id for r in results}) == len(results)


# --- job, selection, service -----------------------------------------------------------


@pytest.fixture
async def runtime(tmp_path: Path) -> AsyncIterator[KbRuntime]:
    settings = KbSettings.model_validate(
        {
            "database_url": f"sqlite+aiosqlite:///{(tmp_path / 'm7.db').as_posix()}",
            "vector_store": "memory",
            "kb_embedder": "hashing",
            "kb_reranker": "none",
            "log_json": False,
        }
    )
    rt = await build_runtime(settings, create_tables=True, embedder=TopicEmbedder())
    await rt.ingestor().ingest(corpus())
    yield rt
    await rt.close()


def profile(**changes: object) -> StudentProfile:
    base = StudentProfile(
        user_id="u_1",
        skills=["python"],
        hours_per_week=10,
        weeks_available=12,
        team_size=2,
        goal=Goal.PORTFOLIO,
        interests=["plant watering"],
    )
    return base.model_copy(update=changes)


async def test_analysis_job_writes_niches_series_gaps_and_card_links(runtime: KbRuntime) -> None:
    report = await run_analysis(runtime, today=TODAY)
    assert report.cards == len(corpus()) and report.skipped_without_vector == 0
    assert report.niches >= 2
    async with runtime.sessions() as session:
        repo = NicheRepository(session)
        niches = await repo.niches()
        assert sum(n.size for n in niches) == len(corpus())
        series = await repo.series(niches[0].id)
        assert series and all(m[0][4] == "-" for m in series)
        links = await repo.niche_of_cards([c.id for c in corpus()])
        assert len(links) == len(corpus())
    again = await run_analysis(runtime, today=TODAY)
    assert again.niches == report.niches, "a rerun replaces, never duplicates"


async def test_selector_follows_the_wish_and_returns_gaps(runtime: KbRuntime) -> None:
    await run_analysis(runtime, today=TODAY)
    selector = NicheSelector(runtime.sessions, runtime.retriever().search)
    plants = await selector.select(NicheSelectRequest(profile=profile(), limit=1))
    assert "plant" in plants.choices[0].niche.name or "watering" in plants.choices[0].niche.name
    wish = await selector.select(
        NicheSelectRequest(profile=profile(), niche="freelance invoices", limit=1)
    )
    top = wish.choices[0]
    assert "invoic" in top.niche.name
    assert all(g.evidence_ids for g in top.gaps)


async def test_service_and_orchestrator_client(runtime: KbRuntime, tmp_path: Path) -> None:
    await run_analysis(runtime, today=TODAY)
    settings = Settings.model_validate(
        {
            "database_url": runtime.settings.database_url.get_secret_value(),
            "log_json": False,
        }
    )
    app = create_analyst_app(settings, search=runtime.retriever().search)
    with TestClient(app) as client:
        niches = client.get("/niches").json()
        assert niches and {"niche_id", "name", "trend", "size"} <= set(niches[0])
        detail = client.get(f"/niches/{niches[0]['niche_id']}").json()
        assert detail["series"] and "gaps" in detail
        assert client.get("/niches/niche_missing").status_code == 404
        assert isinstance(client.get("/gaps").json(), list)
        assert client.get("/ready").json()["status"] == "ok"

    analyst = AnalystNicheClient("http://m7", transport=httpx.ASGITransport(app=app))
    reply = await analyst.select_niches(profile(), "freelance invoices")
    assert reply.value and reply.value[0].niche_id.startswith("niche_")
    for selection in reply.value:
        for _title, ids in selection.gaps:
            assert ids and set(ids) <= set(selection.gap_evidence_ids)
