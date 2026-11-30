"""Discover / Validate runs, their live events, answers and approvals."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path

from schemas.api import (
    AnswerRequest,
    ApproveRequest,
    DiscoverRequest,
    ErrorResponse,
    RunCreated,
    RunStatus,
    ValidateRequest,
)
from schemas.common import RUN_ID_PATTERN
from services.gateway.dependencies import current_user_id, get_ideas_service, pending
from services.gateway.services.ideas_service import IdeasService

router = APIRouter(tags=["runs"])
_errors: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    501: {"model": ErrorResponse},
}
RunIdPath = Path(pattern=RUN_ID_PATTERN, examples=["run_90"])


@router.post("/discover", response_model=RunCreated, status_code=202, responses=_errors)
async def start_discover(body: DiscoverRequest) -> RunCreated:
    raise pending("POST /discover")


@router.post("/validate", response_model=RunCreated, status_code=202, responses=_errors)
async def start_validate(body: ValidateRequest) -> RunCreated:
    raise pending("POST /validate")


@router.get("/runs/{run_id}", response_model=RunStatus, responses=_errors)
async def get_run(
    run_id: str = RunIdPath,
    user_id: str = Depends(current_user_id),
    service: IdeasService = Depends(get_ideas_service),
) -> RunStatus:
    return await service.get_run(user_id, run_id)


@router.get(
    "/runs/{run_id}/events",
    responses={
        **_errors,
        200: {"description": "Server-Sent Events stream of RunEvent JSON objects"},
    },
)
async def stream_run_events(run_id: str = RunIdPath) -> None:
    raise pending("GET /runs/{id}/events")


@router.post("/runs/{run_id}/answer", response_model=RunStatus, responses=_errors)
async def answer_question(body: AnswerRequest, run_id: str = RunIdPath) -> RunStatus:
    raise pending("POST /runs/{id}/answer")


@router.post("/runs/{run_id}/approve", response_model=RunStatus, responses=_errors)
async def approve_step(body: ApproveRequest, run_id: str = RunIdPath) -> RunStatus:
    raise pending("POST /runs/{id}/approve")
