"""Request and response bodies for the public (M1) and internal APIs (Guide Section 3).

Endpoints are implemented in later phases; the contracts are fixed here so every
service and the docs agree. See docs/api-contracts.md for the endpoint table.
"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import AnyHttpUrl, EmailStr, Field, model_validator

from schemas.cards import EvidenceItem
from schemas.common import (
    ContractModel,
    Dimension,
    EvidenceId,
    IdeaId,
    NonEmptyStr,
    RunId,
    Source,
    UserId,
)
from schemas.profile import Compute, Goal, StudentProfile
from schemas.scoring import DimensionScore
from schemas.verdict import Thresholds, Verdict, VerdictLabel, Weights

# =============================================================================
# Shared envelopes
# =============================================================================


class ErrorDetail(ContractModel):
    code: NonEmptyStr = Field(examples=["validation_error"])
    message: NonEmptyStr
    details: Any = None
    request_id: str | None = None


class ErrorResponse(ContractModel):
    """Every error from every service has this shape."""

    error: ErrorDetail


class HealthStatus(StrEnum):
    OK = "ok"
    DEGRADED = "degraded"
    UNAVAILABLE = "unavailable"


class HealthResponse(ContractModel):
    status: HealthStatus
    service: NonEmptyStr
    version: NonEmptyStr
    checks: dict[str, HealthStatus] = Field(default_factory=dict)


# =============================================================================
# Public API (M1 gateway), served under /api/v1
# =============================================================================


class RegisterRequest(ContractModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class LoginRequest(ContractModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(ContractModel):
    access_token: NonEmptyStr
    token_type: str = "bearer"
    expires_in: int = Field(gt=0, description="Seconds until the token expires")
    user_id: UserId


class ProfileUpdate(ContractModel):
    """Body of PUT /profile. The user id comes from the token, never the body."""

    skills: list[str] = Field(default_factory=list)
    hours_per_week: float = Field(gt=0, le=168)
    weeks_available: int = Field(ge=1, le=52)
    team_size: int = Field(default=1, ge=1, le=10)
    compute: Compute = Compute.LAPTOP
    goal: Goal
    interests: list[str] = Field(default_factory=list)


class DiscoverRequest(ContractModel):
    niche: str | None = Field(default=None, description="Niche wish; None means in general")
    max_ideas: int = Field(default=5, ge=1, le=20)


class ValidateRequest(ContractModel):
    title: NonEmptyStr = Field(max_length=200)
    text: NonEmptyStr = Field(max_length=5000, description="The student's idea in their words")
    idea_id: IdeaId | None = Field(default=None, description="Re-validate an existing idea")


class RunKind(StrEnum):
    DISCOVER = "discover"
    VALIDATE = "validate"


class RunState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING_FOR_ANSWER = "waiting_for_answer"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class RunCreated(ContractModel):
    run_id: RunId
    kind: RunKind
    state: RunState = RunState.QUEUED


class ClarifyingQuestion(ContractModel):
    question_id: NonEmptyStr
    text: NonEmptyStr
    dimension: Dimension | None = None


class ApprovalRequest(ContractModel):
    approval_id: NonEmptyStr
    action: NonEmptyStr = Field(examples=["deep_search"])
    estimated_cost_usd: float = Field(ge=0)
    budget_remaining_usd: float


class RankedIdea(ContractModel):
    idea_id: IdeaId
    title: NonEmptyStr
    verdict: VerdictLabel
    score: float | None = None
    short_reason: str = ""
    gap_evidence_ids: list[EvidenceId] = Field(default_factory=list)


class RunStatus(ContractModel):
    run_id: RunId
    kind: RunKind
    state: RunState
    cost_usd: float = Field(default=0, ge=0)
    pending_question: ClarifyingQuestion | None = None
    pending_approval: ApprovalRequest | None = None
    verdict: Verdict | None = Field(default=None, description="Validate result")
    ideas: list[RankedIdea] = Field(default_factory=list, description="Discover result")
    cache_hit: bool = Field(
        default=False, description="True when the verdict was served from the M2 cache"
    )
    error: str | None = None


class RunEventType(StrEnum):
    AGENT_STARTED = "agent_started"
    AGENT_FINISHED = "agent_finished"
    TOOL_CALL = "tool_call"
    COST_UPDATE = "cost_update"
    QUESTION = "question"
    APPROVAL_REQUIRED = "approval_required"
    RESULT = "result"
    ERROR = "error"


class RunEvent(ContractModel):
    """One message on GET /runs/{id}/events (Server-Sent Events)."""

    run_id: RunId
    seq: int = Field(ge=0)
    type: RunEventType
    agent: str | None = None
    tool: str | None = None
    cost_usd: float = Field(default=0, ge=0)
    data: dict[str, Any] = Field(default_factory=dict)
    ts: datetime


class AnswerRequest(ContractModel):
    question_id: NonEmptyStr
    answer: NonEmptyStr = Field(max_length=2000)


class ApprovalDecision(StrEnum):
    APPROVE = "approve"
    DECLINE = "decline"


class ApproveRequest(ContractModel):
    approval_id: NonEmptyStr
    decision: ApprovalDecision


class ChallengeRequest(ContractModel):
    version: int = Field(ge=1)
    dimension: Dimension
    claim: NonEmptyStr = Field(max_length=2000)
    evidence_ids: list[EvidenceId] = Field(default_factory=list)


class ChallengeOutcome(StrEnum):
    DEFENDED = "defended"
    REMOVED = "removed"


class ChallengeResponse(ContractModel):
    outcome: ChallengeOutcome
    explanation: str
    updated_score: DimensionScore | None = None
    verdict: Verdict


class WhatIfRequest(ContractModel):
    version: int = Field(ge=1)
    change: NonEmptyStr = Field(max_length=1000, description="One proposed change to apply")


class IdeaSummary(ContractModel):
    idea_id: IdeaId
    title: NonEmptyStr
    source: str = Field(examples=["own", "generated"])
    latest_version: int = Field(ge=1)
    latest_verdict: VerdictLabel | None = None
    created_at: datetime


class IdeaVersion(ContractModel):
    idea_id: IdeaId
    version: int = Field(ge=1)
    text: NonEmptyStr
    created_at: datetime
    verdict: Verdict | None = None


class CompareRow(ContractModel):
    dimension: Dimension
    a: float | None
    b: float | None


class CompareResponse(ContractModel):
    idea_a: IdeaId
    idea_b: IdeaId
    rows: list[CompareRow]
    verdict_a: VerdictLabel | None = None
    verdict_b: VerdictLabel | None = None


# =============================================================================
# Internal APIs (cluster-only)
# =============================================================================


class FetchMethod(StrEnum):
    GET = "get"
    POST = "post"


class FetchPurpose(StrEnum):
    SOURCE = "source"  # a scout reading a public data source (needs ``source``)
    MODEL = "model"  # an agent calling a hosted language model (Gemini)


class FetchRequest(ContractModel):
    """M5 POST /fetch.

    ``POST`` with a JSON body exists only for official APIs that require it (the
    Product Hunt GraphQL API, the Gemini API). M5 refuses it for any host whose
    allow-list entry does not set ``allow_post``.
    """

    url: AnyHttpUrl
    source: Source | None = None
    purpose: FetchPurpose = FetchPurpose.SOURCE
    method: FetchMethod = FetchMethod.GET
    json_body: dict[str, Any] | None = Field(
        default=None, description="JSON request body; only with method=post"
    )
    run_id: RunId | None = None
    use_cache: bool = True

    @model_validator(mode="after")
    def _body_only_with_post(self) -> FetchRequest:
        if self.json_body is not None and self.method is not FetchMethod.POST:
            raise ValueError("json_body is only allowed with method=post")
        if self.purpose is FetchPurpose.SOURCE and self.source is None:
            raise ValueError("source is required when purpose=source")
        return self


class FetchResponse(ContractModel):
    url: AnyHttpUrl
    status_code: int
    content_type: str = ""
    text: str = Field(description="Sanitised text: instructions aimed at models stripped")
    from_cache: bool = False
    sanitised: bool = True
    blocked_reason: str | None = Field(
        default=None, description="Set when allow-list, robots.txt or rate limit refused it"
    )
    error: str | None = Field(
        default=None,
        description="Set when the fetch was allowed but failed (network, HTTP 5xx, too large)",
    )
    injections_removed: int = Field(
        default=0, ge=0, description="Model-targeted instructions neutralised by the sanitiser"
    )
    fetched_at: datetime

    @property
    def ok(self) -> bool:
        return self.blocked_reason is None and self.error is None and 200 <= self.status_code < 300


class SearchFilters(ContractModel):
    sources: list[Source] = Field(default_factory=list)
    niches: list[str] = Field(default_factory=list)
    published_after: datetime | None = None
    published_before: datetime | None = None


class SearchRequest(ContractModel):
    """M6 POST /search."""

    query: NonEmptyStr = Field(max_length=1000)
    filters: SearchFilters = Field(default_factory=SearchFilters)
    top_k: int = Field(default=10, ge=1, le=50)


class SearchHit(ContractModel):
    evidence: EvidenceItem
    score: float


class SearchResponse(ContractModel):
    hits: list[SearchHit]
    cache_hit: bool = False


class ScoreRequest(ContractModel):
    """M10 POST /score."""

    rubric_version: NonEmptyStr = Field(examples=["demand_pain@v3"])
    dimension: Dimension
    idea_text: NonEmptyStr
    profile: StudentProfile
    evidence: list[EvidenceItem]
    features: dict[str, float | int | bool | str] = Field(default_factory=dict)


class ScoreResult(ContractModel):
    """M10 POST /score response: the dimension score plus how it was produced."""

    score: DimensionScore
    path: str = Field(examples=["primary", "fallback", "abstain"])
    attempts: int = Field(ge=0)
    latency_ms: float = Field(ge=0)
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    fallback_reason: str | None = None


class ScorerRunRequest(ContractModel):
    """M9 POST /scorers/{name}: one scorer over the retrieved evidence."""

    idea_text: NonEmptyStr
    profile: StudentProfile
    evidence: SearchResponse
    features: dict[str, float | int | bool | str] = Field(default_factory=dict)


class ScorerRunResponse(ContractModel):
    scores: list[DimensionScore]
    paths: dict[str, str] = Field(
        default_factory=dict, description="Per dimension: primary, fallback, rules or abstain"
    )
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)


class VerdictRequest(ContractModel):
    """M11 POST /verdict. Plain code decides: no model is called."""

    idea_id: IdeaId
    version: int = Field(ge=1)
    run_id: RunId
    profile: StudentProfile
    scores: list[DimensionScore] = Field(max_length=6)
    n_sources: int = Field(ge=0)
    n_platforms: int = Field(ge=0)
    estimated_effort_hours: float = Field(ge=0)
    risk_blocker: str | None = None
    duplicate_product: str | None = None
    weights: Weights | None = Field(default=None, description="None means the goal preset")
    thresholds: Thresholds | None = None


class EngineWhatIfRequest(ContractModel):
    """M11 POST /whatif: find the smallest change that flips the verdict."""

    base: VerdictRequest
    target: VerdictLabel = VerdictLabel.GO


class Claim(ContractModel):
    claim_id: NonEmptyStr
    text: NonEmptyStr
    evidence_ids: list[EvidenceId] = Field(default_factory=list)


class CheckRequest(ContractModel):
    """M12 POST /check."""

    claims: list[Claim]
    evidence: list[EvidenceItem]


class ClaimCheck(ContractModel):
    claim_id: NonEmptyStr
    supported: bool
    reason: str = ""


class CheckResponse(ContractModel):
    results: list[ClaimCheck]
    injection_detected: bool = False


class NicheTrend(StrEnum):
    RISING = "rising"
    FLAT = "flat"
    SATURATED = "saturated"


class GapItem(ContractModel):
    """A gap (M7): recurring demand in a niche that few products serve."""

    gap_id: NonEmptyStr
    niche_id: NonEmptyStr
    niche: NonEmptyStr
    title: NonEmptyStr
    description: str = ""
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    demand: int = Field(ge=0)
    supply: int = Field(ge=0)
    score: float = Field(ge=0)


class NicheSummary(ContractModel):
    niche_id: NonEmptyStr
    name: NonEmptyStr
    keywords: list[str] = Field(default_factory=list)
    size: int = Field(ge=0)
    products: int = Field(ge=0)
    trend: NicheTrend
    trend_growth: float = Field(description="Change of the niche's share of activity")


class NicheMonth(ContractModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    launches: int = Field(ge=0)
    mentions: int = Field(ge=0)


class NicheDetail(NicheSummary):
    series: list[NicheMonth] = Field(default_factory=list)
    gaps: list[GapItem] = Field(default_factory=list)


class NicheSelectRequest(ContractModel):
    """M7 POST /niches/select: niches that fit a profile and an optional niche wish."""

    profile: StudentProfile
    niche: str | None = None
    limit: int = Field(default=3, ge=1, le=10)


class NicheChoice(ContractModel):
    niche: NicheSummary
    gaps: list[GapItem] = Field(default_factory=list)
    match: float = Field(ge=0, description="How well the niche fits the request")


class NicheSelectResponse(ContractModel):
    choices: list[NicheChoice]


# --- M8 Idea Generator agents (internal) ---------------------------------------


class GapRef(ContractModel):
    title: NonEmptyStr
    evidence_ids: list[EvidenceId] = Field(min_length=1)


class NicheBrief(ContractModel):
    """A niche chosen by M7, as M8 receives it."""

    name: NonEmptyStr
    trend: NicheTrend = NicheTrend.FLAT
    niche_id: str = ""
    keywords: list[str] = Field(default_factory=list)
    gaps: list[GapRef] = Field(default_factory=list)


class IdeaCandidate(ContractModel):
    key: NonEmptyStr = Field(pattern=r"^cand_[A-Za-z0-9_-]+$")
    title: NonEmptyStr = Field(max_length=200)
    text: NonEmptyStr = Field(max_length=2000)
    niche: NonEmptyStr
    gap_evidence_ids: list[EvidenceId] = Field(default_factory=list)
    round_introduced: int = Field(default=1, ge=1)


class IdeateRequest(ContractModel):
    """M8 POST /ideate: the Ideator proposes (round 1) or revises (later rounds)."""

    profile: StudentProfile
    niches: list[NicheBrief]
    survivors: list[IdeaCandidate] = Field(default_factory=list)
    round_no: int = Field(default=1, ge=1, le=3)
    max_ideas: int = Field(default=5, ge=1, le=20)


class IdeasRequest(ContractModel):
    """M8 POST /enrich (Gap Analyst) and POST /object (Skeptic)."""

    ideas: list[IdeaCandidate]


class AgentMeta(ContractModel):
    agent: NonEmptyStr
    model: str | None = Field(default=None, description="None when the rules answered")
    fallback: bool = Field(default=False, description="True when the model was unavailable")
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)


class IdeasResponse(ContractModel):
    ideas: list[IdeaCandidate]
    meta: AgentMeta


class ObjectionItem(ContractModel):
    objection_id: NonEmptyStr
    idea_key: str = ""
    text: NonEmptyStr
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    dimension: Dimension | None = None


class ScoreObjectionRequest(ContractModel):
    """M8 POST /object-scores: the Skeptic argues against Validate scores."""

    idea_text: NonEmptyStr
    scores: list[DimensionScore]


class ObjectionsResponse(ContractModel):
    objections: list[ObjectionItem]
    meta: AgentMeta


class TraceAccepted(ContractModel):
    """M13 POST /trace response."""

    run_id: RunId
    step_id: int
    stored: bool = True
