"""M5 Tool Layer.

The single controlled exit to the internet.

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.tools.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "tools"


app = create_app(Settings(), title="Tool Layer (M5)")
