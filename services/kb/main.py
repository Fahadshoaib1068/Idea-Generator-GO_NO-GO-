"""M6 Knowledge Base (RAG): searchable memory of idea cards, source of all evidence.

Internal endpoints (cluster-only, Guide Section 3):

- ``POST /search``: hybrid search (vector + BM25, rank fusion, cross-encoder
  rerank) with source, date and niche filters. Returns evidence items whose ids
  (``card_x#cN``) every score and claim cites.
- ``GET /cards/{card_id}``: one card with the platforms it was seen on.
- ``GET /stats``: freshness and coverage (cards per source, share fetched in the
  last 30 days, niche coverage), recent ingestion runs, index version, reranker.

Run locally: ``uvicorn services.kb.main:app --port 8006``
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException, Path, Request

from schemas.api import ErrorResponse, SearchRequest, SearchResponse
from schemas.cards import IdeaCard
from schemas.common import CARD_ID_PATTERN
from services.common.app import create_app
from services.common.health import HealthService
from services.kb.repository import CardRepository
from services.kb.runtime import KbRuntime, KbSettings, build_runtime
from services.storage.database import ping


def create_kb_app(settings: KbSettings | None = None, runtime: KbRuntime | None = None) -> FastAPI:
    settings = settings or KbSettings()
    holder: dict[str, KbRuntime] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        rt = runtime or await build_runtime(settings, create_tables=settings.db_auto_create)
        holder["rt"] = rt
        app.state.runtime = rt
        app.state.metrics_extensions.append(lambda: rt.stats.render(settings.service_name))
        retriever = rt.retriever()
        await retriever.refresh(force=True)
        # Warm-up: the first search initialises the models' kernels and is several
        # times slower; doing it here keeps /ready false until search is fast.
        await retriever.search(SearchRequest(query="warm-up", top_k=1))
        yield
        if runtime is None:
            await rt.close()

    app = create_app(settings, title="Knowledge Base (RAG) (M6)", lifespan=lifespan)

    async def database_ready() -> bool:
        # Not ready until the lifespan has built the runtime (models, stores).
        return "rt" in holder and await ping(holder["rt"].engine)

    async def vector_store_ready() -> bool:
        return "rt" in holder and holder["rt"].store.ping()

    health: HealthService = app.state.health
    health.add_check("database", database_ready)
    health.add_check("vector_store", vector_store_ready)

    router = APIRouter(tags=["internal"])

    @router.post(
        "/search", response_model=SearchResponse, responses={422: {"model": ErrorResponse}}
    )
    async def search(body: SearchRequest, request: Request) -> SearchResponse:
        rt: KbRuntime = request.app.state.runtime
        return await rt.retriever().search(body)

    @router.get("/cards/{card_id}", responses={404: {"model": ErrorResponse}})
    async def get_card(
        request: Request, card_id: str = Path(pattern=CARD_ID_PATTERN)
    ) -> dict[str, Any]:
        rt: KbRuntime = request.app.state.runtime
        async with rt.sessions() as session:
            found = (await CardRepository(session).get_many([card_id])).get(card_id)
        if found is None:
            raise HTTPException(status_code=404, detail="card not found")
        card: IdeaCard = found.card
        return {
            "card": card.model_dump(mode="json"),
            "platforms": list(found.platforms),
            "urls": list(found.urls),
        }

    @router.get("/stats")
    async def stats(request: Request) -> dict[str, Any]:
        rt: KbRuntime = request.app.state.runtime
        async with rt.sessions() as session:
            repo = CardRepository(session)
            kb = await repo.stats()
            runs = await repo.recent_runs()
        retriever = rt.retriever()
        return {
            "cards": kb.cards,
            "chunks_in_postgres": kb.chunks,
            "chunks_in_vector_store": rt.store.count(),
            "freshness": {
                "fresh_days": kb.fresh_days,
                "fresh_cards": kb.fresh_cards,
                "fresh_share": round(kb.fresh_cards / kb.cards, 3) if kb.cards else 0.0,
            },
            "sources": {
                name: {
                    "cards": s.cards,
                    "newest_fetched": s.newest_fetched.isoformat() if s.newest_fetched else None,
                    "newest_published": s.newest_published.isoformat()
                    if s.newest_published
                    else None,
                }
                for name, s in sorted(kb.sources.items())
            },
            "platform_sightings": kb.platform_sightings,
            "coverage": {
                "niche_tags": kb.niche_tags,
                "niches_with_5_plus_cards": kb.niches_with_5_plus,
                "top_niches": [{"niche": n, "cards": c} for n, c in kb.top_niches],
            },
            "ingestion_runs": [
                {
                    "run_id": r.run_id,
                    "source": r.source,
                    "status": r.status,
                    "added": r.added,
                    "updated": r.updated,
                    "dropped": r.dropped,
                    "chunks": r.chunks,
                    "finished_at": r.finished_at.isoformat() if r.finished_at else None,
                }
                for r in runs
            ],
            "index_version": retriever.index_version,
            "embedding_model": rt.embedder.name,
            "reranker": rt.reranker.name,
        }

    app.include_router(router)
    return app


app = create_kb_app()
