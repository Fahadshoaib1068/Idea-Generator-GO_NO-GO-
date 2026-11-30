"""M11 Verdict Engine.

Turns the six scores into a verdict by fixed rules (Description Section 5).

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.verdict.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "verdict"


app = create_app(Settings(), title="Verdict Engine (M11)")
