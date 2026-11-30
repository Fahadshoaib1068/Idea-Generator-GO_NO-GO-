"""Service layer: business rules for profiles. Knows nothing about HTTP."""

from __future__ import annotations

from schemas.api import ProfileUpdate
from schemas.profile import StudentProfile
from services.common.errors import NotFoundError
from services.gateway.repositories.profile_repository import ProfileRepository


class ProfileService:
    def __init__(self, repository: ProfileRepository) -> None:
        self._repository = repository

    async def get_profile(self, user_id: str) -> StudentProfile:
        profile = await self._repository.get(user_id)
        if profile is None:
            raise NotFoundError("Profile not found", details={"user_id": user_id})
        return profile

    async def update_profile(self, user_id: str, update: ProfileUpdate) -> StudentProfile:
        # The id always comes from the authenticated user, never from the body.
        profile = StudentProfile.model_validate({**update.model_dump(), "user_id": user_id})
        return await self._repository.save(profile)
