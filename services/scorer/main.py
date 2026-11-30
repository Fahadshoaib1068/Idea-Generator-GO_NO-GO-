"""M10 Scoring Model.

Fine-tuned 1B to 3B model (LoRA / QLoRA) in its own container that applies the rubrics.

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.scorer.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "scorer"


app = create_app(Settings(), title="Scoring Model (M10)")
