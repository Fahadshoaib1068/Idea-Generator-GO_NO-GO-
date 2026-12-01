"""M7 Niche and Trend Analyst.

Internal endpoints (cluster-only):

- ``POST /niches/select``: niches that fit a profile and an optional niche wish,
  each with its gaps (used by the Discover workflow).
- ``GET /niches`` (optionally ``?trend=rising``): named niches with size,
  products and trend.
- ``GET /niches/{niche_id}``: one niche with its monthly time series and gaps.
- ``GET /gaps`` (optionally ``?niche_id=``): the gap list that feeds M8 and M9.

The analysis itself is the job ``python -m services.analyst.job``.
Run locally: ``uvicorn services.analyst.main:app --port 8007``
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from pydantic import SecretStr, ValidationInfo, field_validator

from schemas.api import (
    ErrorResponse,
    GapItem,
    NicheDetail,
    NicheMonth,
    NicheSelectRequest,
    NicheSelectResponse,
    NicheSummary,
    NicheTrend,
    SearchRequest,
    SearchResponse,
)
from services.analyst.selector import NicheSelector, gap_item, summary
from services.analyst.store import NicheRepository
from services.common.app import create_app
from services.common.config import ServiceSettings
from services.common.health import HealthService
from services.storage.database import create_engine, create_session_factory, ping

DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///./local-dev.db"

Search = Callable[[SearchRequest], Awaitable[SearchResponse]]


class Settings(ServiceSettings):
    service_name: str = "analyst"
    database_url: SecretStr = SecretStr(DEFAULT_DATABASE_URL)
    kb_url: str = "http://kb:8000"

    @field_validator("database_url", mode="before")
    @classmethod
    def _empty_means_default(cls, value: object, info: ValidationInfo) -> object:
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        return DEFAULT_DATABASE_URL if isinstance(raw, str) and not raw.strip() else value


def http_search(kb_url: str, transport: httpx.AsyncBaseTransport | None = None) -> Search:
    client = httpx.AsyncClient(base_url=kb_url.rstrip("/"), timeout=15.0, transport=transport)

    async def search(request: SearchRequest) -> SearchResponse:
        response = await client.post("/search", json=request.model_dump(mode="json"))
        response.raise_for_status()
        return SearchResponse.model_validate_json(response.content)

    return search


def create_analyst_app(settings: Settings | None = None, search: Search | None = None) -> FastAPI:
    settings = settings or Settings()
    engine = create_engine(settings.database_url.get_secret_value())
    sessions = create_session_factory(engine)
    selector = NicheSelector(sessions, search or http_search(settings.kb_url))

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await engine.dispose()

    app = create_app(settings, title="Niche and Trend Analyst (M7)", lifespan=lifespan)
    health: HealthService = app.state.health

    async def database_ready() -> bool:
        return await ping(engine)

    health.add_check("database", database_ready)
    router = APIRouter(tags=["internal"])

    @router.post(
        "/niches/select",
        response_model=NicheSelectResponse,
        responses={422: {"model": ErrorResponse}},
    )
    async def select(body: NicheSelectRequest) -> NicheSelectResponse:
        return await selector.select(body)

    @router.get("/niches", response_model=list[NicheSummary])
    async def niches(trend: NicheTrend | None = None) -> list[NicheSummary]:
        async with sessions() as session:
            found = await NicheRepository(session).niches(trend.value if trend else None)
        return [summary(n) for n in found]

    @router.get(
        "/niches/{niche_id}", response_model=NicheDetail, responses={404: {"model": ErrorResponse}}
    )
    async def niche(niche_id: str) -> NicheDetail:
        async with sessions() as session:
            repo = NicheRepository(session)
            found = next((n for n in await repo.niches() if n.id == niche_id), None)
            if found is None:
                raise HTTPException(status_code=404, detail="niche not found")
            series = await repo.series(niche_id)
            gaps = await repo.gaps([niche_id])
        return NicheDetail(
            **summary(found).model_dump(),
            series=[NicheMonth(month=m, launches=la, mentions=me) for m, la, me in series],
            gaps=[gap_item(g) for g in gaps],
        )

    @router.get("/gaps", response_model=list[GapItem])
    async def gaps(
        request: Request,
        niche_id: str | None = None,
        limit: int = Query(default=50, ge=1, le=500),
    ) -> list[GapItem]:
        async with sessions() as session:
            found = await NicheRepository(session).gaps(
                [niche_id] if niche_id else None, limit=limit
            )
        return [gap_item(g) for g in found]

    app.include_router(router)
    return app


app = create_analyst_app()
