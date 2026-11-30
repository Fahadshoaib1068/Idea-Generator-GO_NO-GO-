"""M9 Validation agents.

Four scorers in parallel: Demand and Pain, Competition and Differentiation, Feasibility for this
student, Risk.

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.validators.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "validators"


app = create_app(Settings(), title="Validation agents (M9)")
