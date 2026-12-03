"""Orchestrator integration: M11 as M3's ``VerdictEngine``.

``LocalVerdictEngine`` runs the same engine in-process (no network) and
``VerdictClient`` calls the M11 service. Both are deterministic and free.
"""

from __future__ import annotations

import httpx

from schemas.api import EngineWhatIfRequest, VerdictRequest
from schemas.verdict import Verdict
from services.orchestrator.agents import AgentError, AgentReply, TransientAgentError, Usage
from services.verdict.engine import ENGINE_VERSION, VerdictEngine


class LocalVerdictEngine:
    estimated_cost_usd = 0.0

    def __init__(self, rubrics: str = "r1", engine: VerdictEngine | None = None) -> None:
        self._engine = engine or VerdictEngine()
        self.version = self._engine.version
        self.weights_version = self._engine.config.version
        self._rubrics = rubrics

    async def verdict(self, request: VerdictRequest) -> AgentReply[Verdict]:
        return AgentReply(self._engine.verdict(request, self._rubrics), Usage(model=self.version))

    async def whatif(self, request: EngineWhatIfRequest) -> AgentReply[Verdict]:
        return AgentReply(self._engine.whatif(request, self._rubrics), Usage(model=self.version))


class VerdictClient:
    estimated_cost_usd = 0.0
    version = ENGINE_VERSION

    def __init__(
        self,
        base_url: str,
        *,
        rubrics: str = "r1",
        weights_version: str = "w1",
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=15.0, transport=transport
        )
        self._rubrics = rubrics
        self.weights_version = weights_version

    async def _post(self, path: str, body: VerdictRequest | EngineWhatIfRequest) -> Verdict:
        try:
            response = await self._client.post(
                path, params={"rubrics": self._rubrics}, json=body.model_dump(mode="json")
            )
        except httpx.HTTPError as exc:
            raise TransientAgentError(f"M11 unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 500:
            raise TransientAgentError(f"M11 answered {response.status_code}")
        if response.status_code != 200:
            raise AgentError(f"M11 rejected the request ({response.status_code})")
        return Verdict.model_validate_json(response.content)

    async def verdict(self, request: VerdictRequest) -> AgentReply[Verdict]:
        return AgentReply(await self._post("/verdict", request), Usage(model=self.version))

    async def whatif(self, request: EngineWhatIfRequest) -> AgentReply[Verdict]:
        return AgentReply(await self._post("/whatif", request), Usage(model=self.version))
