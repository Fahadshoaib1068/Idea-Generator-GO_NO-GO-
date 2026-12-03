"""How other modules reach the internet: ONLY through a ``ToolClient``.

- ``ToolLayer`` (in-process M5) satisfies the protocol directly.
- ``HttpToolClient`` calls the M5 service's internal ``POST /fetch``. This is
  what scouts use in Kubernetes, where a NetworkPolicy gives only M5 pods
  internet egress.
"""

from __future__ import annotations

from typing import Protocol

import httpx

from schemas.api import FetchRequest, FetchResponse


class ToolClient(Protocol):
    async def fetch(self, request: FetchRequest) -> FetchResponse: ...


class HttpToolClient:
    """Client for M5's internal API. ``base_url`` is the in-cluster TOOLS_URL."""

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )

    async def fetch(self, request: FetchRequest) -> FetchResponse:
        response = await self._client.post("/fetch", json=request.model_dump(mode="json"))
        response.raise_for_status()
        return FetchResponse.model_validate_json(response.content)

    async def close(self) -> None:
        await self._client.aclose()
