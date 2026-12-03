from __future__ import annotations

from fastapi import APIRouter, Depends

from schemas.api import ErrorResponse, LoginRequest, RegisterRequest, TokenResponse
from services.gateway.dependencies import get_auth_service
from services.gateway.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=201,
    responses={409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
async def register(
    body: RegisterRequest, service: AuthService = Depends(get_auth_service)
) -> TokenResponse:
    return await service.register(body)


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={401: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
async def login(
    body: LoginRequest, service: AuthService = Depends(get_auth_service)
) -> TokenResponse:
    return await service.login(body)
