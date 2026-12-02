from __future__ import annotations

from typing import Any

import pytest
from orch_helpers import World

from schemas.api import DiscoverRequest, RunEventType, RunKind, RunState
from services.orchestrator.agents import AgentReply, CandidateIdea, Objection
from services.orchestrator.mocks import mock_agent_set
from services.orchestrator.runtime import (
    DISCOVER_TRANSITIONS,
    Budget,
    DiscoverStage,
    InvalidTransitionError,
    RunContext,
    StageMachine,
)
from services.orchestrator.workflows import MAX_DEBATE_ROUNDS

pytestmark = pytest.mark.anyio


async def run_discover(world: World, agents: Any = None, **body: Any) -> Any:
    orchestrator = world.orchestrator(agents)
    created = await orchestrator.start_discover(
        world.user_id, world.profile, DiscoverRequest(**body)
    )
    assert created.kind is RunKind.DISCOVER
    return await orchestrator.wait(created.run_id)


async def test_discover_drops_defeated_ideas_and_validates_survivors(world: World) -> None:
    ctx = await run_discover(world, niche="education", max_ideas=3)
    assert ctx.state is RunState.SUCCEEDED, ctx.error
    titles = [idea.title for idea in ctx.ideas]
    assert titles and not any("Clone" in t for t in titles)
    dropped = [t for t in ctx.traces if t.input == "idea_dropped"]
    assert len(dropped) == 1 and dropped[0].output["round"] == 1
    # Each survivor went through Validate and has a verdict from M11 (mock).
    assert all(idea.verdict and idea.idea_id.startswith("idea_") for idea in ctx.ideas)
    history = ctx.stages.history
    assert history[:4] == ["start", "request", "niches", "ideator"]
    assert history[-4:] == ["final_critic", "validate", "result", "done"]
    assert history.count("ideator") == 2, "round 2 found nothing new to defeat, so it stopped"


async def test_debate_never_exceeds_three_rounds(world: World) -> None:
    agents = mock_agent_set()

    class EndlessIdeator:
        estimated_cost_usd = 0.001

        async def propose(
            self,
            profile: Any,
            niches: Any,
            survivors: list[CandidateIdea],
            round_no: int,
            max_ideas: int,
        ) -> AgentReply[list[CandidateIdea]]:
            fresh = [
                CandidateIdea(
                    key=f"keep{round_no}",
                    title=f"Keep {round_no}",
                    text="A real gap",
                    niche="education",
                ),
                CandidateIdea(
                    key=f"weak{round_no}",
                    title=f"Weak {round_no}",
                    text="A weak idea",
                    niche="education",
                ),
            ]
            return AgentReply([*survivors, *fresh])

    class AlwaysDefeats:
        estimated_cost_usd = 0.001

        async def object_to_ideas(self, ideas: list[CandidateIdea]) -> AgentReply[list[Objection]]:
            return AgentReply(
                [
                    Objection(
                        objection_id=f"o_{i.key}",
                        idea_key=i.key,
                        text="Exists already",
                        evidence_ids=("card_x#c0",),
                    )
                    for i in ideas
                    if i.key.startswith("weak")
                ]
            )

        async def object_to_scores(
            self, idea_text: str, scores: Any
        ) -> AgentReply[list[Objection]]:
            return AgentReply([])

    agents.ideator = EndlessIdeator()
    agents.skeptic = AlwaysDefeats()
    ctx = await run_discover(world, agents, max_ideas=5)
    assert ctx.state is RunState.SUCCEEDED, ctx.error
    assert ctx.stages.history.count("ideator") == MAX_DEBATE_ROUNDS == 3
    assert any(t.input == "debate_round_limit" for t in ctx.traces)
    dropped = {t.output["idea"] for t in ctx.traces if t.input == "idea_dropped"}
    assert dropped == {"weak1", "weak2", "weak3"}
    assert sorted(i.title for i in ctx.ideas) == ["Keep 1", "Keep 2", "Keep 3"]


async def test_discover_shares_one_budget_and_reports_events(world: World) -> None:
    ctx = await run_discover(world, max_ideas=2)
    assert ctx.state is RunState.SUCCEEDED
    assert ctx.budget.spent_usd == pytest.approx(sum(t.cost_usd for t in ctx.traces))
    types = {e.type for e in ctx.events}
    assert {
        RunEventType.AGENT_STARTED,
        RunEventType.AGENT_FINISHED,
        RunEventType.COST_UPDATE,
        RunEventType.RESULT,
    } <= types


async def test_discover_over_budget_asks_for_approval(world: World) -> None:
    from services.orchestrator.service import OrchestratorSettings

    orchestrator = world.orchestrator(
        settings=OrchestratorSettings(budget_usd=0.006, timeout_seconds=0.5, backoff_seconds=0.0)
    )
    created = await orchestrator.start_discover(world.user_id, world.profile, DiscoverRequest())
    ctx = await orchestrator.wait(created.run_id)
    assert ctx.state is RunState.WAITING_FOR_APPROVAL
    assert ctx.pending_approval is not None
    assert ctx.budget.spent_usd <= 0.006


def test_run_state_machine_rejects_invalid_transitions() -> None:
    ctx = RunContext(
        run_id="run_x",
        user_id="u_x",
        kind=RunKind.VALIDATE,
        budget=Budget(limit_usd=1, limit_tokens=10),
        request={},
    )
    with pytest.raises(InvalidTransitionError):
        ctx.transition(RunState.SUCCEEDED)  # queued -> succeeded skips running
    ctx.transition(RunState.RUNNING)
    ctx.transition(RunState.WAITING_FOR_APPROVAL)
    ctx.transition(RunState.RUNNING)
    ctx.transition(RunState.SUCCEEDED)
    with pytest.raises(InvalidTransitionError):
        ctx.transition(RunState.RUNNING)  # terminal


def test_stage_machine_follows_the_table() -> None:
    machine = StageMachine(DISCOVER_TRANSITIONS, DiscoverStage.START)
    for stage in (
        "request",
        "niches",
        "ideator",
        "gap_analyst",
        "skeptic",
        "debate_critic",
        "ideator",
    ):
        machine.enter(stage)
    with pytest.raises(InvalidTransitionError):
        machine.enter("result")  # cannot skip the rest of the round


def test_budget_arithmetic() -> None:
    budget = Budget(limit_usd=0.05, limit_tokens=1000)
    assert not budget.would_exceed(0.05)
    budget.charge(0.03, 100)
    assert budget.would_exceed(0.03)
    budget.approve(0.03)
    assert not budget.would_exceed(0.03)
    assert budget.remaining_usd == pytest.approx(0.05)


def test_budget_caps_steps_and_pages() -> None:
    budget = Budget(limit_usd=10, limit_tokens=10_000, limit_steps=2, limit_pages=5)
    budget.charge(0.0, 10)
    assert not budget.would_exceed(0.0)
    budget.charge(0.0, 10, pages=6)
    assert budget.exceeded_caps() == ["steps", "pages"]
    assert budget.would_exceed(0.0)
    budget.approve(0.0)  # the user agrees: every cap grows by half
    assert budget.limit_steps == 3 and budget.limit_pages == 7
    assert not budget.would_exceed(0.0)


async def test_discover_over_step_cap_asks_for_approval(world: World) -> None:
    from services.orchestrator.service import OrchestratorSettings

    orchestrator = world.orchestrator(
        settings=OrchestratorSettings(budget_steps=3, timeout_seconds=0.5, backoff_seconds=0.0)
    )
    created = await orchestrator.start_discover(world.user_id, world.profile, DiscoverRequest())
    ctx = await orchestrator.wait(created.run_id)
    assert ctx.state is RunState.WAITING_FOR_APPROVAL
    assert ctx.budget.steps == 3
    requested = [t for t in ctx.traces if t.input == "approval_requested"]
    assert requested and "steps" in requested[-1].output["caps_reached"]
