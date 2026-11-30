"""M4 Scout agents.

Bring in new data from at least 3 public sources (Hacker News, GitHub, Product Hunt / Reddit /
YC).

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.scouts.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "scouts"


app = create_app(Settings(), title="Scout agents (M4)")
