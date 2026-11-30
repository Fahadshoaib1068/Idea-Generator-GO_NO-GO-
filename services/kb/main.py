"""M6 Knowledge Base (RAG).

Searchable memory of idea cards and the source of every piece of evidence.

Phase 1 provides only the shared /health, /ready and /metrics endpoints.
Run locally: ``uvicorn services.kb.main:app --reload``
"""

from __future__ import annotations

from services.common.app import create_app
from services.common.config import ServiceSettings


class Settings(ServiceSettings):
    service_name: str = "kb"


app = create_app(Settings(), title="Knowledge Base (RAG) (M6)")
