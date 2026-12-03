"""M5 Tool Layer service: the single controlled exit to the internet.

Internal endpoint (cluster-only, Guide Section 3): ``POST /fetch`` with a
``FetchRequest``; always answers 200 with a ``FetchResponse`` whose
``blocked_reason`` / ``error`` say why nothing was fetched.

Run locally: ``uvicorn services.tools.main:app --port 8005``
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request
from pydantic import SecretStr

from schemas.api import ErrorResponse, FetchRequest, FetchResponse
from services.common.app import create_app
from services.common.config import ServiceSettings
from services.storage.cache import Cache, InMemoryCache, RedisCache
from services.tools.config import load_config
from services.tools.fetcher import ToolLayer


class Settings(ServiceSettings):
    service_name: str = "tools"
    tool_layer_config: str | None = None  # path; default config/tool-layer.json
    redis_url: SecretStr | None = None  # shared fetch cache; unset = in-process


def create_tools_app(
    settings: Settings | None = None, tool_layer: ToolLayer | None = None
) -> FastAPI:
    settings = settings or Settings()
    if tool_layer is None:
        cache: Cache = (
            RedisCache.from_url(settings.redis_url.get_secret_value())
            if settings.redis_url and settings.redis_url.get_secret_value()
            else InMemoryCache()
        )
        tool_layer = ToolLayer(load_config(settings.tool_layer_config), cache=cache)
    layer = tool_layer

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await layer.close()

    app = create_app(settings, title="Tool Layer (M5)", lifespan=lifespan)
    app.state.tool_layer = layer
    app.state.metrics_extensions.append(lambda: layer.render_metrics(settings.service_name))

    router = APIRouter(tags=["internal"])

    @router.post("/fetch", response_model=FetchResponse, responses={422: {"model": ErrorResponse}})
    async def fetch(body: FetchRequest, request: Request) -> FetchResponse:
        tools: ToolLayer = request.app.state.tool_layer
        return await tools.fetch(body)

    app.include_router(router)
    return app


app = create_tools_app()
