"""Orchestrator integration: M7 as the Discover "Niches" step (``NicheAnalyst``)."""

from __future__ import annotations

import httpx

from schemas.api import NicheSelectRequest, NicheSelectResponse
from schemas.profile import StudentProfile
from services.orchestrator.agents import (
    AgentError,
    AgentReply,
    NicheSelection,
    TransientAgentError,
    Usage,
)


def to_selections(response: NicheSelectResponse) -> list[NicheSelection]:
    return [
        NicheSelection(
            name=choice.niche.name,
            trend=choice.niche.trend.value,
            gap_evidence_ids=tuple(e for gap in choice.gaps for e in gap.evidence_ids),
            niche_id=choice.niche.niche_id,
            keywords=tuple(choice.niche.keywords),
            gaps=tuple((gap.title, tuple(gap.evidence_ids)) for gap in choice.gaps),
        )
        for choice in response.choices
    ]


class AnalystNicheClient:
    # Database work and one M6 search per query: no model cost.
    estimated_cost_usd = 0.0

    def __init__(
        self,
        base_url: str,
        *,
        limit: int = 3,
        timeout: float = 20.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )
        self._limit = limit

    async def select_niches(
        self, profile: StudentProfile, niche: str | None
    ) -> AgentReply[list[NicheSelection]]:
        body = NicheSelectRequest(profile=profile, niche=niche, limit=self._limit)
        try:
            response = await self._client.post("/niches/select", json=body.model_dump(mode="json"))
        except httpx.TimeoutException as exc:
            raise TransientAgentError("niche analyst timed out") from exc
        except httpx.HTTPError as exc:
            raise TransientAgentError(f"niche analyst unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 500:
            raise TransientAgentError(f"niche analyst answered {response.status_code}")
        if response.status_code != 200:
            raise AgentError(f"niche analyst rejected the request ({response.status_code})")
        selections = to_selections(NicheSelectResponse.model_validate_json(response.content))
        return AgentReply(selections, Usage(model="m7-analysis"))

    async def close(self) -> None:
        await self._client.aclose()
