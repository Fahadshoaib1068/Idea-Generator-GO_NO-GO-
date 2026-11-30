"""History, versions, comparison and run status, always scoped to the caller.

Another user's idea or run is reported as "not found", never "forbidden", so
ids cannot be probed for existence.
"""

from __future__ import annotations

from schemas.api import (
    CompareResponse,
    CompareRow,
    IdeaSummary,
    IdeaVersion,
    RunKind,
    RunState,
    RunStatus,
)
from schemas.common import Dimension
from schemas.verdict import Verdict
from services.common.errors import NotFoundError
from services.storage.repositories import (
    IdeaRecord,
    IdeaRepository,
    RunRepository,
    VerdictRepository,
)


class IdeasService:
    def __init__(
        self, ideas: IdeaRepository, verdicts: VerdictRepository, runs: RunRepository
    ) -> None:
        self._ideas = ideas
        self._verdicts = verdicts
        self._runs = runs

    async def _owned_idea(self, user_id: str, idea_id: str) -> IdeaRecord:
        idea = await self._ideas.get(idea_id)
        if idea is None or idea.user_id != user_id:
            raise NotFoundError("Idea not found")
        return idea

    async def _latest_verdict(self, idea_id: str) -> Verdict | None:
        versions = await self._ideas.list_versions(idea_id)
        if not versions:
            return None
        return await self._verdicts.latest_for_version(versions[-1].id)

    async def list_ideas(self, user_id: str) -> list[IdeaSummary]:
        summaries = []
        for idea in await self._ideas.list_for_user(user_id):
            verdict = await self._latest_verdict(idea.id)
            summaries.append(
                IdeaSummary(
                    idea_id=idea.id,
                    title=idea.title,
                    source=idea.source,
                    latest_version=idea.latest_version,
                    latest_verdict=verdict.verdict if verdict else None,
                    created_at=idea.created_at,
                )
            )
        return summaries

    async def list_versions(self, user_id: str, idea_id: str) -> list[IdeaVersion]:
        await self._owned_idea(user_id, idea_id)
        return [
            IdeaVersion(
                idea_id=v.idea_id,
                version=v.version,
                text=v.text,
                created_at=v.created_at,
                verdict=await self._verdicts.latest_for_version(v.id),
            )
            for v in await self._ideas.list_versions(idea_id)
        ]

    async def compare(self, user_id: str, idea_a: str, idea_b: str) -> CompareResponse:
        await self._owned_idea(user_id, idea_a)
        await self._owned_idea(user_id, idea_b)
        verdict_a = await self._latest_verdict(idea_a)
        verdict_b = await self._latest_verdict(idea_b)

        def score(verdict: Verdict | None, dimension: Dimension) -> float | None:
            if verdict is None:
                return None
            return next((s.score for s in verdict.scores if s.dimension is dimension), None)

        return CompareResponse(
            idea_a=idea_a,
            idea_b=idea_b,
            rows=[
                CompareRow(dimension=d, a=score(verdict_a, d), b=score(verdict_b, d))
                for d in Dimension
            ],
            verdict_a=verdict_a.verdict if verdict_a else None,
            verdict_b=verdict_b.verdict if verdict_b else None,
        )

    async def get_run(self, user_id: str, run_id: str) -> RunStatus:
        run = await self._runs.get(run_id)
        if run is None or run.user_id != user_id:
            raise NotFoundError("Run not found")
        return RunStatus(
            run_id=run.id,
            kind=RunKind(run.kind),
            state=RunState(run.state),
            cost_usd=run.cost_usd,
            error=run.error,
        )
