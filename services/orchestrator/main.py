"""M3 Orchestrator.

Supervisor that runs the Discover and Validate workflows as testable state machines.

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.orchestrator.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "orchestrator"


app = create_app(Settings(), title="Orchestrator (M3)")
