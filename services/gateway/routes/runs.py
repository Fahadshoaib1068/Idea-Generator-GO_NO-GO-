"""Discover / Validate runs, their live events, answers and approvals."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Header, Path
from fastapi.responses import StreamingResponse

from schemas.api import (
    AnswerRequest,
    ApproveRequest,
    DiscoverRequest,
    ErrorResponse,
    RunCreated,
    RunEvent,
    RunStatus,
    ValidateRequest,
)
from schemas.common import RUN_ID_PATTERN
from services.common.errors import InputRejectedError
from services.critic.guard import input_rail
from services.gateway.dependencies import current_user_id, get_runs_service
from services.gateway.services.runs_service import RunsService

router = APIRouter(tags=["runs"])
_errors: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    409: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
}
RunIdPath = Path(pattern=RUN_ID_PATTERN, examples=["run_90"])


def guard(*texts: str | None) -> None:
    """M12 input rail: the student's text is checked before any agent sees it."""
    for text in texts:
        if text:
            outcome = input_rail(text)
            if not outcome.allowed:
                raise InputRejectedError(" ".join(outcome.reasons))


@router.post("/discover", response_model=RunCreated, status_code=202, responses=_errors)
async def start_discover(
    body: DiscoverRequest,
    user_id: str = Depends(current_user_id),
    service: RunsService = Depends(get_runs_service),
) -> RunCreated:
    guard(body.niche)
    return await service.discover(user_id, body)


@router.post("/validate", response_model=RunCreated, status_code=202, responses=_errors)
async def start_validate(
    body: ValidateRequest,
    user_id: str = Depends(current_user_id),
    service: RunsService = Depends(get_runs_service),
) -> RunCreated:
    guard(body.title, body.text)
    return await service.validate(user_id, body)


@router.get("/runs/{run_id}", response_model=RunStatus, responses=_errors)
async def get_run(
    run_id: str = RunIdPath,
    user_id: str = Depends(current_user_id),
    service: RunsService = Depends(get_runs_service),
) -> RunStatus:
    return await service.status(user_id, run_id)


def _sse(event: RunEvent) -> str:
    return f"id: {event.seq}\nevent: {event.type.value}\ndata: {event.model_dump_json()}\n\n"


@router.get(
    "/runs/{run_id}/events",
    responses={
        **_errors,
        200: {
            "description": (
                "Server-Sent Events. Each message: `id` = seq, `event` = RunEvent.type, "
                "`data` = RunEvent JSON. Replays history (after Last-Event-ID), then "
                "streams until the run finishes or pauses for the user."
            ),
            "content": {"text/event-stream": {}},
        },
    },
)
async def stream_run_events(
    run_id: str = RunIdPath,
    last_event_id: int | None = Header(default=None, alias="Last-Event-ID"),
    user_id: str = Depends(current_user_id),
    service: RunsService = Depends(get_runs_service),
) -> StreamingResponse:
    events = await service.events(user_id, run_id, -1 if last_event_id is None else last_event_id)

    async def body() -> AsyncIterator[str]:
        async for event in events:
            yield _sse(event)

    return StreamingResponse(
        body(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/runs/{run_id}/answer", response_model=RunStatus, responses=_errors)
async def answer_question(
    body: AnswerRequest,
    run_id: str = RunIdPath,
    user_id: str = Depends(current_user_id),
    service: RunsService = Depends(get_runs_service),
) -> RunStatus:
    guard(body.answer)
    return await service.answer(user_id, run_id, body)


@router.post("/runs/{run_id}/approve", response_model=RunStatus, responses=_errors)
async def approve_step(
    body: ApproveRequest,
    run_id: str = RunIdPath,
    user_id: str = Depends(current_user_id),
    service: RunsService = Depends(get_runs_service),
) -> RunStatus:
    return await service.approve(user_id, run_id, body)
