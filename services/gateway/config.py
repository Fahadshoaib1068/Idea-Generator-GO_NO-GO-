from __future__ import annotations

from pydantic import Field

from services.common.config import ServiceSettings


class GatewaySettings(ServiceSettings):
    service_name: str = "gateway"
    gateway_rate_limit_per_minute: int = Field(default=60, ge=1)
    gateway_cors_origins: str = "http://localhost:5173"
    # Upstream addresses are set at runtime (ConfigMap); never hard-coded in the image.
    orchestrator_url: str = "http://orchestrator:8000"
