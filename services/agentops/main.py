"""M13 AgenticOps.

Shows, limits and evaluates what the agents do.

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.agentops.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "agentops"


app = create_app(Settings(), title="AgenticOps (M13)")
