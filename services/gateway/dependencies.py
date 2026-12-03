"""Wiring between layers: request -> DB session -> repositories -> services.

One database transaction per request (committed when the route returns,
rolled back on any error). Routes only ever receive services.
"""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from services.common.errors import NotImplementedYetError, UnauthorizedError
from services.gateway.services.auth_service import AuthService
from services.gateway.services.ideas_service import IdeasService
from services.gateway.services.profile_service import ProfileService
from services.gateway.services.revise_service import ReviseService
from services.gateway.services.runs_service import RunsService
from services.storage.database import session_scope
from services.storage.repositories import (
    IdeaRepository,
    ProfileRepository,
    RunRepository,
    UserRepository,
    VerdictRepository,
)

_bearer = HTTPBearer(auto_error=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async for session in session_scope(request.app.state.session_factory):
        yield session


def get_auth_service(request: Request, session: AsyncSession = Depends(get_session)) -> AuthService:
    return AuthService(
        UserRepository(session), request.app.state.password_hasher, request.app.state.tokens
    )


async def current_user_id(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    auth: AuthService = Depends(get_auth_service),
) -> str:
    """Authenticated user id from ``Authorization: Bearer <token>``."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise UnauthorizedError("Missing bearer token")
    return await auth.authenticate(credentials.credentials)


def get_profile_service(
    request: Request, session: AsyncSession = Depends(get_session)
) -> ProfileService:
    return ProfileService(ProfileRepository(session), request.app.state.verdict_cache)


def get_ideas_service(session: AsyncSession = Depends(get_session)) -> IdeasService:
    return IdeasService(IdeaRepository(session), VerdictRepository(session), RunRepository(session))


def get_runs_service(request: Request, session: AsyncSession = Depends(get_session)) -> RunsService:
    return RunsService(
        request.app.state.orchestrator,
        ProfileRepository(session),
        get_ideas_service(session),
    )


def get_revise_service(
    request: Request, session: AsyncSession = Depends(get_session)
) -> ReviseService:
    return ReviseService(
        request.app.state.orchestrator, ProfileRepository(session), get_ideas_service(session)
    )


def pending(feature: str) -> NotImplementedYetError:
    return NotImplementedYetError(
        f"{feature} is part of the API contract and scheduled for a later phase",
        details={"feature": feature},
    )
