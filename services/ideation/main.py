"""M8 Idea Generator agents.

Ideator, Gap Analyst and Skeptic debate to propose ideas that fit the profile.

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.ideation.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "ideation"


app = create_app(Settings(), title="Idea Generator agents (M8)")
