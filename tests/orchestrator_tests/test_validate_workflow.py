from __future__ import annotations

import asyncio
from typing import Any

import pytest
from orch_helpers import World

from schemas import Dimension, DimensionScore, StudentProfile, TraceKind, VerdictLabel
from schemas.api import (
    AnswerRequest,
    ApprovalDecision,
    ApproveRequest,
    RunEventType,
    RunState,
    SearchResponse,
    ValidateRequest,
)
from services.orchestrator.agents import AgentError, AgentReply, Objection, TransientAgentError
from services.orchestrator.mocks import MockCompetitionScorer, MockDemandPainScorer, mock_agent_set
from services.orchestrator.runtime import ValidateStage
from services.orchestrator.workflows import apply_challenge
from services.storage.repositories import ApprovalRepository, IdeaRepository, RunRepository

pytestmark = pytest.mark.anyio

IDEA = ValidateRequest(
    title="Lab report checker",
    text="A tool that checks first-year lab reports for missing sections before submission",
)


class CountingScorer:
    """Wraps a scorer and counts calls (and concurrency)."""

    active = 0
    max_active = 0

    def __init__(self, inner: Any, delay: float = 0.0) -> None:
        self.inner = inner
        self.name = inner.name
        self.dimensions = inner.dimensions
        self.uses_profile = inner.uses_profile
        self.estimated_cost_usd = inner.estimated_cost_usd
        self.calls = 0
        self.delay = delay

    async def score(self, *args: Any) -> AgentReply[list[DimensionScore]]:
        self.calls += 1
        CountingScorer.active += 1
        CountingScorer.max_active = max(CountingScorer.max_active, CountingScorer.active)
        try:
            await asyncio.sleep(self.delay)
            reply: AgentReply[list[DimensionScore]] = await self.inner.score(*args)
            return reply
        finally:
            CountingScorer.active -= 1


def counted_agents(delay: float = 0.0) -> tuple[Any, list[CountingScorer]]:
    agents = mock_agent_set()
    wrapped = [CountingScorer(s, delay) for s in agents.scorers]
    agents.scorers = list(wrapped)  # type: ignore[arg-type]
    return agents, wrapped


async def run_validate(world: World, agents: Any = None, body: ValidateRequest = IDEA) -> Any:
    orchestrator = world.orchestrator(agents)
    created = await orchestrator.start_validate(world.user_id, world.profile, body)
    ctx = await orchestrator.wait(created.run_id)
    return orchestrator, ctx


async def test_happy_path_walks_every_stage_and_persists(world: World) -> None:
    _, ctx = await run_validate(world)
    assert ctx.state is RunState.SUCCEEDED, ctx.error
    assert ctx.stages.history == [
        ValidateStage.START,
        ValidateStage.INTAKE,
        ValidateStage.EVIDENCE,
        ValidateStage.SCORING,
        ValidateStage.FEATURES,
        ValidateStage.VERDICT,
        ValidateStage.CHALLENGE,
        ValidateStage.STABILITY,
        ValidateStage.CARD,
        ValidateStage.DONE,
    ]
    verdict = ctx.verdict
    assert verdict is not None
    assert len(verdict.scores) == 6
    assert all(s.evidence_ids for s in verdict.scores)
    assert verdict.versions.engine == "m11-mock@v0"
    assert ctx.events[-1].type is RunEventType.RESULT

    async with world.sessions() as session:
        ideas = await IdeaRepository(session).list_for_user(world.user_id)
        run = await RunRepository(session).get(ctx.run_id)
    assert [i.id for i in ideas] == [verdict.idea_id]
    assert run is not None
    assert (run.state, run.idea_id) == ("succeeded", verdict.idea_id)
    assert run.cost_usd == pytest.approx(ctx.budget.spent_usd)


async def test_four_scorers_run_in_parallel(world: World) -> None:
    CountingScorer.max_active = 0
    agents, wrapped = counted_agents(delay=0.05)
    _, ctx = await run_validate(world, agents)
    assert ctx.state is RunState.SUCCEEDED
    assert CountingScorer.max_active == 4
    assert [s.calls for s in wrapped] == [1, 1, 1, 1]


async def test_transient_failures_are_retried(world: World) -> None:
    agents = mock_agent_set()
    inner = agents.scorers[0]
    attempts = {"n": 0}

    class Flaky:
        name, dimensions, uses_profile = inner.name, inner.dimensions, inner.uses_profile
        estimated_cost_usd = inner.estimated_cost_usd

        async def score(self, *args: Any) -> AgentReply[list[DimensionScore]]:
            attempts["n"] += 1
            if attempts["n"] < 3:
                raise TransientAgentError("503 from scorer")
            reply: AgentReply[list[DimensionScore]] = await inner.score(*args)
            return reply

    agents.scorers[0] = Flaky()  # type: ignore[assignment]
    _, ctx = await run_validate(world, agents)
    assert ctx.state is RunState.SUCCEEDED
    assert attempts["n"] == 3
    traces = [t for t in ctx.traces if t.agent == inner.name]
    assert [t.retries for t in traces] == [0, 1, 2]
    assert traces[0].error and "503" in traces[0].error
    assert traces[-1].error is None
    demand = next(s for s in ctx.verdict.scores if s.dimension is Dimension.DEMAND_PAIN)
    assert not demand.abstained


async def test_timeouts_exhaust_retries_and_the_scorer_abstains(world: World) -> None:
    agents = mock_agent_set()
    inner = agents.scorers[3]  # risk

    class Slow:
        name, dimensions, uses_profile = inner.name, inner.dimensions, inner.uses_profile
        estimated_cost_usd = inner.estimated_cost_usd
        calls = 0

        async def score(self, *args: Any) -> AgentReply[list[DimensionScore]]:
            Slow.calls += 1
            await asyncio.sleep(5)
            raise AssertionError("unreachable")

    agents.scorers[3] = Slow()  # type: ignore[assignment]
    _, ctx = await run_validate(world, agents)
    assert ctx.state is RunState.SUCCEEDED
    assert Slow.calls == 3
    risk = next(s for s in ctx.verdict.scores if s.dimension is Dimension.RISK)
    assert risk.abstained and risk.confidence == 0
    timeouts = [t for t in ctx.traces if t.agent == inner.name and t.error]
    assert len(timeouts) == 3 and all("timeout" in t.error for t in timeouts)
    assert any(e.type is RunEventType.ERROR and e.data.get("recovered") for e in ctx.events)


async def test_permanent_agent_failure_fails_the_run(world: World) -> None:
    agents = mock_agent_set()

    class BrokenSearch:
        estimated_cost_usd = 0.001
        deep_search_cost_usd = 0.06

        async def search(self, request: Any) -> AgentReply[SearchResponse]:
            raise AgentError("index missing")

        async def deep_search(self, request: Any) -> AgentReply[SearchResponse]:
            raise AgentError("index missing")

    agents.evidence = BrokenSearch()
    _, ctx = await run_validate(world, agents)
    assert ctx.state is RunState.FAILED
    assert "index missing" in ctx.error
    assert ctx.events[-1].type is RunEventType.ERROR


async def test_clarifying_question_pauses_and_answer_resumes(world: World) -> None:
    orchestrator = world.orchestrator()
    short = ValidateRequest(title="Notes app", text="Notes for students")
    created = await orchestrator.start_validate(world.user_id, world.profile, short)
    ctx = await orchestrator.wait(created.run_id)
    assert ctx.state is RunState.WAITING_FOR_ANSWER
    question = ctx.pending_question
    assert question is not None
    assert any(e.type is RunEventType.QUESTION for e in ctx.events)

    await orchestrator.answer(
        world.user_id,
        ctx.run_id,
        AnswerRequest(
            question_id=question.question_id, answer="Engineering students who lose notes"
        ),
    )
    ctx = await orchestrator.wait(ctx.run_id)
    assert ctx.state is RunState.SUCCEEDED
    assert ctx.pending_question is None
    clarifier_calls = [t for t in ctx.traces if t.agent == "clarifier" and not t.error]
    assert len(clarifier_calls) == 1, "completed stages are not repeated on resume"
    async with world.sessions() as session:
        versions = await IdeaRepository(session).list_versions(ctx.verdict.idea_id)
    assert "Engineering students" in versions[-1].text


async def test_over_budget_deep_search_waits_for_approval_then_resumes(world: World) -> None:
    orchestrator = world.orchestrator()
    thin = ValidateRequest(title="Obscure", text="An obscure tool for medieval manuscript scholars")
    created = await orchestrator.start_validate(world.user_id, world.profile, thin)
    ctx = await orchestrator.wait(created.run_id)
    assert ctx.state is RunState.WAITING_FOR_APPROVAL
    approval = ctx.pending_approval
    assert approval is not None
    assert approval.estimated_cost_usd == pytest.approx(0.06)
    assert approval.budget_remaining_usd < approval.estimated_cost_usd
    spent_before = ctx.budget.spent_usd

    await orchestrator.approve(
        world.user_id,
        ctx.run_id,
        ApproveRequest(approval_id=approval.approval_id, decision=ApprovalDecision.APPROVE),
    )
    ctx = await orchestrator.wait(ctx.run_id)
    assert ctx.state is RunState.SUCCEEDED, ctx.error
    assert ValidateStage.DEEP_SEARCH in ctx.stages.history
    assert ctx.budget.spent_usd > spent_before + 0.05
    assert ctx.budget.spent_usd > ctx.budget.limit_usd, "approved spend may exceed the base budget"
    async with world.sessions() as session:
        decision = await ApprovalRepository(session).get_decision(approval.approval_id)
    assert decision == "approve"


async def test_declined_deep_search_is_skipped_and_engine_abstains(world: World) -> None:
    orchestrator = world.orchestrator()
    thin = ValidateRequest(title="Obscure", text="An obscure tool for medieval manuscript scholars")
    created = await orchestrator.start_validate(world.user_id, world.profile, thin)
    ctx = await orchestrator.wait(created.run_id)
    await orchestrator.approve(
        world.user_id,
        ctx.run_id,
        ApproveRequest(
            approval_id=ctx.pending_approval.approval_id, decision=ApprovalDecision.DECLINE
        ),
    )
    ctx = await orchestrator.wait(ctx.run_id)
    assert ctx.state is RunState.SUCCEEDED
    assert ctx.verdict.verdict is VerdictLabel.INSUFFICIENT_EVIDENCE
    assert ctx.budget.spent_usd <= ctx.budget.limit_usd
    assert any(t.input == "deep_search_skipped" for t in ctx.traces)


async def test_budget_matches_the_sum_of_traced_costs(world: World) -> None:
    _, ctx = await run_validate(world)
    traced = sum(t.cost_usd for t in ctx.traces)
    assert ctx.budget.spent_usd == pytest.approx(traced)
    assert ctx.budget.spent_usd <= ctx.budget.limit_usd
    costs = [e.cost_usd for e in ctx.events]
    assert costs == sorted(costs), "cost on events only grows"


async def test_unchanged_inputs_hit_the_verdict_cache(world: World) -> None:
    agents, wrapped = counted_agents()
    orchestrator = world.orchestrator(agents)
    first = await orchestrator.start_validate(world.user_id, world.profile, IDEA)
    ctx1 = await orchestrator.wait(first.run_id)
    again = IDEA.model_copy(update={"idea_id": ctx1.verdict.idea_id})
    second = await orchestrator.start_validate(world.user_id, world.profile, again)
    ctx2 = await orchestrator.wait(second.run_id)
    assert ctx2.state is RunState.SUCCEEDED
    assert ctx2.cache_hit and ctx2.status().cache_hit
    assert [s.calls for s in wrapped] == [1, 1, 1, 1]
    assert ctx2.verdict.run_id == ctx2.run_id
    assert ValidateStage.SCORING not in ctx2.stages.history


async def test_profile_change_reruns_only_affected_stages(world: World) -> None:
    agents, wrapped = counted_agents()
    orchestrator = world.orchestrator(agents)
    first = await orchestrator.start_validate(world.user_id, world.profile, IDEA)
    ctx1 = await orchestrator.wait(first.run_id)

    profile: StudentProfile = await world.set_profile(hours_per_week=30)
    again = IDEA.model_copy(update={"idea_id": ctx1.verdict.idea_id})
    second = await orchestrator.start_validate(world.user_id, profile, again)
    ctx2 = await orchestrator.wait(second.run_id)

    assert ctx2.state is RunState.SUCCEEDED
    assert not ctx2.cache_hit
    calls = {s.name: s.calls for s in wrapped}
    assert calls == {
        "demand_pain_scorer": 1,
        "competition_differentiation_scorer": 1,
        "feasibility_scorer": 2,  # the only scorer that reads the profile
        "risk_scorer": 1,
    }
    reused = [t.output for t in ctx2.traces if t.input == "reused_unchanged"]
    assert {r["stage"] for r in reused} >= {
        "evidence",
        "score:demand_pain_scorer",
        "score:competition_differentiation_scorer",
        "score:risk_scorer",
    }
    assert not any(t.agent == "kb_search" for t in ctx2.traces)


async def test_traces_cover_decisions_and_calls(world: World) -> None:
    _, ctx = await run_validate(world)
    steps = [t.step_id for t in ctx.traces]
    assert steps == sorted(steps) and len(set(steps)) == len(steps)
    assert all(t.run_id == ctx.run_id for t in ctx.traces)
    assert all(t.parent_step is None or t.parent_step < t.step_id for t in ctx.traces)
    kinds = {t.kind for t in ctx.traces}
    assert kinds == {TraceKind.DECISION, TraceKind.LLM_CALL, TraceKind.TOOL_CALL}
    decisions = {t.input for t in ctx.traces if t.kind is TraceKind.DECISION}
    assert {
        "run_created",
        "enter_stage:scoring",
        "enter_stage:verdict",
        "run_succeeded",
    } <= decisions
    tool_calls = {t.tool for t in ctx.traces if t.kind is TraceKind.TOOL_CALL}
    assert {"search_kb", "m11_verdict"} <= tool_calls


async def test_challenge_lowers_only_objected_scores(world: World) -> None:
    _, ctx = await run_validate(world)
    accepted = [t for t in ctx.traces if t.input == "objection_accepted"]
    discarded = [t for t in ctx.traces if t.input == "objection_discarded"]
    assert len(accepted) == 1 and accepted[0].output["dimension"] == "competition"
    assert len(discarded) == 1
    competition = next(s for s in ctx.verdict.scores if s.dimension is Dimension.COMPETITION)
    assert competition.score == pytest.approx(3.0)  # 3.5 - 0.5


def test_apply_challenge_caps_penalty_at_one_point() -> None:
    import anyio

    async def score() -> DimensionScore:
        reply = await MockDemandPainScorer().score(
            "idea",
            None,
            SearchResponse(hits=[]),
            {"n_sources": 4},  # type: ignore[arg-type]
        )
        return reply.value[0]

    base = DimensionScore(
        dimension=Dimension.COMPETITION,
        score=3.5,
        confidence=0.8,
        evidence_ids=["card_a#c0"],
        rubric_version="competition@v0",
        model="m",
    )
    objections = [
        Objection(
            objection_id=f"o{i}",
            idea_key="",
            text="x",
            evidence_ids=("card_a#c0",),
            dimension=Dimension.COMPETITION,
        )
        for i in range(3)
    ]
    (adjusted,) = apply_challenge([base], objections)
    assert adjusted.score == pytest.approx(2.5)
    assert adjusted.confidence == pytest.approx(0.5)
    assert anyio.run(score).abstained, "scorers abstain without evidence"
    assert MockCompetitionScorer.dimensions == (Dimension.COMPETITION, Dimension.DIFFERENTIATION)
