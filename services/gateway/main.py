"""M1 API Gateway: the only entrance to the system.

Layering: routes (HTTP) -> services (rules) -> repositories (M2 storage).
Public endpoints live under ``settings.api_prefix`` (``/api/v1``); /health,
/ready and /metrics are unversioned so probes and scrapers never change.

Run locally: ``uvicorn services.gateway.main:app --reload``
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from services.agentops.client import file_trace_sink, http_trace_sink
from services.analyst.client import AnalystNicheClient
from services.common.app import create_app
from services.common.health import HealthService
from services.critic.client import CriticClient
from services.gateway.config import GatewaySettings
from services.gateway.limits import install_rate_limit
from services.gateway.routes import auth, evidence, ideas, profile, runs
from services.gateway.security import PasswordHasher, TokenService
from services.ideation.client import IdeationClient
from services.kb.client import KbEvidenceRetriever
from services.orchestrator.agents import AgentSet
from services.orchestrator.mocks import mock_agent_set
from services.orchestrator.service import Orchestrator, OrchestratorSettings
from services.scouts.evidence import ScoutEvidenceRetriever
from services.scouts.factory import ScoutSettings, build_runner
from services.storage.cache import (
    Cache,
    CacheStats,
    InMemoryCache,
    RedisCache,
    RetrievalCache,
    VerdictCache,
)
from services.storage.database import create_engine, create_session_factory, ping
from services.storage.models import Base
from services.validators.client import validator_scorers
from services.validators.rubrics import load_rubrics, rubric_set_version
from services.verdict.client import LocalVerdictEngine, VerdictClient

logger = logging.getLogger(__name__)


def create_gateway_app(
    settings: GatewaySettings | None = None,
    *,
    cache: Cache | None = None,
    agents: AgentSet | None = None,
) -> FastAPI:
    settings = settings or GatewaySettings()
    database_url = settings.database_url.get_secret_value()
    auto_create = settings.db_auto_create and database_url.startswith("sqlite")
    engine = create_engine(database_url)
    if cache is None:
        if settings.redis_url is not None:
            cache = RedisCache.from_url(settings.redis_url.get_secret_value())
        else:
            logger.warning("REDIS_URL not set; using a process-local in-memory cache")
            cache = InMemoryCache()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if auto_create:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
        yield
        await orchestrator.shutdown()
        if isinstance(cache, RedisCache):
            await cache.close()
        await engine.dispose()

    app = create_app(
        settings,
        title="Idea Generator GO / NO-GO: API Gateway (M1)",
        description="Public API of the Idea Generator (M1). Every capability of Guide Section 3.",
        lifespan=lifespan,
    )
    app.state.rate_limiter = install_rate_limit(app, settings.gateway_rate_limit_per_minute)
    origins = [o.strip() for o in settings.gateway_cors_origins.split(",") if o.strip()]
    if origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_methods=["GET", "POST", "PUT"],
            allow_headers=["Authorization", "Content-Type", "Last-Event-ID", "X-Request-ID"],
            expose_headers=["X-Request-ID", "Retry-After"],
        )

    stats = CacheStats()
    app.state.engine = engine
    app.state.session_factory = create_session_factory(engine)
    app.state.cache = cache
    app.state.verdict_cache = VerdictCache(cache, settings.verdict_cache_ttl_seconds, stats)
    app.state.retrieval_cache = RetrievalCache(cache, settings.retrieval_cache_ttl_seconds, stats)
    app.state.password_hasher = PasswordHasher()
    app.state.tokens = TokenService(
        settings.resolved_jwt_secret(), settings.jwt_expires_minutes, settings.jwt_issuer
    )
    app.state.metrics_extensions.append(lambda: stats.render(settings.service_name))

    # M3 runs in this process for now; its agents are mocks until M6-M12 exist.
    if agents is None:
        agents = mock_agent_set()
        if settings.scouts_enabled:
            # Deep search = real M4 scouts through M5; plain search stays the M6 mock.
            agents.evidence = ScoutEvidenceRetriever(agents.evidence, build_runner(ScoutSettings()))
        if settings.kb_enabled:
            # Search = M6 hybrid search; deep search stays as configured above.
            agents.evidence = KbEvidenceRetriever(
                settings.kb_url, agents.evidence, timeout=settings.kb_timeout_seconds
            )
        if settings.analyst_enabled:
            agents.niche_analyst = AnalystNicheClient(settings.analyst_url)
        if settings.ideation_enabled:
            ideation = IdeationClient(settings.ideation_url)
            agents.ideator = ideation
            agents.gap_analyst = ideation
            agents.skeptic = ideation
        if settings.validators_enabled:
            agents.scorers = validator_scorers(settings.validators_url)
            agents.rubric_set_version = rubric_set_version(load_rubrics())
        if settings.verdict_enabled:
            # The real M11: in-process (deterministic, free) or the M11 service.
            agents.verdict_engine = (
                VerdictClient(settings.verdict_url, rubrics=agents.rubric_set_version)
                if settings.verdict_url
                else LocalVerdictEngine(agents.rubric_set_version)
            )
        if settings.critic_enabled:
            agents.critic = CriticClient(settings.critic_url)
    orchestrator = Orchestrator(
        agents,
        app.state.session_factory,
        app.state.verdict_cache,
        OrchestratorSettings(
            budget_usd=settings.run_budget_usd,
            budget_tokens=settings.run_budget_tokens,
            budget_steps=settings.run_budget_steps,
            budget_pages=settings.run_budget_pages,
            timeout_seconds=settings.agent_timeout_seconds,
            max_attempts=settings.agent_max_attempts,
            backoff_seconds=settings.agent_retry_backoff_seconds,
        ),
    )
    app.state.orchestrator = orchestrator
    if settings.agentops_url:
        orchestrator.trace_sink = http_trace_sink(settings.agentops_url)
    elif settings.traces_dir:
        orchestrator.trace_sink = file_trace_sink(settings.traces_dir)

    health: HealthService = app.state.health

    async def database_ready() -> bool:
        return await ping(engine)

    health.add_check("database", database_ready)
    health.add_check("cache", cache.ping)

    api = APIRouter(prefix=settings.api_prefix)
    for module in (auth, profile, runs, ideas, evidence):
        api.include_router(module.router)
    app.include_router(api)
    return app


app = create_gateway_app()
