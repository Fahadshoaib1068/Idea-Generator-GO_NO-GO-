"""Orchestrator integration: the four M9 scorers as M3 ``Scorer``s over HTTP."""

from __future__ import annotations

import httpx

from schemas.api import ScorerRunRequest, ScorerRunResponse, SearchResponse
from schemas.common import Dimension
from schemas.profile import StudentProfile
from schemas.scoring import DimensionScore
from services.orchestrator.agents import (
    AgentError,
    AgentReply,
    Scorer,
    TransientAgentError,
    Usage,
)
from services.validators.scorers import SCORERS


class ValidatorScorer:
    estimated_cost_usd = 0.0

    def __init__(self, name: str, client: httpx.AsyncClient) -> None:
        spec = SCORERS[name]
        self.name = name
        self.dimensions: tuple[Dimension, ...] = spec.dimensions
        self.uses_profile = spec.uses_profile
        self._client = client

    async def score(
        self,
        idea_text: str,
        profile: StudentProfile,
        evidence: SearchResponse,
        features: dict[str, float | int | bool | str],
    ) -> AgentReply[list[DimensionScore]]:
        body = ScorerRunRequest(
            idea_text=idea_text, profile=profile, evidence=evidence, features=features
        )
        try:
            response = await self._client.post(
                f"/scorers/{self.name}", json=body.model_dump(mode="json")
            )
        except httpx.TimeoutException as exc:
            raise TransientAgentError(f"{self.name} timed out") from exc
        except httpx.HTTPError as exc:
            raise TransientAgentError(f"M9 unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 500:
            raise TransientAgentError(f"{self.name} answered {response.status_code}")
        if response.status_code != 200:
            raise AgentError(f"{self.name} rejected the request ({response.status_code})")
        result = ScorerRunResponse.model_validate_json(response.content)
        models = sorted({s.model for s in result.scores})
        return AgentReply(
            result.scores,
            Usage(
                tokens_in=result.tokens_in,
                tokens_out=result.tokens_out,
                model=",".join(models) or None,
            ),
        )


def validator_scorers(
    base_url: str, *, timeout: float = 180.0, transport: httpx.AsyncBaseTransport | None = None
) -> list[Scorer]:
    client = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=timeout, transport=transport)
    return [ValidatorScorer(name, client) for name in SCORERS]
