from __future__ import annotations

from fastapi import APIRouter, Depends

from schemas.api import ErrorResponse, ProfileUpdate
from schemas.profile import StudentProfile
from services.gateway.dependencies import current_user_id, get_profile_service
from services.gateway.services.profile_service import ProfileService

router = APIRouter(prefix="/profile", tags=["profile"])
_errors: dict[int | str, dict[str, object]] = {
    401: {"model": ErrorResponse},
    404: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    501: {"model": ErrorResponse},
}


@router.get("", response_model=StudentProfile, responses=_errors)
async def get_profile(
    user_id: str = Depends(current_user_id),
    service: ProfileService = Depends(get_profile_service),
) -> StudentProfile:
    return await service.get_profile(user_id)


@router.put("", response_model=StudentProfile, responses=_errors)
async def put_profile(
    body: ProfileUpdate,
    user_id: str = Depends(current_user_id),
    service: ProfileService = Depends(get_profile_service),
) -> StudentProfile:
    return await service.update_profile(user_id, body)
