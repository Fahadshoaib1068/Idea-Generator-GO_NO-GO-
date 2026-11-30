"""M7 Niche and Trend Analyst.

Clusters cards into niches and finds rising, flat and saturated niches and gaps.

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.analyst.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "analyst"


app = create_app(Settings(), title="Niche and Trend Analyst (M7)")
