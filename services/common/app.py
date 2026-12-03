"""App factory: every service gets the same logging, errors, request ids,
metrics and health endpoints, so each module stays independently deployable
while behaving the same way.
"""

from __future__ import annotations

import logging
import time
import uuid
from collections import Counter
from collections.abc import Awaitable, Callable
from contextlib import AbstractAsyncContextManager

from fastapi import FastAPI, Request, Response
from fastapi.responses import PlainTextResponse

from services.common.config import ServiceSettings
from services.common.errors import install_error_handlers
from services.common.health import HealthService, health_router
from services.common.logging import configure_logging, request_id_var

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"

Lifespan = Callable[[FastAPI], AbstractAsyncContextManager[None]]


class RequestMetrics:
    """Minimal in-process request counters, exposed in Prometheus text format."""

    def __init__(self, service: str) -> None:
        self.service = service
        self.requests: Counter[tuple[str, int]] = Counter()
        self.latency_ms_total = 0.0

    def record(self, method: str, status: int, latency_ms: float) -> None:
        self.requests[(method, status)] += 1
        self.latency_ms_total += latency_ms

    def render(self) -> str:
        lines = [
            "# HELP http_requests_total HTTP requests handled.",
            "# TYPE http_requests_total counter",
        ]
        for (method, status), count in sorted(self.requests.items()):
            lines.append(
                f'http_requests_total{{service="{self.service}",method="{method}",'
                f'status="{status}"}} {count}'
            )
        lines += [
            "# HELP http_request_latency_ms_total Summed request latency in milliseconds.",
            "# TYPE http_request_latency_ms_total counter",
            f'http_request_latency_ms_total{{service="{self.service}"}} '
            f"{self.latency_ms_total:.3f}",
        ]
        return "\n".join(lines) + "\n"


def create_app(
    settings: ServiceSettings,
    *,
    title: str,
    description: str = "",
    lifespan: Lifespan | None = None,
) -> FastAPI:
    configure_logging(settings.service_name, settings.log_level, settings.log_json)
    app = FastAPI(
        title=title, description=description, version=settings.service_version, lifespan=lifespan
    )
    # Extra Prometheus text blocks (for example cache hit/miss counters).
    app.state.metrics_extensions = []
    app.state.settings = settings
    health = HealthService(settings.service_name, settings.service_version)
    app.state.health = health
    metrics = RequestMetrics(settings.service_name)
    app.state.metrics = metrics

    install_error_handlers(app)

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        token = request_id_var.set(request_id)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            request_id_var.reset(token)
        latency_ms = (time.perf_counter() - start) * 1000
        response.headers[REQUEST_ID_HEADER] = request_id
        metrics.record(request.method, response.status_code, latency_ms)
        logger.info(
            "request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "latency_ms": round(latency_ms, 2),
            },
        )
        return response

    app.include_router(health_router(health))

    @app.get("/metrics", response_class=PlainTextResponse, tags=["health"])
    async def get_metrics() -> str:
        extensions: list[Callable[[], str]] = app.state.metrics_extensions
        return metrics.render() + "".join(render() for render in extensions)

    return app
