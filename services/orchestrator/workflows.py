"""Discover and Validate workflows (Description Sections 3.1 and 3.2).

Both are written as a straight sequence of stages over a ``RunContext``. Each
stage stores its result in ``ctx.completed``; when a paused run resumes, the
workflow runs again from the top and completed stages return instantly, so the
run continues exactly where it stopped.

Selective reruns across runs use ``StageMemo``: a stage's result is keyed by a
fingerprint of exactly the inputs it reads. Changing the profile, for example,
reruns only the profile-dependent scorer and the verdict; evidence and the other
scorers are reused.

The orchestrator never decides a verdict: it collects scores and features and
asks the ``VerdictEngine`` (M11).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

from schemas.api import (
    CheckRequest,
    Claim,
    ClarifyingQuestion,
    EngineWhatIfRequest,
    RankedIdea,
    RunEventType,
    SearchRequest,
    SearchResponse,
    VerdictRequest,
)
from schemas.common import Dimension
from schemas.profile import StudentProfile
from schemas.scoring import DimensionScore
from schemas.trace import TraceKind
from schemas.verdict import Verdict, VerdictLabel
from services.common.evidence import relevant_hits
from services.orchestrator.agents import AgentSet, CandidateIdea, Objection, Scorer
from services.orchestrator.runtime import (
    DISCOVER_TRANSITIONS,
    VALIDATE_TRANSITIONS,
    ApprovalDeclinedError,
    DiscoverStage,
    RunContext,
    RunPausedError,
    StageFailedError,
    StageMachine,
    StageRunner,
    ValidateStage,
)
from services.verdict.engine import load_config as load_verdict_config

MAX_DEBATE_ROUNDS = 3
# Challenge arithmetic comes from the M11 rules (config/verdict.yaml, a ConfigMap).
_CHALLENGE = load_verdict_config().challenge
CHALLENGE_PENALTY = _CHALLENGE.penalty_per_objection
CHALLENGE_MAX_PENALTY = _CHALLENGE.max_penalty
CHALLENGE_CONFIDENCE_PENALTY = _CHALLENGE.confidence_penalty
Features = dict[str, float | int | bool | str]


def fingerprint(*parts: Any) -> str:
    canonical = json.dumps(parts, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()[:24]


class StageMemo:
    """Process-wide memo of stage results keyed by input fingerprint."""

    def __init__(self, max_entries: int = 5000) -> None:
        self._data: dict[str, Any] = {}
        self._max = max_entries

    def get(self, key: str) -> Any | None:
        return self._data.get(key)

    def put(self, key: str, value: Any) -> None:
        if len(self._data) >= self._max:
            self._data.pop(next(iter(self._data)))
        self._data[key] = value


@dataclass(frozen=True)
class VersionRef:
    idea_id: str
    version: int
    version_id: int


class ResultSink(Protocol):
    """Persistence and cache, provided by the service (M2). Keeps workflows pure."""

    async def ensure_version(
        self, user_id: str, idea_id: str | None, title: str, text: str, source: str
    ) -> VersionRef: ...

    async def cached_verdict(self, user_id: str, ref: VersionRef) -> Verdict | None: ...

    async def save_verdict(self, user_id: str, ref: VersionRef, verdict: Verdict) -> None: ...


@dataclass(frozen=True)
class ValidateInput:
    title: str
    text: str
    profile: StudentProfile
    idea_id: str | None = None
    source: str = "own"
    clarify: bool = True


async def _once[T](ctx: RunContext, key: str, produce: Callable[[], Awaitable[T]]) -> T:
    """Run a stage at most once per run (resume skips completed stages)."""
    if key in ctx.completed:
        value: T = ctx.completed[key]
        return value
    value = await produce()
    ctx.completed[key] = value
    return value


def evidence_features(evidence: SearchResponse) -> Features:
    hits = relevant_hits(evidence)  # M6 always returns top_k; only relevant hits count
    cards = {hit.evidence.card_id for hit in hits}
    platforms = {hit.evidence.source for hit in hits}
    return {"n_sources": len(cards), "n_platforms": len(platforms)}


def merge_evidence(a: SearchResponse, b: SearchResponse) -> SearchResponse:
    seen = {hit.evidence.evidence_id for hit in a.hits}
    extra = [hit for hit in b.hits if hit.evidence.evidence_id not in seen]
    return SearchResponse(hits=[*a.hits, *extra])


def apply_challenge(
    scores: list[DimensionScore], accepted: list[Objection]
) -> list[DimensionScore]:
    """Description 5.3: each accepted objection lowers the matching score by 0.5
    (at most 1.0 in total) and its confidence by 0.1. Plain arithmetic on the
    inputs; the verdict is still decided by M11."""
    per_dimension: dict[Dimension, int] = {}
    for objection in accepted:
        if objection.dimension is not None:
            per_dimension[objection.dimension] = per_dimension.get(objection.dimension, 0) + 1
    adjusted = []
    for score in scores:
        count = per_dimension.get(score.dimension, 0)
        if count == 0 or score.abstained:
            adjusted.append(score)
            continue
        penalty = min(CHALLENGE_PENALTY * count, CHALLENGE_MAX_PENALTY)
        adjusted.append(
            score.model_copy(
                update={
                    "score": max(0.0, score.score - penalty),
                    "confidence": max(0.0, score.confidence - CHALLENGE_CONFIDENCE_PENALTY * count),
                }
            )
        )
    return adjusted


class ValidatePipeline:
    def __init__(self, agents: AgentSet, memo: StageMemo, sink: ResultSink) -> None:
        self.agents = agents
        self.memo = memo
        self.sink = sink

    async def run(
        self,
        ctx: RunContext,
        runner: StageRunner,
        data: ValidateInput,
        *,
        prefix: str = "",
        machine: StageMachine | None = None,
    ) -> Verdict:
        stages = machine or StageMachine(VALIDATE_TRANSITIONS, ValidateStage.START)

        def enter(stage: ValidateStage, **details: Any) -> int:
            stages.enter(stage)
            ctx.emit(RunEventType.AGENT_STARTED, agent="orchestrator", stage=prefix + stage)
            return ctx.decision(f"enter_stage:{prefix}{stage}", **details)

        a = self.agents

        # 1. Intake: clarify only when the answer changes the result.
        parent = enter(ValidateStage.INTAKE)
        text = data.text
        if data.clarify:
            questions = await _once(
                ctx,
                f"{prefix}clarify",
                lambda: runner.call(
                    "intake",
                    "clarifier",
                    lambda: a.clarifier.questions(data.text, data.profile),
                    estimated_cost_usd=a.clarifier.estimated_cost_usd,
                    parent=parent,
                ),
            )
            for question in questions:
                answer = ctx.answers.get(question.question_id)
                if answer is None:
                    ctx.pending_question = ClarifyingQuestion(
                        question_id=question.question_id,
                        text=question.text,
                        dimension=question.dimension,
                    )
                    ctx.decision("question_asked", parent, question_id=question.question_id)
                    ctx.emit(
                        RunEventType.QUESTION,
                        question_id=question.question_id,
                        text=question.text,
                    )
                    raise RunPausedError(question.question_id)
                text = f"{text}\nClarification: {answer}"
        ref = await _once(
            ctx,
            f"{prefix}version",
            lambda: self.sink.ensure_version(
                ctx.user_id, data.idea_id, data.title, text, data.source
            ),
        )

        # Cache: nothing that affects the verdict changed since a previous run.
        cached = await self.sink.cached_verdict(ctx.user_id, ref)
        if cached is not None:
            ctx.cache_hit = True
            verdict = cached.model_copy(update={"run_id": ctx.run_id})
            ctx.decision("verdict_cache_hit", parent, idea_id=ref.idea_id, version=ref.version)
            enter(ValidateStage.VERDICT, cache_hit=True)
            enter(ValidateStage.CARD)
            enter(ValidateStage.DONE)
            return verdict

        # 2. Evidence (M6), plus an on-demand deep search when it is thin.
        parent = enter(ValidateStage.EVIDENCE)
        query = SearchRequest(query=text[:1000], top_k=10)
        evidence_key = f"evidence:{fingerprint(query.model_dump(mode='json'))}"
        evidence = await self._memo_call(
            ctx,
            prefix + "evidence",
            evidence_key,
            parent,
            lambda: runner.call(
                "evidence",
                "kb_search",
                lambda: a.evidence.search(query),
                estimated_cost_usd=a.evidence.estimated_cost_usd,
                kind=TraceKind.TOOL_CALL,
                tool="search_kb",
                parent=parent,
                trace_input=query.query[:200],
            ),
        )
        features = evidence_features(evidence)
        if int(features["n_sources"]) < 3 or int(features["n_platforms"]) < 2:
            parent = enter(ValidateStage.DEEP_SEARCH, **features)
            deep_key = f"deep:{evidence_key}"
            try:
                extra = await self._memo_call(
                    ctx,
                    prefix + "deep_search",
                    deep_key,
                    parent,
                    lambda: runner.call(
                        "deep_search",
                        "scouts",
                        lambda: a.evidence.deep_search(query),
                        estimated_cost_usd=a.evidence.deep_search_cost_usd,
                        kind=TraceKind.TOOL_CALL,
                        tool="deep_search",
                        parent=parent,
                    ),
                )
                evidence = merge_evidence(evidence, extra)
                features = evidence_features(evidence)
            except ApprovalDeclinedError:
                ctx.pending_approval = None
                ctx.decision("deep_search_skipped", parent, reason="declined by user")

        # 3. Four scorers in parallel, each with its own retry and timeout.
        parent = enter(ValidateStage.SCORING, scorers=[s.name for s in a.scorers])
        scores = await self._score_all(
            ctx, runner, text, data.profile, evidence, features, prefix, parent
        )

        # 4. Features computed in code plus those reported by scorers.
        enter(ValidateStage.FEATURES)
        for score in scores:
            for key, value in score.features.items():
                if key not in features:
                    features[key] = value
        request = VerdictRequest(
            idea_id=ref.idea_id,
            version=ref.version,
            run_id=ctx.run_id,
            profile=data.profile,
            scores=scores,
            n_sources=int(features["n_sources"]),
            n_platforms=int(features["n_platforms"]),
            estimated_effort_hours=float(features.get("estimated_effort_hours", 0.0)),
            risk_blocker=_optional_str(features.get("risk_blocker")),
            duplicate_product=_optional_str(features.get("duplicate_product")),
        )

        # 5. Verdict from M11 (never from a model or from this orchestrator).
        parent = enter(ValidateStage.VERDICT)
        verdict = await _once(
            ctx,
            f"{prefix}verdict",
            lambda: runner.call(
                "verdict",
                "verdict_engine",
                lambda: a.verdict_engine.verdict(request),
                estimated_cost_usd=a.verdict_engine.estimated_cost_usd,
                kind=TraceKind.TOOL_CALL,
                tool="m11_verdict",
                parent=parent,
                trace_input=request.model_dump(mode="json"),
                record_output=True,
            ),
        )

        # 6. Challenge: Skeptic objects, Critic keeps only evidence-backed objections.
        if verdict.verdict is not VerdictLabel.INSUFFICIENT_EVIDENCE:
            parent = enter(ValidateStage.CHALLENGE)
            verdict = await self._challenge(
                ctx, runner, text, request, evidence, verdict, parent, prefix
            )

            # 7. Stability: M11's sensitivity check (a GO can be BORDERLINE) and
            #    what would make it GO.
            parent = enter(ValidateStage.STABILITY)
            final_request = request.model_copy(update={"scores": verdict.scores})
            whatif_request = EngineWhatIfRequest(base=final_request)
            verdict = await _once(
                ctx,
                f"{prefix}stability",
                lambda: runner.call(
                    "stability",
                    "verdict_engine",
                    lambda: a.verdict_engine.whatif(whatif_request),
                    estimated_cost_usd=a.verdict_engine.estimated_cost_usd,
                    kind=TraceKind.TOOL_CALL,
                    tool="m11_whatif",
                    parent=parent,
                    trace_input=whatif_request.model_dump(mode="json"),
                    record_output=True,
                ),
            )

        # 8. Card: store, cache and report.
        enter(ValidateStage.CARD, verdict=verdict.verdict.value)
        await _once(ctx, f"{prefix}card", lambda: self.sink.save_verdict(ctx.user_id, ref, verdict))
        enter(ValidateStage.DONE)
        return verdict

    async def _memo_call[T](
        self,
        ctx: RunContext,
        stage_key: str,
        memo_key: str,
        parent: int,
        produce: Callable[[], Awaitable[T]],
    ) -> T:
        async def cached_or_run() -> T:
            hit = self.memo.get(memo_key)
            if hit is not None:
                ctx.decision("reused_unchanged", parent, stage=stage_key)
                ctx.emit(
                    RunEventType.AGENT_FINISHED, agent="orchestrator", stage=stage_key, reused=True
                )
                value: T = hit
                return value
            value = await produce()
            self.memo.put(memo_key, value)
            return value

        return await _once(ctx, stage_key, cached_or_run)

    async def _score_all(
        self,
        ctx: RunContext,
        runner: StageRunner,
        text: str,
        profile: StudentProfile,
        evidence: SearchResponse,
        features: Features,
        prefix: str,
        parent: int,
    ) -> list[DimensionScore]:
        rubric = self.agents.rubric_set_version
        evidence_fp = fingerprint(evidence.model_dump(mode="json"))

        async def one(scorer: Scorer) -> list[DimensionScore]:
            profile_part = profile.model_dump(mode="json") if scorer.uses_profile else None
            key = f"score:{fingerprint(scorer.name, rubric, text, evidence_fp, profile_part)}"
            try:
                return await self._memo_call(
                    ctx,
                    f"{prefix}score:{scorer.name}",
                    key,
                    parent,
                    lambda: runner.call(
                        "scoring",
                        scorer.name,
                        lambda: scorer.score(text, profile, evidence, dict(features)),
                        estimated_cost_usd=scorer.estimated_cost_usd,
                        parent=parent,
                    ),
                )
            except StageFailedError as exc:
                # One failed scorer does not sink the run: it abstains, and M11
                # sees the lower confidence.
                ctx.decision("scorer_abstained", parent, scorer=scorer.name, error=str(exc))
                ctx.emit(RunEventType.ERROR, agent=scorer.name, message=str(exc), recovered=True)
                return [
                    DimensionScore(
                        dimension=d,
                        score=0,
                        confidence=0,
                        abstained=True,
                        reason=f"Scorer failed: {exc}",
                        # No rubric was applied; v0 marks "none" in the shared pattern.
                        rubric_version=f"{d.value}@v0",
                        model="none",
                    )
                    for d in scorer.dimensions
                ]

        results = await asyncio.gather(
            *(one(s) for s in self.agents.scorers), return_exceptions=True
        )
        for result in results:
            if isinstance(result, BaseException):
                raise result
        return [score for result in results if isinstance(result, list) for score in result]

    async def _challenge(
        self,
        ctx: RunContext,
        runner: StageRunner,
        text: str,
        request: VerdictRequest,
        evidence: SearchResponse,
        verdict: Verdict,
        parent: int,
        prefix: str,
    ) -> Verdict:
        a = self.agents
        objections = await _once(
            ctx,
            f"{prefix}challenge:skeptic",
            lambda: runner.call(
                "challenge",
                "skeptic",
                lambda: a.skeptic.object_to_scores(text, verdict.scores),
                estimated_cost_usd=a.skeptic.estimated_cost_usd,
                parent=parent,
            ),
        )
        if not objections:
            return verdict
        check = await _once(
            ctx,
            f"{prefix}challenge:critic",
            lambda: runner.call(
                "challenge",
                "critic",
                lambda: a.critic.check(
                    CheckRequest(
                        claims=[
                            Claim(
                                claim_id=o.objection_id,
                                text=o.text,
                                evidence_ids=list(o.evidence_ids),
                            )
                            for o in objections
                        ],
                        evidence=[hit.evidence for hit in evidence.hits],
                    )
                ),
                estimated_cost_usd=a.critic.estimated_cost_usd,
                parent=parent,
            ),
        )
        supported = {r.claim_id for r in check.results if r.supported}
        accepted = [o for o in objections if o.objection_id in supported]
        for o in objections:
            ctx.decision(
                "objection_accepted" if o in accepted else "objection_discarded",
                parent,
                objection_id=o.objection_id,
                dimension=o.dimension.value if o.dimension else None,
            )
        if not accepted:
            return verdict
        adjusted = apply_challenge(verdict.scores, accepted)
        challenged = request.model_copy(update={"scores": adjusted})
        return await _once(
            ctx,
            f"{prefix}challenge:verdict",
            lambda: runner.call(
                "challenge",
                "verdict_engine",
                lambda: a.verdict_engine.verdict(challenged),
                estimated_cost_usd=a.verdict_engine.estimated_cost_usd,
                kind=TraceKind.TOOL_CALL,
                tool="m11_verdict",
                parent=parent,
                trace_input=challenged.model_dump(mode="json"),
                record_output=True,
            ),
        )


def _optional_str(value: object) -> str | None:
    return str(value) if value else None


VERDICT_RANK = {
    VerdictLabel.GO: 0,
    VerdictLabel.PIVOT: 1,
    VerdictLabel.INSUFFICIENT_EVIDENCE: 2,
    VerdictLabel.NO_GO: 3,
}


class DiscoverWorkflow:
    def __init__(self, agents: AgentSet, validate: ValidatePipeline) -> None:
        self.agents = agents
        self.validate = validate

    async def run(
        self,
        ctx: RunContext,
        runner: StageRunner,
        profile: StudentProfile,
        niche: str | None,
        max_ideas: int,
    ) -> list[RankedIdea]:
        a = self.agents
        # Every (re)start replays the stage sequence from the top; completed agent
        # calls return their stored result, so the machine sees the same path.
        ctx.stages = StageMachine(DISCOVER_TRANSITIONS, DiscoverStage.START)

        runner.enter(DiscoverStage.REQUEST, niche=niche, max_ideas=max_ideas)
        parent = runner.enter(DiscoverStage.NICHES)
        niches = await _once(
            ctx,
            "niches",
            lambda: runner.call(
                "niches",
                "niche_analyst",
                lambda: a.niche_analyst.select_niches(profile, niche),
                estimated_cost_usd=a.niche_analyst.estimated_cost_usd,
                parent=parent,
            ),
        )

        survivors: list[CandidateIdea] = []
        rounds_run = 0
        for round_no in range(1, MAX_DEBATE_ROUNDS + 1):
            rounds_run = round_no
            survivors, defeated = await self._debate_round(
                ctx, runner, profile, niches, survivors, round_no, max_ideas
            )
            if not defeated or not survivors:
                ctx.decision("debate_converged", round=round_no, survivors=len(survivors))
                break
        else:
            ctx.decision("debate_round_limit", rounds=MAX_DEBATE_ROUNDS, survivors=len(survivors))

        parent = runner.enter(DiscoverStage.FINAL_CRITIC, rounds=rounds_run)
        survivors = await self._final_critic(ctx, runner, survivors, parent)

        ranked: list[tuple[CandidateIdea, Verdict]] = []
        if survivors:
            runner.enter(DiscoverStage.VALIDATE, ideas=len(survivors))
            for idea in survivors[:max_ideas]:
                verdict = await self.validate.run(
                    ctx,
                    runner,
                    ValidateInput(
                        title=idea.title,
                        text=idea.text,
                        profile=profile,
                        source="generated",
                        clarify=False,
                    ),
                    prefix=f"idea:{idea.key}:",
                )
                ranked.append((idea, verdict))

        runner.enter(DiscoverStage.RESULT)
        ranked.sort(key=lambda pair: (VERDICT_RANK[pair[1].verdict], -(pair[1].score or 0.0)))
        results = [
            RankedIdea(
                idea_id=verdict.idea_id,
                title=idea.title,
                verdict=verdict.verdict,
                score=verdict.score,
                short_reason=_short_reason(verdict),
                gap_evidence_ids=[e for e in idea.gap_evidence_ids if "#c" in e],
            )
            for idea, verdict in ranked
        ]
        runner.enter(DiscoverStage.DONE)
        return results

    async def _debate_round(
        self,
        ctx: RunContext,
        runner: StageRunner,
        profile: StudentProfile,
        niches: list[Any],
        survivors: list[CandidateIdea],
        round_no: int,
        max_ideas: int,
    ) -> tuple[list[CandidateIdea], list[str]]:
        a = self.agents
        stage = f"debate{round_no}"
        parent = runner.enter(DiscoverStage.IDEATOR, round=round_no)
        proposed = await _once(
            ctx,
            f"{stage}:ideator",
            lambda: runner.call(
                stage,
                "ideator",
                lambda: a.ideator.propose(profile, niches, survivors, round_no, max_ideas),
                estimated_cost_usd=a.ideator.estimated_cost_usd,
                parent=parent,
            ),
        )
        parent = runner.enter(DiscoverStage.GAP_ANALYST, round=round_no)
        ideas = await _once(
            ctx,
            f"{stage}:gap_analyst",
            lambda: runner.call(
                stage,
                "gap_analyst",
                lambda: a.gap_analyst.enrich(proposed),
                estimated_cost_usd=a.gap_analyst.estimated_cost_usd,
                parent=parent,
            ),
        )
        parent = runner.enter(DiscoverStage.SKEPTIC, round=round_no)
        objections = await _once(
            ctx,
            f"{stage}:skeptic",
            lambda: runner.call(
                stage,
                "skeptic",
                lambda: a.skeptic.object_to_ideas(ideas),
                estimated_cost_usd=a.skeptic.estimated_cost_usd,
                parent=parent,
            ),
        )
        parent = runner.enter(DiscoverStage.DEBATE_CRITIC, round=round_no)
        supported: set[str] = set()
        if objections:
            check = await _once(
                ctx,
                f"{stage}:critic",
                lambda: runner.call(
                    stage,
                    "critic",
                    lambda: a.critic.check(
                        CheckRequest(
                            claims=[
                                Claim(
                                    claim_id=o.objection_id,
                                    text=o.text,
                                    evidence_ids=list(o.evidence_ids),
                                )
                                for o in objections
                            ],
                            evidence=[],
                        )
                    ),
                    estimated_cost_usd=a.critic.estimated_cost_usd,
                    parent=parent,
                ),
            )
            supported = {r.claim_id for r in check.results if r.supported}
        defeated = sorted({o.idea_key for o in objections if o.objection_id in supported})
        for key in defeated:
            ctx.decision(
                "idea_dropped",
                parent,
                idea=key,
                round=round_no,
                reason="defeated by an evidence-backed objection",
            )
        kept = [idea for idea in ideas if idea.key not in defeated]
        return kept, defeated

    async def _final_critic(
        self, ctx: RunContext, runner: StageRunner, ideas: list[CandidateIdea], parent: int
    ) -> list[CandidateIdea]:
        if not ideas:
            return []
        a = self.agents
        check = await _once(
            ctx,
            "final_critic",
            lambda: runner.call(
                "final_critic",
                "critic",
                lambda: a.critic.check(
                    CheckRequest(
                        claims=[
                            Claim(
                                claim_id=i.key,
                                text=f"{i.title} addresses an evidenced gap: {i.text}"[:2000],
                                evidence_ids=[e for e in i.gap_evidence_ids if "#c" in e],
                            )
                            for i in ideas
                        ],
                        evidence=[],
                    )
                ),
                estimated_cost_usd=a.critic.estimated_cost_usd,
                parent=parent,
            ),
        )
        supported = {r.claim_id for r in check.results if r.supported}
        for idea in ideas:
            if idea.key not in supported:
                ctx.decision(
                    "idea_dropped", parent, idea=idea.key, reason="gap claim not backed by evidence"
                )
        return [i for i in ideas if i.key in supported]


def _short_reason(verdict: Verdict) -> str:
    if verdict.reasons:
        return verdict.reasons[0]
    if verdict.verdict is VerdictLabel.PIVOT and verdict.weakest_dimension:
        return f"Weakest dimension: {verdict.weakest_dimension.value}"
    if verdict.score is not None:
        return f"Score {verdict.score:.1f}"
    return ""
