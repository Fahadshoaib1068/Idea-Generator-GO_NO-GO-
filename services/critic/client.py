"""Orchestrator integration: M12 as M3's ``Critic`` (in-process or over HTTP)."""

from __future__ import annotations

import httpx

from schemas.api import CheckRequest, CheckResponse
from services.critic.guard import Critic, Lookup
from services.orchestrator.agents import AgentError, AgentReply, TransientAgentError, Usage


class LocalCritic:
    estimated_cost_usd = 0.0

    def __init__(self, lookup: Lookup | None = None) -> None:
        self._critic = Critic(lookup)

    async def check(self, request: CheckRequest) -> AgentReply[CheckResponse]:
        return AgentReply(await self._critic.check(request), Usage(model="m12-rules@v1"))


class CriticClient:
    estimated_cost_usd = 0.0

    def __init__(self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=30.0, transport=transport
        )

    async def check(self, request: CheckRequest) -> AgentReply[CheckResponse]:
        try:
            response = await self._client.post("/check", json=request.model_dump(mode="json"))
        except httpx.HTTPError as exc:
            raise TransientAgentError(f"M12 unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 500:
            raise TransientAgentError(f"M12 answered {response.status_code}")
        if response.status_code != 200:
            raise AgentError(f"M12 rejected the request ({response.status_code})")
        return AgentReply(
            CheckResponse.model_validate_json(response.content), Usage(model="m12-rules@v1")
        )
