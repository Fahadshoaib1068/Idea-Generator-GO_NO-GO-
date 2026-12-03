"""M3 Orchestrator service: starts runs, executes workflows in the background,
pauses for answers and approvals, resumes, and persists run state through M2.

Runs execute as asyncio tasks in the process that hosts the orchestrator. Live
run context (events, traces, stage results) is kept in memory; the run's state,
cost and error, approvals, the idea versions and verdicts are stored in
PostgreSQL through the M2 repositories.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from schemas.api import (
    AnswerRequest,
    ApproveRequest,
    DiscoverRequest,
    RankedIdea,
    RunCreated,
    RunEventType,
    RunKind,
    RunState,
    RunStatus,
    ValidateRequest,
)
from schemas.profile import StudentProfile
from schemas.trace import TraceRecord
from schemas.verdict import Verdict
from services.common.errors import ConflictError, NotFoundError
from services.orchestrator.agents import AgentSet
from services.orchestrator.runtime import (
    VALIDATE_TRANSITIONS,
    ApprovalDeclinedError,
    Budget,
    RetryPolicy,
    RunContext,
    RunPausedError,
    StageFailedError,
    StageMachine,
    StageRunner,
    ValidateStage,
)
from services.orchestrator.workflows import (
    DiscoverWorkflow,
    StageMemo,
    ValidateInput,
    ValidatePipeline,
    VersionRef,
)
from services.storage.cache import VerdictCache, VerdictVersionKey
from services.storage.repositories import (
    ApprovalRepository,
    IdeaRepository,
    ProfileRepository,
    RunRepository,
    TraceIndexRepository,
    VerdictRepository,
)

logger = logging.getLogger(__name__)

Job = Callable[[RunContext, StageRunner], Awaitable[Verdict | list[RankedIdea]]]


@dataclass(frozen=True)
class OrchestratorSettings:
    budget_usd: float = 0.05
    budget_tokens: int = 50_000
    budget_steps: int = 60
    budget_pages: int = 40
    timeout_seconds: float = 10.0
    max_attempts: int = 3
    backoff_seconds: float = 0.2


class StorageSink:
    """ResultSink backed by M2 (PostgreSQL repositories + verdict cache)."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        cache: VerdictCache,
        agents: AgentSet,
    ) -> None:
        self._sessions = sessions
        self._cache = cache
        self._agents = agents

    async def _versions(self, user_id: str) -> VerdictVersionKey:
        async with self._sessions() as session:
            profile = await ProfileRepository(session).get(user_id)
        engine = self._agents.verdict_engine
        return VerdictVersionKey(
            profile_version=profile.version if profile else 0,
            rubrics=self._agents.rubric_set_version,
            weights=engine.weights_version,
            engine=engine.version,
        )

    async def ensure_version(
        self, user_id: str, idea_id: str | None, title: str, text: str, source: str
    ) -> VersionRef:
        async with self._sessions() as session, session.begin():
            ideas = IdeaRepository(session)
            if idea_id is None:
                idea = await ideas.create(user_id, title, text, source=source)
                idea_id = idea.id
            versions = await ideas.list_versions(idea_id)
            latest = versions[-1]
            if latest.text != text:
                latest = await ideas.add_version(idea_id, text)
            return VersionRef(idea_id=idea_id, version=latest.version, version_id=latest.id)

    async def cached_verdict(self, user_id: str, ref: VersionRef) -> Verdict | None:
        versions = await self._versions(user_id)
        lookup = await self._cache.get(user_id, ref.idea_id, ref.version, versions)
        return lookup.value

    async def save_verdict(self, user_id: str, ref: VersionRef, verdict: Verdict) -> None:
        async with self._sessions() as session, session.begin():
            await VerdictRepository(session).save(ref.version_id, verdict)
        versions = await self._versions(user_id)
        await self._cache.set(user_id, ref.idea_id, ref.version, versions, verdict)


class Orchestrator:
    def __init__(
        self,
        agents: AgentSet,
        sessions: async_sessionmaker[AsyncSession],
        verdict_cache: VerdictCache,
        settings: OrchestratorSettings | None = None,
    ) -> None:
        self.agents = agents
        self.settings = settings or OrchestratorSettings()
        self._sessions = sessions
        self._memo = StageMemo()
        self._sink = StorageSink(sessions, verdict_cache, agents)
        # M13: every finished run's trace records are exported here (None = keep in memory).
        self.trace_sink: Callable[[list[TraceRecord]], Awaitable[None]] | None = None
        self._validate = ValidatePipeline(agents, self._memo, self._sink)
        self._discover = DiscoverWorkflow(agents, self._validate)
        self._runs: dict[str, RunContext] = {}
        self._jobs: dict[str, Job] = {}
        self._tasks: set[asyncio.Task[None]] = set()
        self._started: dict[str, float] = {}

    # --- public API ------------------------------------------------------------

    def get(self, run_id: str) -> RunContext | None:
        return self._runs.get(run_id)

    async def start_validate(
        self, user_id: str, profile: StudentProfile, body: ValidateRequest
    ) -> RunCreated:
        if body.idea_id is not None:
            async with self._sessions() as session:
                idea = await IdeaRepository(session).get(body.idea_id)
            if idea is None or idea.user_id != user_id:
                raise NotFoundError("Idea not found")
        data = ValidateInput(
            title=body.title, text=body.text, profile=profile, idea_id=body.idea_id
        )

        async def job(ctx: RunContext, runner: StageRunner) -> Verdict:
            ctx.stages = StageMachine(VALIDATE_TRANSITIONS, ValidateStage.START)
            return await self._validate.run(ctx, runner, data, machine=ctx.stages)

        return await self._start(
            user_id, RunKind.VALIDATE, body.model_dump(mode="json"), job, idea_id=body.idea_id
        )

    async def start_discover(
        self, user_id: str, profile: StudentProfile, body: DiscoverRequest
    ) -> RunCreated:
        async def job(ctx: RunContext, runner: StageRunner) -> list[RankedIdea]:
            return await self._discover.run(ctx, runner, profile, body.niche, body.max_ideas)

        return await self._start(user_id, RunKind.DISCOVER, body.model_dump(mode="json"), job)

    def owned(self, user_id: str, run_id: str) -> RunContext:
        ctx = self._runs.get(run_id)
        if ctx is None or ctx.user_id != user_id:
            raise NotFoundError("Run not found")
        return ctx

    async def answer(self, user_id: str, run_id: str, body: AnswerRequest) -> RunStatus:
        ctx = self.owned(user_id, run_id)
        pending = ctx.pending_question
        if ctx.state is not RunState.WAITING_FOR_ANSWER or pending is None:
            raise ConflictError("This run is not waiting for an answer")
        if body.question_id != pending.question_id:
            raise ConflictError(
                "Unknown question for this run", details={"expected": pending.question_id}
            )
        ctx.answers[body.question_id] = body.answer
        ctx.pending_question = None
        ctx.decision("answer_received", question_id=body.question_id)
        self._resume(ctx)
        return ctx.status()

    async def approve(self, user_id: str, run_id: str, body: ApproveRequest) -> RunStatus:
        ctx = self.owned(user_id, run_id)
        pending = ctx.pending_approval
        if ctx.state is not RunState.WAITING_FOR_APPROVAL or pending is None:
            raise ConflictError("This run is not waiting for an approval")
        if body.approval_id != pending.approval_id:
            raise ConflictError(
                "Unknown approval for this run", details={"expected": pending.approval_id}
            )
        ctx.approvals[body.approval_id] = body.decision
        ctx.pending_approval = None
        async with self._sessions() as session, session.begin():
            await ApprovalRepository(session).decide(body.approval_id, body.decision.value)
        ctx.decision(
            "approval_received", approval_id=body.approval_id, decision=body.decision.value
        )
        self._resume(ctx)
        return ctx.status()

    async def wait(self, run_id: str, timeout: float = 30.0) -> RunContext:
        """Wait until the run stops (finished or paused). Used by tests and tools."""
        ctx = self._runs[run_id]
        deadline = time.monotonic() + timeout
        while ctx.state in (RunState.QUEUED, RunState.RUNNING):
            if time.monotonic() > deadline:
                raise TimeoutError(f"run {run_id} still {ctx.state}")
            await asyncio.sleep(0.01)
        return ctx

    async def shutdown(self) -> None:
        for task in list(self._tasks):
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # --- execution --------------------------------------------------------------

    async def _start(
        self,
        user_id: str,
        kind: RunKind,
        request: dict[str, Any],
        job: Job,
        idea_id: str | None = None,
    ) -> RunCreated:
        async with self._sessions() as session, session.begin():
            record = await RunRepository(session).create(user_id, kind.value, request, idea_id)
        ctx = RunContext(
            run_id=record.id,
            user_id=user_id,
            kind=kind,
            request=request,
            budget=Budget(
                limit_usd=self.settings.budget_usd,
                limit_tokens=self.settings.budget_tokens,
                limit_steps=self.settings.budget_steps,
                limit_pages=self.settings.budget_pages,
            ),
        )
        self._runs[ctx.run_id] = ctx
        self._jobs[ctx.run_id] = job
        self._started[ctx.run_id] = time.perf_counter()
        ctx.decision("run_created", kind=kind.value, budget_usd=ctx.budget.limit_usd)
        self._spawn(ctx)
        return RunCreated(run_id=ctx.run_id, kind=kind, state=ctx.state)

    def _resume(self, ctx: RunContext) -> None:
        self._spawn(ctx)

    def _spawn(self, ctx: RunContext) -> None:
        # The state changes before the task starts, so callers never see a stale state.
        ctx.transition(RunState.RUNNING)
        task = asyncio.create_task(self._execute(ctx), name=f"run:{ctx.run_id}")
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _execute(self, ctx: RunContext) -> None:
        job = self._jobs[ctx.run_id]
        runner = StageRunner(
            ctx,
            RetryPolicy(
                max_attempts=self.settings.max_attempts,
                timeout_seconds=self.settings.timeout_seconds,
                backoff_seconds=self.settings.backoff_seconds,
            ),
        )
        await self._persist(ctx)
        try:
            result = await job(ctx, runner)
        except RunPausedError:
            if ctx.pending_question is not None:
                ctx.transition(RunState.WAITING_FOR_ANSWER)
            else:
                # Store the approval BEFORE announcing the wait, so a fast client
                # can never approve something that is not recorded yet.
                if ctx.pending_approval is not None:
                    async with self._sessions() as session, session.begin():
                        await ApprovalRepository(session).create(
                            ctx.pending_approval.approval_id,
                            ctx.run_id,
                            ctx.pending_approval.action,
                            ctx.pending_approval.estimated_cost_usd,
                        )
                ctx.transition(RunState.WAITING_FOR_APPROVAL)
        except ApprovalDeclinedError as exc:
            ctx.error = str(exc)
            ctx.transition(RunState.CANCELLED)
            ctx.emit(RunEventType.ERROR, message=ctx.error)
        except asyncio.CancelledError:
            ctx.error = "cancelled"
            ctx.transition(RunState.CANCELLED)
            raise
        except StageFailedError as exc:
            self._fail(ctx, str(exc))
        except Exception as exc:  # unexpected bug: record it, never leave a run hanging
            logger.exception("run failed", extra={"run_id": ctx.run_id})
            self._fail(ctx, f"internal error: {type(exc).__name__}")
        else:
            if isinstance(result, list):
                ctx.ideas = result
            else:
                ctx.verdict = result
            ctx.decision("run_succeeded", cost_usd=ctx.budget.spent_usd)
            ctx.transition(RunState.SUCCEEDED)
            ctx.emit(
                RunEventType.RESULT,
                verdict=ctx.verdict.verdict.value if ctx.verdict else None,
                ideas=len(ctx.ideas),
                cache_hit=ctx.cache_hit,
            )
        finally:
            await self._persist(ctx)

    def _fail(self, ctx: RunContext, message: str) -> None:
        ctx.error = message
        ctx.decision("run_failed", error=message)
        ctx.transition(RunState.FAILED)
        ctx.emit(RunEventType.ERROR, message=message)

    async def _persist(self, ctx: RunContext) -> None:
        try:
            async with self._sessions() as session, session.begin():
                await RunRepository(session).update(
                    ctx.run_id,
                    state=ctx.state.value,
                    cost_usd=ctx.budget.spent_usd,
                    error=ctx.error,
                    idea_id=ctx.verdict.idea_id if ctx.verdict else None,
                )
                if ctx.terminal:
                    latency = (time.perf_counter() - self._started[ctx.run_id]) * 1000
                    await TraceIndexRepository(session).upsert(
                        ctx.run_id, ctx.budget.spent_usd, latency, ctx.state.value
                    )
        except Exception:  # persistence must never crash the run loop
            logger.exception("could not persist run", extra={"run_id": ctx.run_id})
        if ctx.terminal and self.trace_sink is not None:
            try:
                await self.trace_sink(list(ctx.traces))
            except Exception:  # tracing must never crash the run loop
                logger.exception("could not export traces", extra={"run_id": ctx.run_id})
