"""M4 Scout agents service.

Internal endpoint (cluster-only): ``POST /scout`` runs the scouts on demand and
returns a ``ScoutReport`` (cards are also added to the snapshot store). The
scheduled path is ``python -m services.scouts.job`` (a CronJob later).

Scouts reach the internet only through M5 (``SCOUT_TOOLS_MODE`` / ``TOOLS_URL``).
Run locally: ``uvicorn services.scouts.main:app --port 8004``
"""

from __future__ import annotations

from fastapi import APIRouter, FastAPI, Request
from pydantic import BaseModel, Field

from schemas.api import ErrorResponse
from services.common.app import create_app
from services.scouts.factory import ScoutSettings, build_runner
from services.scouts.runner import ScoutReport, ScoutRunner


class ScoutRequest(BaseModel):
    query: str | None = Field(default=None, max_length=200, description="None = newest items")
    limit: int = Field(default=10, ge=1, le=50)
    sources: list[str] | None = None


def create_scouts_app(
    settings: ScoutSettings | None = None, runner: ScoutRunner | None = None
) -> FastAPI:
    settings = settings or ScoutSettings()
    app = create_app(settings, title="Scout agents (M4)")
    app.state.runner = runner or build_runner(settings)
    router = APIRouter(tags=["internal"])

    @router.post("/scout", response_model=ScoutReport, responses={422: {"model": ErrorResponse}})
    async def scout(body: ScoutRequest, request: Request) -> ScoutReport:
        active: ScoutRunner = request.app.state.runner
        return await active.run(query=body.query, limit=body.limit, sources=body.sources)

    app.include_router(router)
    return app


app = create_scouts_app()
