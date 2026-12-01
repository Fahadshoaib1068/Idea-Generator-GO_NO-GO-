"""M10 Scoring Model: applies a rubric to (idea, evidence, features) and returns
a dimension score (Guide Sections 3 and 6.2).

- ``POST /score``: ``ScoreRequest`` in, ``ScoreResult`` out (the ``DimensionScore``
  plus which path produced it: primary, fallback or abstain). 503 when every
  model failed; M9 then uses its rule score.

The fine-tuned model runs in its own server (llama.cpp ``llama-server`` with
the merged, quantised GGUF), reached at ``SCORER_MODEL_URL``. The hosted
fallback is Groq through M5 (``SCORER_FALLBACK_ENABLED``).

Run locally: ``uvicorn services.scorer.main:app --port 8010``
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, FastAPI, HTTPException

from schemas.api import ErrorResponse, ScoreRequest, ScoreResult
from services.common.app import create_app
from services.common.config import ServiceSettings
from services.llm.client import DEFAULT_GROQ_MODEL, LLMClient, OpenAICompatibleClient
from services.scorer.model import LocalModelClient, ScoringError, ScoringModel
from services.tools.client import HttpToolClient, ToolClient
from services.tools.config import load_config
from services.tools.fetcher import ToolLayer
from services.validators.rubrics import load_rubrics


class Settings(ServiceSettings):
    service_name: str = "scorer"
    # The fine-tuned model server (OpenAI-compatible), e.g. http://scorer-model:8080/v1
    scorer_model_url: str | None = None
    scorer_model_label: str = "scorer-lora@v1"
    scorer_fallback_enabled: bool = False
    groq_model: str = DEFAULT_GROQ_MODEL
    llm_tools_mode: Literal["inprocess", "http"] = "inprocess"
    tools_url: str = "http://tools:8000"


def build_model(settings: Settings) -> ScoringModel:
    primary: LLMClient | None = (
        LocalModelClient(settings.scorer_model_url, settings.scorer_model_label)
        if settings.scorer_model_url
        else None
    )
    fallback: LLMClient | None = None
    if settings.scorer_fallback_enabled:
        tools: ToolClient = (
            HttpToolClient(settings.tools_url)
            if settings.llm_tools_mode == "http"
            else ToolLayer(load_config())
        )
        fallback = OpenAICompatibleClient(tools, settings.groq_model, temperature=0.0)
    return ScoringModel(primary, fallback)


def create_scorer_app(
    settings: Settings | None = None, model: ScoringModel | None = None
) -> FastAPI:
    settings = settings or Settings()
    scoring = model or build_model(settings)
    rubrics = load_rubrics()
    app = create_app(settings, title="Scoring Model (M10)")
    app.state.metrics_extensions.append(lambda: scoring.render_metrics(settings.service_name))
    router = APIRouter(tags=["internal"])
    errors: dict[int | str, dict[str, Any]] = {
        422: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    }

    @router.post("/score", response_model=ScoreResult, responses=errors)
    async def score(body: ScoreRequest) -> ScoreResult:
        rubric = rubrics[body.dimension]
        if body.rubric_version != rubric.ref:
            raise HTTPException(status_code=422, detail=f"unknown rubric {body.rubric_version}")
        try:
            outcome = await scoring.score(body, rubric)
        except ScoringError as exc:
            raise HTTPException(status_code=503, detail=f"no model could score: {exc}") from exc
        return ScoreResult(
            score=outcome.score,
            path=outcome.path,
            attempts=outcome.attempts,
            latency_ms=outcome.latency_ms,
            tokens_in=outcome.tokens_in,
            tokens_out=outcome.tokens_out,
            fallback_reason=outcome.fallback_reason,
        )

    app.include_router(router)
    return app


app = create_scorer_app()
