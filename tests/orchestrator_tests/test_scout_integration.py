"""Validate run whose deep search is real M4 scouting through M5 (fake internet)."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from orch_helpers import World

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools_tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scouts_tests"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "service_tests"))

from fakes import make_layer
from web_fixtures import full_web

from schemas.api import ApprovalDecision, ApproveRequest, RunState, ValidateRequest
from schemas.common import Source
from schemas.trace import TraceKind
from services.gateway.main import create_gateway_app
from services.orchestrator.mocks import mock_agent_set
from services.scouts.connectors import default_connectors
from services.scouts.evidence import ScoutEvidenceRetriever, keywords
from services.scouts.runner import ScoutRunner
from services.scouts.store import InMemoryCardStore

pytestmark = pytest.mark.anyio


async def test_validate_deep_search_uses_real_scouts(world: World) -> None:
    agents = mock_agent_set()
    idea = ValidateRequest(title="Flashcards", text="An obscure helper: flashcards for exams")
    web = full_web(query=keywords(idea.text))
    layer = make_layer(web, env={"REDDIT_CLIENT_ID": "i", "REDDIT_CLIENT_SECRET": "s"})
    scouts = ScoutRunner(default_connectors(layer), InMemoryCardStore(), backoff_seconds=0)
    agents.evidence = ScoutEvidenceRetriever(agents.evidence, scouts)
    orchestrator = world.orchestrator(agents)

    # "obscure" -> thin evidence from the M6 mock -> deep search -> over budget -> approval.
    created = await orchestrator.start_validate(world.user_id, world.profile, idea)
    ctx = await orchestrator.wait(created.run_id)
    assert ctx.state is RunState.WAITING_FOR_APPROVAL
    await orchestrator.approve(
        world.user_id,
        ctx.run_id,
        ApproveRequest(
            approval_id=ctx.pending_approval.approval_id, decision=ApprovalDecision.APPROVE
        ),
    )
    ctx = await orchestrator.wait(ctx.run_id)
    assert ctx.state is RunState.SUCCEEDED, ctx.error

    deep = [t for t in ctx.traces if t.kind is TraceKind.TOOL_CALL and t.tool == "deep_search"]
    assert len(deep) == 1 and deep[0].error is None
    cited = {e for s in ctx.verdict.scores for e in s.evidence_ids}
    scouted = {f"{c.id}#c0" for c in await scouts.store.all()}
    assert len(scouted) == 4
    assert cited & scouted, "scores cite evidence that came from the scouts"
    assert {Source.HACKERNEWS, Source.GITHUB} <= {c.source for c in await scouts.store.all()}


def test_gateway_wires_scouts_only_when_enabled() -> None:
    from gateway_helpers import gateway_settings

    off = create_gateway_app(gateway_settings())
    on = create_gateway_app(gateway_settings(scouts_enabled=True))
    assert not isinstance(off.state.orchestrator.agents.evidence, ScoutEvidenceRetriever)
    assert isinstance(on.state.orchestrator.agents.evidence, ScoutEvidenceRetriever)
