"""Wiring between layers. Routes ask for services; services get repositories."""

from __future__ import annotations

from fastapi import Request

from services.common.errors import NotImplementedYetError
from services.gateway.services.profile_service import ProfileService


def get_profile_service(request: Request) -> ProfileService:
    service: ProfileService = request.app.state.profile_service
    return service


def current_user_id() -> str:
    """Authenticated user id from the bearer token (implemented with M1 auth)."""
    raise NotImplementedYetError("Authentication is scheduled for a later phase")


def pending(feature: str) -> NotImplementedYetError:
    return NotImplementedYetError(
        f"{feature} is part of the API contract and scheduled for a later phase",
        details={"feature": feature},
    )
