"""Idea history, versions, comparison, challenge and what-if."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query

from schemas.api import (
    ChallengeRequest,
    ChallengeResponse,
    CompareResponse,
    ErrorResponse,
    IdeaSummary,
    IdeaVersion,
    RunCreated,
    WhatIfRequest,
)
from schemas.common import IDEA_ID_PATTERN
from services.gateway.dependencies import current_user_id, get_ideas_service, get_revise_service
from services.gateway.routes.runs import guard
from services.gateway.services.ideas_service import IdeasService
from services.gateway.services.revise_service import ReviseService

router = APIRouter(tags=["ideas"])
_errors: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    501: {"model": ErrorResponse},
}
IdeaIdPath = Path(pattern=IDEA_ID_PATTERN, examples=["idea_5"])


@router.get("/ideas", response_model=list[IdeaSummary], responses=_errors)
async def list_ideas(
    user_id: str = Depends(current_user_id),
    service: IdeasService = Depends(get_ideas_service),
) -> list[IdeaSummary]:
    return await service.list_ideas(user_id)


@router.get("/ideas/{idea_id}/versions", response_model=list[IdeaVersion], responses=_errors)
async def list_versions(
    idea_id: str = IdeaIdPath,
    user_id: str = Depends(current_user_id),
    service: IdeasService = Depends(get_ideas_service),
) -> list[IdeaVersion]:
    return await service.list_versions(user_id, idea_id)


@router.post("/ideas/{idea_id}/challenge", response_model=ChallengeResponse, responses=_errors)
async def challenge_claim(
    body: ChallengeRequest,
    idea_id: str = IdeaIdPath,
    user_id: str = Depends(current_user_id),
    service: ReviseService = Depends(get_revise_service),
) -> ChallengeResponse:
    guard(body.claim)
    return await service.challenge(user_id, idea_id, body)


@router.post(
    "/ideas/{idea_id}/whatif", response_model=RunCreated, status_code=202, responses=_errors
)
async def apply_whatif(
    body: WhatIfRequest,
    idea_id: str = IdeaIdPath,
    user_id: str = Depends(current_user_id),
    service: ReviseService = Depends(get_revise_service),
) -> RunCreated:
    guard(body.change)
    return await service.whatif(user_id, idea_id, body)


@router.get("/compare", response_model=CompareResponse, responses=_errors)
async def compare_ideas(
    a: str = Query(pattern=IDEA_ID_PATTERN),
    b: str = Query(pattern=IDEA_ID_PATTERN),
    user_id: str = Depends(current_user_id),
    service: IdeasService = Depends(get_ideas_service),
) -> CompareResponse:
    return await service.compare(user_id, a, b)
