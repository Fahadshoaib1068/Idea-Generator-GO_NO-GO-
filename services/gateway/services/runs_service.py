"""Runs: start Discover / Validate, report status, answer, approve, stream events.

Rules here, orchestration in M3, storage in M2. A run belongs to the user who
started it; anyone else gets 404.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from schemas.api import (
    AnswerRequest,
    ApproveRequest,
    DiscoverRequest,
    RunCreated,
    RunEvent,
    RunStatus,
    ValidateRequest,
)
from schemas.profile import StudentProfile
from services.common.errors import ConflictError
from services.gateway.services.ideas_service import IdeasService
from services.orchestrator.service import Orchestrator
from services.storage.repositories import ProfileRepository


class RunsService:
    def __init__(
        self, orchestrator: Orchestrator, profiles: ProfileRepository, ideas: IdeasService
    ) -> None:
        self._orchestrator = orchestrator
        self._profiles = profiles
        self._ideas = ideas

    async def _profile(self, user_id: str) -> StudentProfile:
        record = await self._profiles.get(user_id)
        if record is None:
            # Feasibility and weights depend on the profile (U1), so it comes first.
            raise ConflictError("Create your profile (PUT /profile) before starting a run")
        return record.profile

    async def discover(self, user_id: str, body: DiscoverRequest) -> RunCreated:
        return await self._orchestrator.start_discover(user_id, await self._profile(user_id), body)

    async def validate(self, user_id: str, body: ValidateRequest) -> RunCreated:
        return await self._orchestrator.start_validate(user_id, await self._profile(user_id), body)

    async def status(self, user_id: str, run_id: str) -> RunStatus:
        ctx = self._orchestrator.get(run_id)
        if ctx is not None and ctx.user_id == user_id:
            return ctx.status()
        # Not live in this process (for example after a restart): stored state.
        return await self._ideas.get_run(user_id, run_id)

    async def answer(self, user_id: str, run_id: str, body: AnswerRequest) -> RunStatus:
        return await self._orchestrator.answer(user_id, run_id, body)

    async def approve(self, user_id: str, run_id: str, body: ApproveRequest) -> RunStatus:
        return await self._orchestrator.approve(user_id, run_id, body)

    async def events(self, user_id: str, run_id: str, after_seq: int) -> AsyncIterator[RunEvent]:
        """Check access first (so a 404 is a real HTTP 404), then return the stream."""
        ctx = self._orchestrator.get(run_id)
        if ctx is None or ctx.user_id != user_id:
            await self._ideas.get_run(user_id, run_id)  # 404 unless it is the caller's run
            return _empty()
        return ctx.subscribe(after_seq)


async def _empty() -> AsyncIterator[RunEvent]:
    # A stored run that is no longer live in this process has no replayable events.
    return
    yield  # pragma: no cover
