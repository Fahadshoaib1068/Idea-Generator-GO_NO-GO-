"""M1 API Gateway: the only entrance to the system.

Layering: routes (HTTP) -> services (rules) -> repositories (storage).
Public endpoints live under ``settings.api_prefix`` (``/api/v1``); /health,
/ready and /metrics are unversioned so probes and scrapers never change.

Run locally: ``uvicorn services.gateway.main:app --reload``
"""

from __future__ import annotations

from fastapi import APIRouter, FastAPI

from services.common.app import create_app
from services.gateway.config import GatewaySettings
from services.gateway.repositories.profile_repository import InMemoryProfileRepository
from services.gateway.routes import auth, ideas, profile, runs
from services.gateway.services.profile_service import ProfileService


def create_gateway_app(settings: GatewaySettings | None = None) -> FastAPI:
    settings = settings or GatewaySettings()
    app = create_app(
        settings,
        title="Idea Generator GO / NO-GO: API Gateway (M1)",
        description="Public API. Endpoints returning 501 are fixed contracts for later phases.",
    )
    # Swapped for the Postgres repository when M2 lands.
    app.state.profile_service = ProfileService(InMemoryProfileRepository())

    api = APIRouter(prefix=settings.api_prefix)
    for module in (auth, profile, runs, ideas):
        api.include_router(module.router)
    app.include_router(api)
    return app


app = create_gateway_app()
