"""M8 Idea Generator agents: Ideator, Gap Analyst and Skeptic.

Internal endpoints (cluster-only), one per debate step of the Discover workflow
(M3 runs the debate loop, at most 3 rounds):

- ``POST /ideate``: Ideator. Ideas that fit the profile and cite gap evidence.
- ``POST /enrich``: Gap Analyst. Adds complaints and missing features from M6.
- ``POST /object``: Skeptic. Evidence-backed objections against ideas.
- ``POST /object-scores``: Skeptic for Validate's challenge step.

The language model (Groq by default, or Gemini) is reached only through M5 (``TOOLS_URL``). Without
``LLM_ENABLED`` or a working key, the agents answer with their rules.

Run locally: ``uvicorn services.ideation.main:app --port 8008``
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import APIRouter, FastAPI

from schemas.api import (
    ErrorResponse,
    IdeasRequest,
    IdeasResponse,
    IdeateRequest,
    ObjectionsResponse,
    ScoreObjectionRequest,
)
from services.analyst.main import Search, http_search
from services.common.app import create_app
from services.common.config import ServiceSettings
from services.ideation.agents import GapAnalyst, Ideator, Skeptic
from services.llm.client import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_GROQ_MODEL,
    GeminiClient,
    LLMClient,
    OpenAICompatibleClient,
)
from services.tools.client import HttpToolClient, ToolClient
from services.tools.config import load_config
from services.tools.fetcher import ToolLayer


class Settings(ServiceSettings):
    service_name: str = "ideation"
    kb_url: str = "http://kb:8000"
    tools_url: str = "http://tools:8000"
    # inprocess (laptop): an in-process M5; http (Kubernetes): the M5 service.
    llm_tools_mode: Literal["inprocess", "http"] = "inprocess"
    llm_enabled: bool = False
    llm_provider: Literal["groq", "gemini"] = "groq"
    groq_model: str = DEFAULT_GROQ_MODEL
    gemini_model: str = DEFAULT_GEMINI_MODEL


def build_llm(settings: Settings) -> LLMClient | None:
    if not settings.llm_enabled:
        return None
    tools: ToolClient = (
        HttpToolClient(settings.tools_url)
        if settings.llm_tools_mode == "http"
        else ToolLayer(load_config())
    )
    if settings.llm_provider == "gemini":
        return GeminiClient(tools, settings.gemini_model)
    return OpenAICompatibleClient(tools, settings.groq_model)


def create_ideation_app(
    settings: Settings | None = None,
    *,
    search: Search | None = None,
    llm: LLMClient | None = None,
) -> FastAPI:
    settings = settings or Settings()
    search = search or http_search(settings.kb_url)
    model = llm if llm is not None else build_llm(settings)
    ideator = Ideator(model)
    gap_analyst = GapAnalyst(search)
    skeptic = Skeptic(search, model)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield

    app = create_app(settings, title="Idea Generator agents (M8)", lifespan=lifespan)
    router = APIRouter(tags=["internal"])
    errors: dict[int | str, dict[str, Any]] = {422: {"model": ErrorResponse}}

    @router.post("/ideate", response_model=IdeasResponse, responses=errors)
    async def ideate(body: IdeateRequest) -> IdeasResponse:
        return await ideator.propose(body)

    @router.post("/enrich", response_model=IdeasResponse, responses=errors)
    async def enrich(body: IdeasRequest) -> IdeasResponse:
        return await gap_analyst.enrich(body.ideas)

    @router.post("/object", response_model=ObjectionsResponse, responses=errors)
    async def object_to_ideas(body: IdeasRequest) -> ObjectionsResponse:
        return await skeptic.object_to_ideas(body.ideas)

    @router.post("/object-scores", response_model=ObjectionsResponse, responses=errors)
    async def object_to_scores(body: ScoreObjectionRequest) -> ObjectionsResponse:
        return await skeptic.object_to_scores(body)

    app.include_router(router)
    return app


app = create_ideation_app()
