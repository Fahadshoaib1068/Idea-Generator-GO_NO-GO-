"""Orchestrator runtime: run state machine, stage machines, budget, retries,
timeouts, approvals, traces and live events.

Every agent call goes through ``StageRunner.call`` so the same rules apply
everywhere: check the budget (pause for approval if the call would exceed it),
enforce a timeout, retry transient failures with backoff, charge the cost,
write a trace record and publish events.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from schemas.api import (
    ApprovalDecision,
    ApprovalRequest,
    ClarifyingQuestion,
    RankedIdea,
    RunEvent,
    RunEventType,
    RunKind,
    RunState,
    RunStatus,
)
from schemas.trace import TraceKind, TraceRecord
from schemas.verdict import Verdict
from services.critic.guard import requires_approval
from services.orchestrator.agents import AgentError, AgentReply, TransientAgentError

logger = logging.getLogger(__name__)

# =============================================================================
# Run state machine (RunState comes from the shared API schema)
# =============================================================================

RUN_TRANSITIONS: dict[RunState, frozenset[RunState]] = {
    RunState.QUEUED: frozenset({RunState.RUNNING, RunState.CANCELLED}),
    RunState.RUNNING: frozenset(
        {
            RunState.WAITING_FOR_ANSWER,
            RunState.WAITING_FOR_APPROVAL,
            RunState.SUCCEEDED,
            RunState.FAILED,
            RunState.CANCELLED,
        }
    ),
    RunState.WAITING_FOR_ANSWER: frozenset({RunState.RUNNING, RunState.CANCELLED}),
    RunState.WAITING_FOR_APPROVAL: frozenset({RunState.RUNNING, RunState.CANCELLED}),
    RunState.SUCCEEDED: frozenset(),
    RunState.FAILED: frozenset(),
    RunState.CANCELLED: frozenset(),
}
TERMINAL_STATES = frozenset({RunState.SUCCEEDED, RunState.FAILED, RunState.CANCELLED})


class InvalidTransitionError(Exception):
    pass


# =============================================================================
# Stage machines (one per workflow)
# =============================================================================


class ValidateStage(StrEnum):
    START = "start"
    INTAKE = "intake"
    EVIDENCE = "evidence"
    DEEP_SEARCH = "deep_search"
    SCORING = "scoring"
    FEATURES = "features"
    VERDICT = "verdict"
    CHALLENGE = "challenge"
    STABILITY = "stability"
    CARD = "card"
    DONE = "done"


VALIDATE_TRANSITIONS: dict[str, frozenset[str]] = {
    ValidateStage.START: frozenset({ValidateStage.INTAKE}),
    ValidateStage.INTAKE: frozenset({ValidateStage.EVIDENCE, ValidateStage.VERDICT}),
    # VERDICT straight after INTAKE = cache hit (nothing changed since last time).
    ValidateStage.EVIDENCE: frozenset({ValidateStage.DEEP_SEARCH, ValidateStage.SCORING}),
    ValidateStage.DEEP_SEARCH: frozenset({ValidateStage.SCORING}),
    ValidateStage.SCORING: frozenset({ValidateStage.FEATURES}),
    ValidateStage.FEATURES: frozenset({ValidateStage.VERDICT}),
    ValidateStage.VERDICT: frozenset(
        {ValidateStage.CHALLENGE, ValidateStage.STABILITY, ValidateStage.CARD}
    ),
    ValidateStage.CHALLENGE: frozenset({ValidateStage.STABILITY}),
    ValidateStage.STABILITY: frozenset({ValidateStage.CARD}),
    ValidateStage.CARD: frozenset({ValidateStage.DONE}),
    ValidateStage.DONE: frozenset(),
}


class DiscoverStage(StrEnum):
    START = "start"
    REQUEST = "request"
    NICHES = "niches"
    IDEATOR = "ideator"
    GAP_ANALYST = "gap_analyst"
    SKEPTIC = "skeptic"
    DEBATE_CRITIC = "debate_critic"
    FINAL_CRITIC = "final_critic"
    VALIDATE = "validate"
    RESULT = "result"
    DONE = "done"


DISCOVER_TRANSITIONS: dict[str, frozenset[str]] = {
    DiscoverStage.START: frozenset({DiscoverStage.REQUEST}),
    DiscoverStage.REQUEST: frozenset({DiscoverStage.NICHES}),
    DiscoverStage.NICHES: frozenset({DiscoverStage.IDEATOR}),
    DiscoverStage.IDEATOR: frozenset({DiscoverStage.GAP_ANALYST}),
    DiscoverStage.GAP_ANALYST: frozenset({DiscoverStage.SKEPTIC}),
    DiscoverStage.SKEPTIC: frozenset({DiscoverStage.DEBATE_CRITIC}),
    # Back to IDEATOR = next debate round (at most MAX_DEBATE_ROUNDS).
    DiscoverStage.DEBATE_CRITIC: frozenset({DiscoverStage.IDEATOR, DiscoverStage.FINAL_CRITIC}),
    DiscoverStage.FINAL_CRITIC: frozenset({DiscoverStage.VALIDATE, DiscoverStage.RESULT}),
    DiscoverStage.VALIDATE: frozenset({DiscoverStage.RESULT}),
    DiscoverStage.RESULT: frozenset({DiscoverStage.DONE}),
    DiscoverStage.DONE: frozenset(),
}


class StageMachine:
    """Tracks the current stage; refuses transitions that are not in the table.

    Re-entering the current stage is allowed (a resumed run replays from the
    stage where it paused)."""

    def __init__(self, transitions: dict[str, frozenset[str]], start: str) -> None:
        self._transitions = transitions
        self.current = start
        self.history: list[str] = [start]

    def enter(self, stage: str) -> None:
        if stage == self.current:
            return
        if stage not in self._transitions.get(self.current, frozenset()):
            raise InvalidTransitionError(f"stage {self.current} -> {stage} is not allowed")
        self.current = stage
        self.history.append(stage)


# =============================================================================
# Budget, retries, pauses
# =============================================================================


@dataclass
class Budget:
    """Per-run caps (Guide Section 7): cost, tokens, agent steps and fetched pages.

    Going over any cap stops the run and asks the user (U4); approving raises the
    cost cap by the step's estimate and the other caps by half."""

    limit_usd: float
    limit_tokens: int
    limit_steps: int = 60
    limit_pages: int = 40
    spent_usd: float = 0.0
    tokens: int = 0
    steps: int = 0
    pages: int = 0
    approved_extra_usd: float = 0.0

    @property
    def remaining_usd(self) -> float:
        return self.limit_usd + self.approved_extra_usd - self.spent_usd

    def would_exceed(self, estimated_usd: float) -> bool:
        # The policy is M12's (approval above budget); M3 enforces it before each step.
        over_cost = requires_approval(
            self.spent_usd, estimated_usd, self.limit_usd + self.approved_extra_usd
        )
        return over_cost or bool(self.exceeded_caps())

    def exceeded_caps(self) -> list[str]:
        """Which of the non-cost caps are used up."""
        caps = {
            "tokens": self.tokens >= self.limit_tokens,
            "steps": self.steps >= self.limit_steps,
            "pages": self.pages >= self.limit_pages,
        }
        return [name for name, over in caps.items() if over]

    def approve(self, estimated_usd: float) -> None:
        self.approved_extra_usd += max(estimated_usd, 0.0)
        self.limit_tokens += max(self.limit_tokens // 2, 1)
        self.limit_steps += max(self.limit_steps // 2, 1)
        self.limit_pages += max(self.limit_pages // 2, 1)

    def charge(self, cost_usd: float, tokens: int, pages: int = 0) -> None:
        self.spent_usd = round(self.spent_usd + cost_usd, 6)
        self.tokens += tokens
        self.steps += 1
        self.pages += pages


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 3
    timeout_seconds: float = 10.0
    backoff_seconds: float = 0.2
    backoff_factor: float = 2.0


class RunPausedError(Exception):
    """Raised inside a workflow to stop and wait for the user."""


class ApprovalDeclinedError(Exception):
    def __init__(self, action: str) -> None:
        super().__init__(f"User declined: {action}")
        self.action = action


class StageFailedError(Exception):
    def __init__(self, stage: str, agent: str, message: str) -> None:
        super().__init__(f"{stage}/{agent}: {message}")
        self.stage = stage
        self.agent = agent


# =============================================================================
# Run context, events and traces
# =============================================================================


@dataclass
class RunContext:
    run_id: str
    user_id: str
    kind: RunKind
    budget: Budget
    request: dict[str, Any]
    state: RunState = RunState.QUEUED
    stages: StageMachine | None = None
    pending_question: ClarifyingQuestion | None = None
    pending_approval: ApprovalRequest | None = None
    answers: dict[str, str] = field(default_factory=dict)
    approvals: dict[str, ApprovalDecision] = field(default_factory=dict)
    # Results of completed stages in THIS run, so a resumed run skips them.
    completed: dict[str, Any] = field(default_factory=dict)
    verdict: Verdict | None = None
    ideas: list[RankedIdea] = field(default_factory=list)
    cache_hit: bool = False
    error: str | None = None
    traces: list[TraceRecord] = field(default_factory=list)
    events: list[RunEvent] = field(default_factory=list)
    _step: int = 0
    _changed: asyncio.Event = field(default_factory=asyncio.Event)

    # --- state ------------------------------------------------------------

    def transition(self, new_state: RunState) -> None:
        if new_state not in RUN_TRANSITIONS[self.state]:
            raise InvalidTransitionError(f"run {self.state} -> {new_state} is not allowed")
        self.state = new_state

    @property
    def terminal(self) -> bool:
        return self.state in TERMINAL_STATES

    def status(self) -> RunStatus:
        return RunStatus(
            run_id=self.run_id,
            kind=self.kind,
            state=self.state,
            cost_usd=round(self.budget.spent_usd, 6),
            pending_question=self.pending_question,
            pending_approval=self.pending_approval,
            verdict=self.verdict,
            ideas=self.ideas,
            cache_hit=self.cache_hit,
            error=self.error,
        )

    # --- events -----------------------------------------------------------

    def emit(
        self, type_: RunEventType, *, agent: str | None = None, tool: str | None = None, **data: Any
    ) -> None:
        event = RunEvent(
            run_id=self.run_id,
            seq=len(self.events),
            type=type_,
            agent=agent,
            tool=tool,
            cost_usd=round(self.budget.spent_usd, 6),
            data=data,
            ts=datetime.now(UTC),
        )
        self.events.append(event)
        self._changed.set()

    async def subscribe(self, after_seq: int = -1) -> AsyncIterator[RunEvent]:
        """Replay events after ``after_seq``, then stream new ones until the run
        stops (terminal) or pauses for the user."""
        next_seq = after_seq + 1
        while True:
            while next_seq < len(self.events):
                yield self.events[next_seq]
                next_seq += 1
            if self.terminal or self.state in (
                RunState.WAITING_FOR_ANSWER,
                RunState.WAITING_FOR_APPROVAL,
            ):
                return
            self._changed.clear()
            if next_seq < len(self.events):
                continue
            await self._changed.wait()

    # --- traces -----------------------------------------------------------

    def trace(
        self, agent: str, kind: TraceKind, *, parent: int | None = None, **fields: Any
    ) -> int:
        self._step += 1
        record = TraceRecord(
            run_id=self.run_id,
            step_id=self._step,
            parent_step=parent,
            agent=agent,
            kind=kind,
            **fields,
        )
        self.traces.append(record)
        logger.info("trace", extra={"trace": record.model_dump(mode="json")})
        return record.step_id

    def decision(self, what: str, parent: int | None = None, **details: Any) -> int:
        return self.trace(
            "orchestrator", TraceKind.DECISION, parent=parent, input=what, output=details or None
        )


# =============================================================================
# Stage runner: budget + timeout + retry + trace + events for every call
# =============================================================================


class StageRunner:
    def __init__(self, ctx: RunContext, policy: RetryPolicy) -> None:
        self.ctx = ctx
        self.policy = policy

    def enter(self, stage: str, **details: Any) -> int:
        assert self.ctx.stages is not None
        self.ctx.stages.enter(stage)
        return self.ctx.decision(f"enter_stage:{stage}", **details)

    def _check_budget(self, stage: str, agent: str, estimated: float) -> None:
        ctx = self.ctx
        if not ctx.budget.would_exceed(estimated):
            return
        approval_id = f"apr_{stage}_{agent}"
        decision = ctx.approvals.get(approval_id)
        if decision is ApprovalDecision.APPROVE:
            if approval_id not in ctx.completed:
                ctx.budget.approve(estimated)
                ctx.completed[approval_id] = True
                ctx.decision("budget_extended", approval_id=approval_id, amount_usd=estimated)
            return
        if decision is ApprovalDecision.DECLINE:
            ctx.decision("approval_declined", approval_id=approval_id)
            raise ApprovalDeclinedError(f"{stage}:{agent}")
        ctx.pending_approval = ApprovalRequest(
            approval_id=approval_id,
            action=f"{stage}:{agent}",
            estimated_cost_usd=estimated,
            budget_remaining_usd=round(ctx.budget.remaining_usd, 6),
        )
        ctx.decision(
            "approval_requested",
            approval_id=approval_id,
            estimated_cost_usd=estimated,
            spent_usd=ctx.budget.spent_usd,
            caps_reached=ctx.budget.exceeded_caps(),
            steps=ctx.budget.steps,
            pages=ctx.budget.pages,
        )
        ctx.emit(
            RunEventType.APPROVAL_REQUIRED,
            agent=agent,
            approval_id=approval_id,
            action=f"{stage}:{agent}",
            estimated_cost_usd=estimated,
        )
        raise RunPausedError(approval_id)

    async def call[T](
        self,
        stage: str,
        agent: str,
        call: Callable[[], Awaitable[AgentReply[T]]],
        *,
        estimated_cost_usd: float,
        kind: TraceKind = TraceKind.LLM_CALL,
        tool: str | None = None,
        parent: int | None = None,
        trace_input: Any = None,
        record_output: bool = False,
    ) -> T:
        ctx = self.ctx
        self._check_budget(stage, agent, estimated_cost_usd)
        ctx.emit(RunEventType.AGENT_STARTED, agent=agent, stage=stage)
        delay = self.policy.backoff_seconds
        last_error: Exception | None = None
        for attempt in range(1, self.policy.max_attempts + 1):
            started = time.perf_counter()
            try:
                reply = await asyncio.wait_for(call(), timeout=self.policy.timeout_seconds)
            except (TimeoutError, TransientAgentError) as exc:
                last_error = exc
                message = "timeout" if isinstance(exc, TimeoutError) else str(exc)
                ctx.trace(
                    agent,
                    kind,
                    parent=parent,
                    tool=tool,
                    model=_model_for(kind),
                    input=trace_input,
                    retries=attempt - 1,
                    error=f"attempt {attempt}: {message}",
                    latency_ms=(time.perf_counter() - started) * 1000,
                )
                if attempt < self.policy.max_attempts:
                    await asyncio.sleep(delay)
                    delay *= self.policy.backoff_factor
                continue
            except AgentError as exc:
                ctx.trace(
                    agent,
                    kind,
                    parent=parent,
                    tool=tool,
                    model=_model_for(kind),
                    input=trace_input,
                    retries=attempt - 1,
                    error=str(exc),
                )
                raise StageFailedError(stage, agent, str(exc)) from exc
            usage = reply.usage
            ctx.budget.charge(usage.cost_usd, usage.tokens_in + usage.tokens_out, usage.pages)
            ctx.trace(
                agent,
                kind,
                parent=parent,
                tool=tool,
                model=usage.model or _model_for(kind),
                input=trace_input,
                # Deterministic tool results (M11) are kept whole so a run can be replayed.
                output=_full(reply.value) if record_output else _summary(reply.value),
                tokens_in=usage.tokens_in,
                tokens_out=usage.tokens_out,
                cost_usd=usage.cost_usd,
                latency_ms=(time.perf_counter() - started) * 1000,
                retries=attempt - 1,
            )
            ctx.emit(RunEventType.COST_UPDATE, agent=agent, spent_usd=ctx.budget.spent_usd)
            ctx.emit(RunEventType.AGENT_FINISHED, agent=agent, stage=stage, retries=attempt - 1)
            return reply.value
        message = f"gave up after {self.policy.max_attempts} attempts: {last_error}"
        raise StageFailedError(stage, agent, message)


def _model_for(kind: TraceKind) -> str | None:
    return "unknown" if kind is TraceKind.LLM_CALL else None


def _full(value: Any) -> Any:
    return value.model_dump(mode="json") if hasattr(value, "model_dump") else value


def _summary(value: Any) -> Any:
    """Keep traces small: lists become counts, models become their type name."""
    if isinstance(value, list):
        return {"items": len(value)}
    if hasattr(value, "model_dump"):
        return type(value).__name__
    return str(value)[:200]
