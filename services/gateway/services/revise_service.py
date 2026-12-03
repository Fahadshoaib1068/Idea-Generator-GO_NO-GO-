"""U7 "What would make this GO?" and U8 "Challenge" on a stored verdict.

- **What-if** applies one change to a version's text and validates it again:
  the scorers and M11 run on the new text, which becomes the next version.
- **Challenge** sends the score's claim and its evidence to the critic (M12).
  A defended claim keeps the verdict. A removed claim counts as one accepted
  objection on that dimension (score -0.5, confidence -0.1, Description 5.3),
  and M11 decides again. The engine inputs are rebuilt from the stored verdict:
  the gates had passed, and the source count follows from the stored confidence.
"""

from __future__ import annotations

from schemas.api import (
    ChallengeOutcome,
    ChallengeRequest,
    ChallengeResponse,
    CheckRequest,
    Claim,
    EngineWhatIfRequest,
    RunCreated,
    ValidateRequest,
    VerdictRequest,
    WhatIfRequest,
)
from schemas.verdict import Verdict
from services.common.errors import ConflictError, NotFoundError
from services.gateway.services.ideas_service import IdeasService
from services.orchestrator.agents import Objection
from services.orchestrator.service import Orchestrator
from services.orchestrator.workflows import apply_challenge
from services.storage.repositories import ProfileRepository


class ReviseService:
    def __init__(
        self, orchestrator: Orchestrator, profiles: ProfileRepository, ideas: IdeasService
    ) -> None:
        self._orchestrator = orchestrator
        self._profiles = profiles
        self._ideas = ideas

    async def _version(
        self, user_id: str, idea_id: str, version: int
    ) -> tuple[str, Verdict | None]:
        versions = await self._ideas.list_versions(user_id, idea_id)
        match = next((v for v in versions if v.version == version), None)
        if match is None:
            raise NotFoundError(f"Version {version} not found")
        return match.text, match.verdict

    async def whatif(self, user_id: str, idea_id: str, body: WhatIfRequest) -> RunCreated:
        text, _ = await self._version(user_id, idea_id, body.version)
        summaries = await self._ideas.list_ideas(user_id)
        title = next((i.title for i in summaries if i.idea_id == idea_id), "Idea")
        profile = await self._profiles.get(user_id)
        if profile is None:
            raise ConflictError("Create your profile before starting a run")
        revised = f"{text}\n\nChange: {body.change}"[:5000]
        return await self._orchestrator.start_validate(
            user_id,
            profile.profile,
            ValidateRequest(title=title, text=revised, idea_id=idea_id),
        )

    async def challenge(
        self, user_id: str, idea_id: str, body: ChallengeRequest
    ) -> ChallengeResponse:
        _, verdict = await self._version(user_id, idea_id, body.version)
        if verdict is None:
            raise ConflictError("This version has no verdict yet")
        score = next((s for s in verdict.scores if s.dimension is body.dimension), None)
        if score is None or score.abstained:
            raise ConflictError(f"No {body.dimension.value} score to challenge")
        evidence_ids = body.evidence_ids or score.evidence_ids
        agents = self._orchestrator.agents
        check = await agents.critic.check(
            CheckRequest(
                claims=[Claim(claim_id="challenge", text=body.claim, evidence_ids=evidence_ids)],
                evidence=[],
            )
        )
        result = check.value.results[0]
        if result.supported:
            return ChallengeResponse(
                outcome=ChallengeOutcome.DEFENDED,
                explanation=f"The critic defends the claim: {result.reason}",
                updated_score=score,
                verdict=verdict,
            )
        adjusted = apply_challenge(
            verdict.scores,
            [Objection("challenge", "", body.claim, tuple(evidence_ids), body.dimension)],
        )
        updated = next(s for s in adjusted if s.dimension is body.dimension)
        if verdict.score is None:
            # A gate decided this verdict: the score change cannot move it.
            return ChallengeResponse(
                outcome=ChallengeOutcome.REMOVED,
                explanation=f"The critic removed the claim ({result.reason}). A gate "
                "decided this verdict, so it does not change.",
                updated_score=updated,
                verdict=verdict,
            )
        profile = await self._profiles.get(user_id)
        if profile is None:
            raise ConflictError("Create your profile first")
        confidences = [s.confidence for s in verdict.scores]
        mean = sum(confidences) / len(confidences) if confidences else 0.0
        coverage = max(0.0, min(1.0, (verdict.confidence - 0.7 * mean) / 0.3))
        request = VerdictRequest(
            idea_id=verdict.idea_id,
            version=verdict.version,
            run_id=verdict.run_id,
            profile=profile.profile,
            scores=adjusted,
            n_sources=max(3, round(coverage * 5)),
            n_platforms=2,
            estimated_effort_hours=0,
            weights=verdict.weights,
            thresholds=verdict.thresholds,
        )
        new = await agents.verdict_engine.whatif(EngineWhatIfRequest(base=request))
        return ChallengeResponse(
            outcome=ChallengeOutcome.REMOVED,
            explanation=f"The critic removed the claim ({result.reason}); "
            f"{body.dimension.value} drops from {score.score:g} to {updated.score:g}.",
            updated_score=updated,
            verdict=new.value,
        )
