"""/health (process alive) and /ready (can serve now), shared by every service.

Readiness checks are registered per service, for example "postgres" in M2. A
failing check turns /ready into 503 so Kubernetes stops sending traffic.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, Response

from schemas.api import HealthResponse, HealthStatus

logger = logging.getLogger(__name__)

ReadinessCheck = Callable[[], Awaitable[bool]]


class HealthService:
    def __init__(self, service: str, version: str) -> None:
        self.service = service
        self.version = version
        self._checks: dict[str, ReadinessCheck] = {}

    def add_check(self, name: str, check: ReadinessCheck) -> None:
        self._checks[name] = check

    def liveness(self) -> HealthResponse:
        return HealthResponse(status=HealthStatus.OK, service=self.service, version=self.version)

    async def readiness(self) -> HealthResponse:
        results: dict[str, HealthStatus] = {}
        for name, check in self._checks.items():
            try:
                ok = await check()
            except Exception:
                logger.warning("readiness check failed", extra={"check": name}, exc_info=True)
                ok = False
            results[name] = HealthStatus.OK if ok else HealthStatus.UNAVAILABLE
        ready = all(status is HealthStatus.OK for status in results.values())
        return HealthResponse(
            status=HealthStatus.OK if ready else HealthStatus.UNAVAILABLE,
            service=self.service,
            version=self.version,
            checks=results,
        )


def health_router(health: HealthService) -> APIRouter:
    router = APIRouter(tags=["health"])

    @router.get("/health", response_model=HealthResponse)
    async def get_health() -> HealthResponse:
        return health.liveness()

    @router.get("/ready", response_model=HealthResponse)
    async def get_ready(response: Response) -> HealthResponse:
        result = await health.readiness()
        if result.status is not HealthStatus.OK:
            response.status_code = 503
        return result

    return router
