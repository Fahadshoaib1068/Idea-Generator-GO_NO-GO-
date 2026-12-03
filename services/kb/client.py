"""Orchestrator integration: M6 as the Validate "Evidence" search.

``KbEvidenceRetriever`` implements M3's ``EvidenceRetriever``:

- ``search``: ``POST /search`` on the M6 service (hybrid search with reranking),
  so every score and claim cites real card ids.
- ``deep_search``: delegated (the M4 scouts through M5 when ``SCOUTS_ENABLED``),
  unchanged from Phase 4.
"""

from __future__ import annotations

import httpx

from schemas.api import SearchRequest, SearchResponse
from services.orchestrator.agents import (
    AgentError,
    AgentReply,
    EvidenceRetriever,
    TransientAgentError,
    Usage,
)


class KbEvidenceRetriever:
    def __init__(
        self,
        base_url: str,
        deep_search_delegate: EvidenceRetriever,
        *,
        timeout: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )
        self._deep = deep_search_delegate
        # Local embeddings and reranking: no per-call API cost.
        self.estimated_cost_usd = 0.0
        self.deep_search_cost_usd = deep_search_delegate.deep_search_cost_usd

    async def search(self, request: SearchRequest) -> AgentReply[SearchResponse]:
        try:
            response = await self._client.post("/search", json=request.model_dump(mode="json"))
        except httpx.TimeoutException as exc:
            raise TransientAgentError("knowledge base timed out") from exc
        except httpx.HTTPError as exc:
            raise TransientAgentError(f"knowledge base unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 500:
            raise TransientAgentError(f"knowledge base answered {response.status_code}")
        if response.status_code != 200:
            raise AgentError(f"knowledge base rejected the search ({response.status_code})")
        return AgentReply(
            SearchResponse.model_validate_json(response.content), Usage(model="kb-hybrid")
        )

    async def deep_search(self, request: SearchRequest) -> AgentReply[SearchResponse]:
        return await self._deep.deep_search(request)

    async def close(self) -> None:
        await self._client.aclose()
