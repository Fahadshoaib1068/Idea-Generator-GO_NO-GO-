"""Orchestrator integration: M8 as the Discover Ideator, Gap Analyst and Skeptic.

One HTTP client implements M3's ``Ideator``, ``GapAnalyst`` and ``Skeptic``
interfaces, translating between M3's dataclasses and the M8 JSON contracts.
Model token use is reported in ``Usage`` so M3's budget sees it (the Gemini
free tier costs nothing, so ``cost_usd`` stays 0).
"""

from __future__ import annotations

from typing import TypeVar

import httpx
from pydantic import BaseModel

from schemas.api import (
    AgentMeta,
    GapRef,
    IdeaCandidate,
    IdeasRequest,
    IdeasResponse,
    IdeateRequest,
    NicheBrief,
    NicheTrend,
    ObjectionItem,
    ObjectionsResponse,
    ScoreObjectionRequest,
)
from schemas.profile import StudentProfile
from schemas.scoring import DimensionScore
from services.orchestrator.agents import (
    AgentError,
    AgentReply,
    CandidateIdea,
    NicheSelection,
    Objection,
    TransientAgentError,
    Usage,
)

R = TypeVar("R", bound=BaseModel)


def _brief(n: NicheSelection) -> NicheBrief:
    trend = n.trend if n.trend in {t.value for t in NicheTrend} else "flat"
    return NicheBrief(
        name=n.name,
        trend=NicheTrend(trend),
        niche_id=n.niche_id,
        keywords=list(n.keywords),
        gaps=[GapRef(title=t, evidence_ids=list(ids)) for t, ids in n.gaps if ids],
    )


def to_candidate(i: CandidateIdea) -> IdeaCandidate:
    return IdeaCandidate(
        key=i.key,
        title=i.title,
        text=i.text,
        niche=i.niche,
        gap_evidence_ids=[e for e in i.gap_evidence_ids if "#c" in e],
        round_introduced=i.round_introduced,
    )


def from_candidate(i: IdeaCandidate) -> CandidateIdea:
    return CandidateIdea(
        key=i.key,
        title=i.title,
        text=i.text,
        niche=i.niche,
        gap_evidence_ids=tuple(i.gap_evidence_ids),
        round_introduced=i.round_introduced,
    )


def from_objection(o: ObjectionItem) -> Objection:
    return Objection(
        objection_id=o.objection_id,
        idea_key=o.idea_key,
        text=o.text,
        evidence_ids=tuple(o.evidence_ids),
        dimension=o.dimension,
    )


def _usage(meta: AgentMeta) -> Usage:
    return Usage(tokens_in=meta.tokens_in, tokens_out=meta.tokens_out, model=meta.model)


class IdeationClient:
    estimated_cost_usd = 0.0

    def __init__(
        self,
        base_url: str,
        *,
        timeout: float = 240.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )

    async def _post(self, path: str, body: BaseModel, out: type[R]) -> R:
        try:
            response = await self._client.post(path, json=body.model_dump(mode="json"))
        except httpx.TimeoutException as exc:
            raise TransientAgentError(f"M8 {path} timed out") from exc
        except httpx.HTTPError as exc:
            raise TransientAgentError(f"M8 unreachable: {type(exc).__name__}") from exc
        if response.status_code >= 500:
            raise TransientAgentError(f"M8 {path} answered {response.status_code}")
        if response.status_code != 200:
            raise AgentError(f"M8 {path} rejected the request ({response.status_code})")
        return out.model_validate_json(response.content)

    # Ideator
    async def propose(
        self,
        profile: StudentProfile,
        niches: list[NicheSelection],
        survivors: list[CandidateIdea],
        round_no: int,
        max_ideas: int,
    ) -> AgentReply[list[CandidateIdea]]:
        body = IdeateRequest(
            profile=profile,
            niches=[_brief(n) for n in niches],
            survivors=[to_candidate(s) for s in survivors],
            round_no=min(round_no, 3),
            max_ideas=max_ideas,
        )
        reply = await self._post("/ideate", body, IdeasResponse)
        return AgentReply([from_candidate(i) for i in reply.ideas], _usage(reply.meta))

    # Gap Analyst
    async def enrich(self, ideas: list[CandidateIdea]) -> AgentReply[list[CandidateIdea]]:
        body = IdeasRequest(ideas=[to_candidate(i) for i in ideas])
        reply = await self._post("/enrich", body, IdeasResponse)
        return AgentReply([from_candidate(i) for i in reply.ideas], _usage(reply.meta))

    # Skeptic
    async def object_to_ideas(self, ideas: list[CandidateIdea]) -> AgentReply[list[Objection]]:
        body = IdeasRequest(ideas=[to_candidate(i) for i in ideas])
        reply = await self._post("/object", body, ObjectionsResponse)
        return AgentReply([from_objection(o) for o in reply.objections], _usage(reply.meta))

    async def object_to_scores(
        self, idea_text: str, scores: list[DimensionScore]
    ) -> AgentReply[list[Objection]]:
        body = ScoreObjectionRequest(idea_text=idea_text, scores=scores)
        reply = await self._post("/object-scores", body, ObjectionsResponse)
        return AgentReply([from_objection(o) for o in reply.objections], _usage(reply.meta))

    async def close(self) -> None:
        await self._client.aclose()
