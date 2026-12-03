"""Agent interfaces used by the M3 orchestrator.

Each interface is the contract of another module (M6, M7, M8, M9, M11, M12).
The orchestrator only talks to these Protocols, so a mock and a real HTTP client
are interchangeable. Every call returns its payload plus ``Usage`` (cost and
tokens) so the orchestrator can enforce budgets.

The language model never decides a verdict: ``VerdictEngine`` (M11) is the only
component that returns ``Verdict`` objects.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from schemas.api import (
    CheckRequest,
    CheckResponse,
    EngineWhatIfRequest,
    SearchRequest,
    SearchResponse,
    VerdictRequest,
)
from schemas.common import Dimension
from schemas.profile import StudentProfile
from schemas.scoring import DimensionScore
from schemas.verdict import Verdict


@dataclass(frozen=True)
class Usage:
    cost_usd: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0
    model: str | None = None
    pages: int = 0  # pages fetched from the internet (M4 via M5)


@dataclass(frozen=True)
class AgentReply[T]:
    value: T
    usage: Usage = field(default_factory=Usage)


class TransientAgentError(Exception):
    """A failure worth retrying (timeout upstream, 503, rate limit)."""


class AgentError(Exception):
    """A permanent failure: retrying will not help."""


# --- Data passed between Discover stages ------------------------------------------


@dataclass(frozen=True)
class NicheSelection:
    name: str
    trend: str  # rising | flat | saturated
    gap_evidence_ids: tuple[str, ...] = ()
    niche_id: str = ""
    keywords: tuple[str, ...] = ()
    # (gap title, its evidence ids); gap_evidence_ids is the flattened union
    gaps: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True)
class CandidateIdea:
    key: str
    title: str
    text: str
    niche: str
    gap_evidence_ids: tuple[str, ...] = ()
    round_introduced: int = 1


@dataclass(frozen=True)
class Objection:
    objection_id: str
    idea_key: str
    text: str
    evidence_ids: tuple[str, ...] = ()
    dimension: Dimension | None = None


@dataclass(frozen=True)
class Question:
    question_id: str
    text: str
    dimension: Dimension | None = None


# --- Interfaces ---------------------------------------------------------------------


class NicheAnalyst(Protocol):
    """M7: niches and trends that fit the profile and request."""

    estimated_cost_usd: float

    async def select_niches(
        self, profile: StudentProfile, niche: str | None
    ) -> AgentReply[list[NicheSelection]]: ...


class Ideator(Protocol):
    """M8: proposes ideas (round 1) and revises survivors (later rounds)."""

    estimated_cost_usd: float

    async def propose(
        self,
        profile: StudentProfile,
        niches: list[NicheSelection],
        survivors: list[CandidateIdea],
        round_no: int,
        max_ideas: int,
    ) -> AgentReply[list[CandidateIdea]]: ...


class GapAnalyst(Protocol):
    """M8: adds complaints and missing features (gap evidence) to each idea."""

    estimated_cost_usd: float

    async def enrich(self, ideas: list[CandidateIdea]) -> AgentReply[list[CandidateIdea]]: ...


class Skeptic(Protocol):
    """M8: argues against ideas (Discover) or against scores (Validate challenge)."""

    estimated_cost_usd: float

    async def object_to_ideas(self, ideas: list[CandidateIdea]) -> AgentReply[list[Objection]]: ...

    async def object_to_scores(
        self, idea_text: str, scores: list[DimensionScore]
    ) -> AgentReply[list[Objection]]: ...


class Critic(Protocol):
    """M12: keeps only claims backed by evidence."""

    estimated_cost_usd: float

    async def check(self, request: CheckRequest) -> AgentReply[CheckResponse]: ...


class Clarifier(Protocol):
    """Intake: asks a question only when the answer would change the result."""

    estimated_cost_usd: float

    async def questions(
        self, idea_text: str, profile: StudentProfile
    ) -> AgentReply[list[Question]]: ...


class EvidenceRetriever(Protocol):
    """M6 search, plus an optional on-demand deep search through M4/M5."""

    estimated_cost_usd: float
    deep_search_cost_usd: float

    async def search(self, request: SearchRequest) -> AgentReply[SearchResponse]: ...

    async def deep_search(self, request: SearchRequest) -> AgentReply[SearchResponse]: ...


class Scorer(Protocol):
    """M9 scorer (uses M10). Returns one score per dimension it owns."""

    name: str
    dimensions: tuple[Dimension, ...]
    #: Which inputs this scorer reads; used for selective reruns.
    uses_profile: bool
    estimated_cost_usd: float

    async def score(
        self,
        idea_text: str,
        profile: StudentProfile,
        evidence: SearchResponse,
        features: dict[str, float | int | bool | str],
    ) -> AgentReply[list[DimensionScore]]: ...


class VerdictEngine(Protocol):
    """M11: the only component that decides GO / PIVOT / NO-GO / INSUFFICIENT_EVIDENCE."""

    version: str
    weights_version: str
    estimated_cost_usd: float

    async def verdict(self, request: VerdictRequest) -> AgentReply[Verdict]: ...

    async def whatif(self, request: EngineWhatIfRequest) -> AgentReply[Verdict]: ...


@dataclass
class AgentSet:
    """Everything the orchestrator needs. Swap any member for a real client."""

    niche_analyst: NicheAnalyst
    ideator: Ideator
    gap_analyst: GapAnalyst
    skeptic: Skeptic
    critic: Critic
    clarifier: Clarifier
    evidence: EvidenceRetriever
    scorers: list[Scorer]
    verdict_engine: VerdictEngine
    rubric_set_version: str = "r0"
