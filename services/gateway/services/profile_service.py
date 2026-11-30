"""Service layer: business rules for profiles. Knows nothing about HTTP or SQL."""

from __future__ import annotations

from schemas.api import ProfileUpdate
from schemas.profile import StudentProfile
from services.common.errors import NotFoundError
from services.storage.cache import VerdictCache
from services.storage.repositories import ProfileRepository


class ProfileService:
    def __init__(self, repository: ProfileRepository, verdict_cache: VerdictCache) -> None:
        self._repository = repository
        self._verdict_cache = verdict_cache

    async def get_profile(self, user_id: str) -> StudentProfile:
        record = await self._repository.get(user_id)
        if record is None:
            raise NotFoundError("Profile not found")
        return record.profile

    async def update_profile(self, user_id: str, update: ProfileUpdate) -> StudentProfile:
        # The id always comes from the authenticated user, never from the body.
        profile = StudentProfile.model_validate({**update.model_dump(), "user_id": user_id})
        before = await self._repository.get(user_id)
        record = await self._repository.upsert(profile)
        if before is not None and record.version != before.version:
            # The new profile version already makes old keys unreachable; deleting
            # them frees memory straight away instead of waiting for the TTL.
            await self._verdict_cache.invalidate_user(user_id)
        return record.profile
