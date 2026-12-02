"""M11 Verdict Engine: the only component that decides a verdict. Plain code, no model.

- ``POST /verdict``: ``VerdictRequest`` → ``Verdict`` (gates, weighted score,
  confidence, thresholds).
- ``POST /whatif``: ``EngineWhatIfRequest`` → ``Verdict`` with the sensitivity
  runs (BORDERLINE and what flips it) and what would make it GO.
- ``GET /rules``: the rules in force (``config/verdict.yaml``, a ConfigMap).

Run locally: ``uvicorn services.verdict.main:app --port 8011``
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, FastAPI

from schemas.api import EngineWhatIfRequest, ErrorResponse, VerdictRequest
from schemas.verdict import Verdict
from services.common.app import create_app
from services.common.config import ServiceSettings
from services.verdict.engine import VerdictEngine, load_config


class Settings(ServiceSettings):
    service_name: str = "verdict"
    verdict_config: str | None = None  # path; default config/verdict.yaml


def create_verdict_app(settings: Settings | None = None) -> FastAPI:
    from pathlib import Path

    settings = settings or Settings()
    config = (
        load_config(Path(settings.verdict_config)) if settings.verdict_config else load_config()
    )
    engine = VerdictEngine(config)
    app = create_app(settings, title="Verdict Engine (M11)")
    router = APIRouter(tags=["internal"])
    errors: dict[int | str, dict[str, Any]] = {422: {"model": ErrorResponse}}

    @router.post("/verdict", response_model=Verdict, responses=errors)
    async def verdict(body: VerdictRequest, rubrics: str = "r1") -> Verdict:
        return engine.verdict(body, rubrics)

    @router.post("/whatif", response_model=Verdict, responses=errors)
    async def whatif(body: EngineWhatIfRequest, rubrics: str = "r1") -> Verdict:
        return engine.whatif(body, rubrics)

    @router.get("/rules")
    async def rules() -> dict[str, Any]:
        return {"engine": engine.version, **config.model_dump(mode="json")}

    app.include_router(router)
    return app


app = create_verdict_app()
