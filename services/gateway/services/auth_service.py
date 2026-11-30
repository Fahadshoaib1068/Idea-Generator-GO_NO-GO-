"""Registration and login rules. No HTTP, no SQL."""

from __future__ import annotations

from schemas.api import LoginRequest, RegisterRequest, TokenResponse
from services.common.errors import ConflictError, UnauthorizedError
from services.gateway.security import InvalidTokenError, PasswordHasher, TokenService
from services.storage.repositories import DuplicateError, UserRepository

INVALID_CREDENTIALS = "Invalid email or password"


class AuthService:
    def __init__(self, users: UserRepository, hasher: PasswordHasher, tokens: TokenService) -> None:
        self._users = users
        self._hasher = hasher
        self._tokens = tokens

    def _token_response(self, user_id: str) -> TokenResponse:
        issued = self._tokens.issue(user_id)
        return TokenResponse(
            access_token=issued.token, expires_in=issued.expires_in, user_id=user_id
        )

    async def register(self, body: RegisterRequest) -> TokenResponse:
        email = str(body.email).lower()
        if await self._users.get_by_email(email) is not None:
            raise ConflictError("An account with this email already exists")
        try:
            user = await self._users.create(email, self._hasher.hash(body.password))
        except DuplicateError as exc:  # lost a race with a concurrent registration
            raise ConflictError("An account with this email already exists") from exc
        return self._token_response(user.id)

    async def login(self, body: LoginRequest) -> TokenResponse:
        user = await self._users.get_by_email(str(body.email))
        if user is None:
            # Same work and the same message as a wrong password: no account enumeration.
            self._hasher.verify_dummy(body.password)
            raise UnauthorizedError(INVALID_CREDENTIALS)
        if not self._hasher.verify(user.password_hash, body.password):
            raise UnauthorizedError(INVALID_CREDENTIALS)
        if self._hasher.needs_rehash(user.password_hash):
            await self._users.update_password_hash(user.id, self._hasher.hash(body.password))
        return self._token_response(user.id)

    async def authenticate(self, token: str) -> str:
        """Return the user id for a valid token whose user still exists."""
        try:
            user_id = self._tokens.verify(token)
        except InvalidTokenError as exc:
            raise UnauthorizedError("Invalid or expired token") from exc
        if await self._users.get(user_id) is None:
            raise UnauthorizedError("Invalid or expired token")
        return user_id
