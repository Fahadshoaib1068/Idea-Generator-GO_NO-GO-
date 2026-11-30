"""Idea history, versions, comparison, challenge and what-if."""

from __future__ import annotations

from fastapi import APIRouter, Path, Query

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
from services.gateway.dependencies import pending

router = APIRouter(tags=["ideas"])
_errors: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    501: {"model": ErrorResponse},
}
IdeaIdPath = Path(pattern=IDEA_ID_PATTERN, examples=["idea_5"])


@router.get("/ideas", response_model=list[IdeaSummary], responses=_errors)
async def list_ideas() -> list[IdeaSummary]:
    raise pending("GET /ideas")


@router.get("/ideas/{idea_id}/versions", response_model=list[IdeaVersion], responses=_errors)
async def list_versions(idea_id: str = IdeaIdPath) -> list[IdeaVersion]:
    raise pending("GET /ideas/{id}/versions")


@router.post("/ideas/{idea_id}/challenge", response_model=ChallengeResponse, responses=_errors)
async def challenge_claim(body: ChallengeRequest, idea_id: str = IdeaIdPath) -> ChallengeResponse:
    raise pending("POST /ideas/{id}/challenge")


@router.post(
    "/ideas/{idea_id}/whatif", response_model=RunCreated, status_code=202, responses=_errors
)
async def apply_whatif(body: WhatIfRequest, idea_id: str = IdeaIdPath) -> RunCreated:
    raise pending("POST /ideas/{id}/whatif")


@router.get("/compare", response_model=CompareResponse, responses=_errors)
async def compare_ideas(
    a: str = Query(pattern=IDEA_ID_PATTERN), b: str = Query(pattern=IDEA_ID_PATTERN)
) -> CompareResponse:
    raise pending("GET /compare")
