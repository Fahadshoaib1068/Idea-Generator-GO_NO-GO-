"""Repository layer: storage only, no business rules.

The Postgres implementation arrives with M2. Until then the in-memory version
lets the service layer be tested without any infrastructure.
"""

from __future__ import annotations

from typing import Protocol

from schemas.profile import StudentProfile


class ProfileRepository(Protocol):
    async def get(self, user_id: str) -> StudentProfile | None: ...

    async def save(self, profile: StudentProfile) -> StudentProfile: ...


class InMemoryProfileRepository:
    def __init__(self) -> None:
        self._rows: dict[str, StudentProfile] = {}

    async def get(self, user_id: str) -> StudentProfile | None:
        profile = self._rows.get(user_id)
        return profile.model_copy(deep=True) if profile else None

    async def save(self, profile: StudentProfile) -> StudentProfile:
        self._rows[profile.user_id] = profile.model_copy(deep=True)
        return profile
