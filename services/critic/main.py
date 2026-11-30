"""M12 Critic and Guardrails.

Stops unsupported claims and manipulation.

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.critic.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "critic"


app = create_app(Settings(), title="Critic and Guardrails (M12)")
