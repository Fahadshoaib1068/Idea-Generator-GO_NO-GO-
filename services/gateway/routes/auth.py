from __future__ import annotations

from fastapi import APIRouter

from schemas.api import ErrorResponse, LoginRequest, RegisterRequest, TokenResponse
from services.gateway.dependencies import pending

router = APIRouter(prefix="/auth", tags=["auth"])
_errors: dict[int | str, dict[str, object]] = {
    422: {"model": ErrorResponse},
    501: {"model": ErrorResponse},
}


@router.post("/register", response_model=TokenResponse, status_code=201, responses=_errors)
async def register(body: RegisterRequest) -> TokenResponse:
    raise pending("POST /auth/register")


@router.post("/login", response_model=TokenResponse, responses=_errors)
async def login(body: LoginRequest) -> TokenResponse:
    raise pending("POST /auth/login")
