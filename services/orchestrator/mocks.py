"""MOCK agents. Deterministic stand-ins for modules that do not exist yet.

Every class here is a placeholder for a real service (M6, M7, M8, M9/M10, M11,
M12). They follow the interfaces in ``agents.py`` exactly, use no network and no
model, and return the same output for the same input, so orchestrator tests are
fast and repeatable. Their numbers are NOT meaningful judgements.

Default behaviour that tests and the demo rely on:

- Evidence: 4 cards on 3 platforms; an idea containing "obscure" finds only 1
  card. ``deep_search`` (expensive, needs approval when over budget) adds 4.
- Clarifier: asks one question when the idea has fewer than 6 words.
- Discover: round 1 proposes two ideas per niche; any idea whose title contains
  "Clone" draws an evidence-backed objection (so it is dropped).
- ``MockVerdictEngine`` is a stand-in for M11 using the published starting rules
  (gates, preset weights, T_go 70 / T_no 50 / floor 1.5, confidence formula).
  The real deterministic engine replaces it in the M11 phase.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime

from pydantic import AnyHttpUrl

from schemas.api import (
    CheckRequest,
    CheckResponse,
    ClaimCheck,
    EngineWhatIfRequest,
    SearchHit,
    SearchRequest,
    SearchResponse,
    VerdictRequest,
)
from schemas.cards import EvidenceItem
from schemas.common import FLOORED_DIMENSIONS, Dimension, Source
from schemas.profile import Goal, StudentProfile
from schemas.scoring import DimensionScore
from schemas.verdict import (
    Gates,
    GateStatus,
    Sensitivity,
    Stability,
    Thresholds,
    Verdict,
    VerdictLabel,
    VerdictVersions,
    Weights,
    WhatIfChange,
)
from services.orchestrator.agents import (
    AgentReply,
    AgentSet,
    CandidateIdea,
    NicheSelection,
    Objection,
    Question,
    Scorer,
    Usage,
)

MOCK_MODEL = "mock@v0"
PLATFORMS = (Source.HACKERNEWS, Source.REDDIT, Source.GITHUB, Source.PRODUCTHUNT)


def _digest(text: str, length: int = 6) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:length]


def _usage(cost: float, tokens: int = 200) -> Usage:
    return Usage(cost_usd=cost, tokens_in=tokens, tokens_out=tokens // 4, model=MOCK_MODEL)


def _evidence(seed: str, count: int, offset: int = 0) -> list[SearchHit]:
    hits = []
    for i in range(offset, offset + count):
        card = f"card_{_digest(seed + str(i))}"
        platform = PLATFORMS[i % 3] if offset == 0 else PLATFORMS[(i % 2) + 2]
        hits.append(
            SearchHit(
                evidence=EvidenceItem(
                    evidence_id=f"{card}#c0",
                    card_id=card,
                    quote=f"Users complain about this problem ({i}).",
                    source=platform,
                    url=AnyHttpUrl(f"https://example.com/{card}"),
                    retrieved_at=datetime(2026, 11, 1, tzinfo=UTC),
                ),
                score=1.0 - i * 0.05,
            )
        )
    return hits


class MockEvidenceRetriever:
    estimated_cost_usd = 0.001
    deep_search_cost_usd = 0.06

    async def search(self, request: SearchRequest) -> AgentReply[SearchResponse]:
        count = 1 if "obscure" in request.query.lower() else 4
        return AgentReply(SearchResponse(hits=_evidence(request.query, count)), _usage(0.001))

    async def deep_search(self, request: SearchRequest) -> AgentReply[SearchResponse]:
        hits = _evidence(request.query, 4, offset=10)
        return AgentReply(SearchResponse(hits=hits), _usage(self.deep_search_cost_usd, 2000))


class MockClarifier:
    estimated_cost_usd = 0.0005

    async def questions(
        self, idea_text: str, profile: StudentProfile
    ) -> AgentReply[list[Question]]:
        if len(idea_text.split()) >= 6:
            return AgentReply([], _usage(0.0005))
        question = Question(
            question_id=f"q_{_digest(idea_text)}",
            text="Who exactly is the user, and what problem do they have today?",
            dimension=Dimension.DEMAND_PAIN,
        )
        return AgentReply([question], _usage(0.0005))


def _ids(evidence: SearchResponse, n: int | None = None) -> list[str]:
    ids = [hit.evidence.evidence_id for hit in evidence.hits]
    return ids if n is None else ids[:n]


def _abstain(dimension: Dimension, rubric: str) -> DimensionScore:
    return DimensionScore(
        dimension=dimension,
        score=0,
        confidence=0,
        abstained=True,
        reason="No evidence retrieved",
        rubric_version=f"{dimension.value}@{rubric}",
        model=MOCK_MODEL,
    )


class _MockScorerBase:
    name = "base"
    dimensions: tuple[Dimension, ...] = ()
    uses_profile = False
    estimated_cost_usd = 0.002
    rubric = "v0"

    def _score(
        self,
        dimension: Dimension,
        score: float,
        evidence: SearchResponse,
        reason: str,
        features: dict[str, float | int | bool | str] | None = None,
    ) -> DimensionScore:
        ids = _ids(evidence, 3)
        if not ids:
            return _abstain(dimension, self.rubric)
        return DimensionScore(
            dimension=dimension,
            score=max(0.0, min(5.0, round(score, 2))),
            confidence=min(0.9, 0.4 + 0.1 * len(evidence.hits)),
            evidence_ids=ids,
            features=features or {},
            reason=reason,
            rubric_version=f"{dimension.value}@{self.rubric}",
            model=MOCK_MODEL,
        )


class MockDemandPainScorer(_MockScorerBase):
    name = "demand_pain_scorer"
    dimensions: tuple[Dimension, ...] = (Dimension.DEMAND_PAIN,)

    async def score(
        self,
        idea_text: str,
        profile: StudentProfile,
        evidence: SearchResponse,
        features: dict[str, float | int | bool | str],
    ) -> AgentReply[list[DimensionScore]]:
        n = int(features.get("n_sources", 0))
        value = 1.0 + 0.75 * n
        return AgentReply(
            [self._score(Dimension.DEMAND_PAIN, value, evidence, f"{n} sources show the problem")],
            _usage(0.002),
        )


class MockCompetitionScorer(_MockScorerBase):
    name = "competition_differentiation_scorer"
    dimensions: tuple[Dimension, ...] = (Dimension.COMPETITION, Dimension.DIFFERENTIATION)

    async def score(
        self,
        idea_text: str,
        profile: StudentProfile,
        evidence: SearchResponse,
        features: dict[str, float | int | bool | str],
    ) -> AgentReply[list[DimensionScore]]:
        text = idea_text.lower()
        crowded = "clone" in text or "todo" in text
        competition = 1.5 if crowded else 3.5
        differentiation = 1.5 if crowded else (4.0 if "unique" in text else 3.0)
        extra: dict[str, float | int | bool | str] = (
            {"duplicate_product": "ExistingApp"} if crowded else {}
        )
        return AgentReply(
            [
                self._score(
                    Dimension.COMPETITION, competition, evidence, "Competitors found", extra
                ),
                self._score(Dimension.DIFFERENTIATION, differentiation, evidence, "Gap analysis"),
            ],
            _usage(0.002),
        )


class MockFeasibilityScorer(_MockScorerBase):
    """Feasibility for this student, plus learning value (both depend on the profile)."""

    name = "feasibility_scorer"
    dimensions: tuple[Dimension, ...] = (Dimension.FEASIBILITY, Dimension.LEARNING)
    uses_profile = True

    async def score(
        self,
        idea_text: str,
        profile: StudentProfile,
        evidence: SearchResponse,
        features: dict[str, float | int | bool | str],
    ) -> AgentReply[list[DimensionScore]]:
        effort = 80.0 + 4.0 * len(idea_text.split())
        if "platform" in idea_text.lower():
            effort *= 4
        ratio = profile.total_hours / effort
        feasibility = min(5.0, 1.0 + 2.0 * ratio)
        overlap = len(set(profile.skills) | set(profile.interests))
        learning = min(5.0, 3.0 + 0.5 * overlap)
        return AgentReply(
            [
                self._score(
                    Dimension.FEASIBILITY,
                    feasibility,
                    evidence,
                    f"{profile.total_hours:.0f} h available for ~{effort:.0f} h of work",
                    {"estimated_effort_hours": effort},
                ),
                self._score(Dimension.LEARNING, learning, evidence, "Matches skills and interests"),
            ],
            _usage(0.002),
        )


class MockRiskScorer(_MockScorerBase):
    name = "risk_scorer"
    dimensions: tuple[Dimension, ...] = (Dimension.RISK,)

    async def score(
        self,
        idea_text: str,
        profile: StudentProfile,
        evidence: SearchResponse,
        features: dict[str, float | int | bool | str],
    ) -> AgentReply[list[DimensionScore]]:
        risky = any(word in idea_text.lower() for word in ("medical", "gambling", "diagnosis"))
        extra: dict[str, float | int | bool | str] = (
            {"risk_blocker": "Regulated domain (medical or gambling)"} if risky else {}
        )
        value = 1.0 if risky else 4.0
        return AgentReply(
            [self._score(Dimension.RISK, value, evidence, "Legal and platform review", extra)],
            _usage(0.002),
        )


def default_scorers() -> list[Scorer]:
    return [
        MockDemandPainScorer(),
        MockCompetitionScorer(),
        MockFeasibilityScorer(),
        MockRiskScorer(),
    ]


# --- Discover agents ---------------------------------------------------------------


class MockNicheAnalyst:
    estimated_cost_usd = 0.001

    async def select_niches(
        self, profile: StudentProfile, niche: str | None
    ) -> AgentReply[list[NicheSelection]]:
        names = [niche] if niche else (profile.interests[:2] or ["devtools", "education"])
        selections = [
            NicheSelection(name=n, trend="rising", gap_evidence_ids=(f"card_{_digest(n)}#c0",))
            for n in names
        ]
        return AgentReply(selections, _usage(0.001))


class MockIdeator:
    estimated_cost_usd = 0.004

    async def propose(
        self,
        profile: StudentProfile,
        niches: list[NicheSelection],
        survivors: list[CandidateIdea],
        round_no: int,
        max_ideas: int,
    ) -> AgentReply[list[CandidateIdea]]:
        if round_no > 1:
            return AgentReply(list(survivors), _usage(0.002))
        ideas: list[CandidateIdea] = []
        for niche in niches:
            for title, body in (
                (
                    f"{niche.name.title()} feedback assistant",
                    f"A tool that collects and summarises user complaints in {niche.name} "
                    "so small teams can prioritise fixes",
                ),
                (
                    f"{niche.name.title()} Clone of a popular app",
                    f"A copy of the market leader in {niche.name} with the same features",
                ),
            ):
                key = f"cand_{_digest(title)}"
                ideas.append(CandidateIdea(key=key, title=title, text=body, niche=niche.name))
        return AgentReply(ideas[: max(2, max_ideas * 2)], _usage(0.004))


class MockGapAnalyst:
    estimated_cost_usd = 0.002

    async def enrich(self, ideas: list[CandidateIdea]) -> AgentReply[list[CandidateIdea]]:
        enriched = [
            CandidateIdea(
                key=idea.key,
                title=idea.title,
                text=idea.text,
                niche=idea.niche,
                gap_evidence_ids=idea.gap_evidence_ids or (f"card_{_digest(idea.key)}#c1",),
                round_introduced=idea.round_introduced,
            )
            for idea in ideas
        ]
        return AgentReply(enriched, _usage(0.002))


class MockSkeptic:
    estimated_cost_usd = 0.002

    async def object_to_ideas(self, ideas: list[CandidateIdea]) -> AgentReply[list[Objection]]:
        objections = []
        for idea in ideas:
            if "clone" in idea.title.lower():
                objections.append(
                    Objection(
                        objection_id=f"obj_{_digest(idea.key)}",
                        idea_key=idea.key,
                        text="An existing product already does this for the same users.",
                        evidence_ids=(f"card_{_digest(idea.key + 'dup')}#c0",),
                    )
                )
            else:
                # An objection without evidence: the critic must discard it.
                objections.append(
                    Objection(
                        objection_id=f"obj_{_digest(idea.key + 'weak')}",
                        idea_key=idea.key,
                        text="I just don't think people want this.",
                    )
                )
        return AgentReply(objections, _usage(0.002))

    async def object_to_scores(
        self, idea_text: str, scores: list[DimensionScore]
    ) -> AgentReply[list[Objection]]:
        objections = []
        for score in scores:
            if (
                score.dimension is Dimension.COMPETITION
                and score.score >= 3.0
                and score.evidence_ids
            ):
                objections.append(
                    Objection(
                        objection_id=f"obj_{_digest(idea_text + 'competition')}",
                        idea_key="",
                        text="A funded competitor targets the same users.",
                        evidence_ids=(score.evidence_ids[0],),
                        dimension=Dimension.COMPETITION,
                    )
                )
        objections.append(
            Objection(
                objection_id=f"obj_{_digest(idea_text + 'vibes')}",
                idea_key="",
                text="Students never pay for anything.",
                dimension=Dimension.DEMAND_PAIN,
            )
        )
        return AgentReply(objections, _usage(0.002))


class MockCritic:
    """Supported = cites at least one evidence id, and every cited id is known."""

    estimated_cost_usd = 0.001

    async def check(self, request: CheckRequest) -> AgentReply[CheckResponse]:
        known = {item.evidence_id for item in request.evidence}
        results = []
        for claim in request.claims:
            cited = set(claim.evidence_ids)
            supported = bool(cited) and (not known or cited <= known)
            reason = "Backed by cited evidence" if supported else "No supporting evidence"
            results.append(ClaimCheck(claim_id=claim.claim_id, supported=supported, reason=reason))
        return AgentReply(CheckResponse(results=results), _usage(0.001))


# --- M11 stand-in ---------------------------------------------------------------------

PRESETS: dict[Goal, dict[str, int]] = {
    Goal.STARTUP: {
        "demand_pain": 25,
        "competition": 20,
        "differentiation": 20,
        "feasibility": 15,
        "risk": 15,
        "learning": 5,
    },
    Goal.PORTFOLIO: {
        "demand_pain": 15,
        "competition": 15,
        "differentiation": 15,
        "feasibility": 25,
        "risk": 10,
        "learning": 20,
    },
    Goal.COURSE_PROJECT: {
        "demand_pain": 10,
        "competition": 10,
        "differentiation": 15,
        "feasibility": 35,
        "risk": 10,
        "learning": 20,
    },
}


class MockVerdictEngine:
    """MOCK of M11. The real engine (plain Python, rules from a ConfigMap) replaces it."""

    version = "m11-mock@v0"
    weights_version = "w1"
    estimated_cost_usd = 0.0

    def _decide(self, request: VerdictRequest) -> Verdict:
        weights = request.weights or Weights.model_validate(PRESETS[request.profile.goal])
        thresholds = request.thresholds or Thresholds()
        scores = {s.dimension: s for s in request.scores}
        gates = Gates()
        reasons: list[str] = []
        label: VerdictLabel | None = None
        score_value: float | None = None

        gates.evidence = GateStatus.PASS
        if request.n_sources < 3 or request.n_platforms < 2:
            gates.evidence = GateStatus.FAIL
            label = VerdictLabel.INSUFFICIENT_EVIDENCE
            reasons.append(
                f"{request.n_sources} sources on {request.n_platforms} platforms; "
                "need 3 sources on 2 platforms"
            )
        if label is None:
            gates.feasibility = GateStatus.PASS
            if request.estimated_effort_hours > request.profile.total_hours:
                gates.feasibility = GateStatus.FAIL
                label = VerdictLabel.NO_GO
                gap = request.estimated_effort_hours - request.profile.total_hours
                reasons.append(f"Needs about {gap:.0f} more hours than available")
        if label is None:
            gates.risk = GateStatus.PASS
            if request.risk_blocker:
                gates.risk = GateStatus.FAIL
                label = VerdictLabel.NO_GO
                reasons.append(f"Risk blocker: {request.risk_blocker}")
        if label is None:
            gates.duplicate = GateStatus.PASS
            differentiation = scores.get(Dimension.DIFFERENTIATION)
            if request.duplicate_product and (differentiation is None or differentiation.score < 3):
                gates.duplicate = GateStatus.FAIL
                label = VerdictLabel.NO_GO
                reasons.append(f"Duplicates {request.duplicate_product}")

        confidences = [s.confidence for s in request.scores]
        mean_conf = sum(confidences) / len(confidences) if confidences else 0.0
        confidence = round(0.7 * mean_conf + 0.3 * min(1.0, request.n_sources / 5), 4)
        weakest = min(
            (d for d in FLOORED_DIMENSIONS if d in scores),
            key=lambda d: scores[d].score,
            default=None,
        )
        if label is None:
            score_value = round(
                sum(weights.for_dimension(d) * s.score for d, s in scores.items()) / 5, 2
            )
            floor_breach = any(
                scores[d].score < thresholds.floor for d in FLOORED_DIMENSIONS if d in scores
            )
            if confidence < 0.5:
                label = VerdictLabel.INSUFFICIENT_EVIDENCE
                reasons.append("Confidence too low")
            elif score_value >= thresholds.T_go and not floor_breach:
                label = VerdictLabel.GO
            elif score_value >= thresholds.T_no:
                label = VerdictLabel.PIVOT
            else:
                label = VerdictLabel.NO_GO
        if label is VerdictLabel.PIVOT and weakest is None:
            weakest = Dimension.DEMAND_PAIN
        return Verdict(
            idea_id=request.idea_id,
            version=request.version,
            run_id=request.run_id,
            verdict=label,
            stability=Stability.STABLE,
            score=score_value,
            confidence=confidence,
            gates=gates,
            weights=weights,
            thresholds=thresholds,
            scores=list(request.scores),
            weakest_dimension=weakest,
            sensitivity=Sensitivity(runs=0, flipped=0),
            versions=VerdictVersions(
                engine=self.version, rubrics="r0", profile_weights=self.weights_version
            ),
            reasons=reasons,
        )

    async def verdict(self, request: VerdictRequest) -> AgentReply[Verdict]:
        return AgentReply(self._decide(request), Usage())

    async def whatif(self, request: EngineWhatIfRequest) -> AgentReply[Verdict]:
        base = self._decide(request.base)
        if base.verdict is request.target or base.weakest_dimension is None:
            return AgentReply(base, Usage())
        weakest = base.weakest_dimension
        raised = [
            s.model_copy(update={"score": min(5.0, s.score + 1)}) if s.dimension is weakest else s
            for s in request.base.scores
        ]
        candidate = self._decide(request.base.model_copy(update={"scores": raised}))
        change = WhatIfChange(
            change=f"Raise {weakest.value} by one point",
            new_score=candidate.score or 0.0,
            new_verdict=candidate.verdict,
        )
        return AgentReply(base.model_copy(update={"what_would_make_go": [change]}), Usage())


def mock_agent_set() -> AgentSet:
    """The default AgentSet: every agent is a mock (see the module docstring)."""
    return AgentSet(
        niche_analyst=MockNicheAnalyst(),
        ideator=MockIdeator(),
        gap_analyst=MockGapAnalyst(),
        skeptic=MockSkeptic(),
        critic=MockCritic(),
        clarifier=MockClarifier(),
        evidence=MockEvidenceRetriever(),
        scorers=default_scorers(),
        verdict_engine=MockVerdictEngine(),
        rubric_set_version="r0-mock",
    )
