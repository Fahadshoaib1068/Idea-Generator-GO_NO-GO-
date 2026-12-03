"""M9 Validation agents: four scorers, each with its own rubric, tools and output.

Internal endpoints (cluster-only):

- ``POST /scorers/{name}``: run one scorer (``demand_pain_scorer``,
  ``competition_differentiation_scorer``, ``feasibility_scorer``,
  ``risk_scorer``). M3 calls the four in parallel.
- ``GET /scorers``: the scorers, their dimensions and rubric versions.

Depends on M6 (``KB_URL``, product search) and M10 (``SCORER_URL``). Without
M10 (``SCORER_URL`` unset or failing) the rubric rules score from the features.

Run locally: ``uvicorn services.validators.main:app --port 8009``
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, FastAPI, HTTPException

from schemas.api import ErrorResponse, ScorerRunRequest, ScorerRunResponse
from services.analyst.main import http_search
from services.common.app import create_app
from services.common.config import ServiceSettings
from services.validators.rubrics import load_rubrics, rubric_set_version
from services.validators.scorers import SCORERS, ScoreFn, Search, Validator, http_score


class Settings(ServiceSettings):
    service_name: str = "validators"
    kb_url: str = "http://kb:8000"
    scorer_url: str | None = "http://scorer:8000"


def create_validators_app(
    settings: Settings | None = None,
    *,
    search: Search | None = None,
    score: ScoreFn | None = None,
) -> FastAPI:
    settings = settings or Settings()
    rubrics = load_rubrics()
    validator = Validator(
        search or http_search(settings.kb_url),
        score
        if score is not None
        else (http_score(settings.scorer_url) if settings.scorer_url else None),
        rubrics,
    )
    app = create_app(settings, title="Validation agents (M9)")
    router = APIRouter(tags=["internal"])
    errors: dict[int | str, dict[str, Any]] = {
        404: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
    }

    @router.get("/scorers")
    async def scorers() -> dict[str, Any]:
        return {
            "rubric_set": rubric_set_version(rubrics),
            "scorers": [
                {
                    "name": spec.name,
                    "dimensions": [d.value for d in spec.dimensions],
                    "rubrics": [rubrics[d].ref for d in spec.dimensions],
                    "uses_profile": spec.uses_profile,
                }
                for spec in SCORERS.values()
            ],
        }

    @router.post("/scorers/{name}", response_model=ScorerRunResponse, responses=errors)
    async def run(name: str, body: ScorerRunRequest) -> ScorerRunResponse:
        if name not in SCORERS:
            raise HTTPException(status_code=404, detail=f"unknown scorer {name}")
        return await validator.run(name, body)

    app.include_router(router)
    return app


app = create_validators_app()
