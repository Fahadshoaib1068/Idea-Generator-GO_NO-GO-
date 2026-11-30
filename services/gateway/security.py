"""Password hashing (Argon2id) and access tokens (signed JWT, HS256).

- Passwords: Argon2id via argon2-cffi with its current recommended parameters.
  Only the hash is stored. Hashes made with older parameters are upgraded on
  the next successful login.
- Tokens: short-lived JWTs signed with ``JWT_SECRET``. Claims: ``sub`` (user id),
  ``iat``, ``exp``, ``iss``, ``aud`` and ``typ=access``. All are verified.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher as _Argon2Hasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from schemas.common import USER_ID_PATTERN


class PasswordHasher:
    def __init__(self) -> None:
        self._hasher = _Argon2Hasher()
        # Used to spend the same time on unknown emails as on wrong passwords.
        self._dummy_hash = self._hasher.hash("timing-equaliser-not-a-real-password")

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, password_hash: str, password: str) -> bool:
        try:
            return self._hasher.verify(password_hash, password)
        except (VerifyMismatchError, VerificationError, InvalidHashError):
            return False

    def verify_dummy(self, password: str) -> None:
        self.verify(self._dummy_hash, password)

    def needs_rehash(self, password_hash: str) -> bool:
        return self._hasher.check_needs_rehash(password_hash)


class InvalidTokenError(Exception):
    pass


@dataclass(frozen=True)
class IssuedToken:
    token: str
    expires_in: int


class TokenService:
    algorithm = "HS256"
    audience = "idea-validator-api"

    def __init__(self, secret: str, expires_minutes: int, issuer: str = "idea-validator") -> None:
        if len(secret) < 32:
            raise ValueError("JWT secret must be at least 32 characters")
        self._secret = secret
        self._ttl = timedelta(minutes=expires_minutes)
        self._issuer = issuer

    def issue(self, user_id: str, now: datetime | None = None) -> IssuedToken:
        now = now or datetime.now(UTC)
        claims = {
            "sub": user_id,
            "iat": int(now.timestamp()),
            "exp": int((now + self._ttl).timestamp()),
            "iss": self._issuer,
            "aud": self.audience,
            "typ": "access",
        }
        token = jwt.encode(claims, self._secret, algorithm=self.algorithm)
        return IssuedToken(token=token, expires_in=int(self._ttl.total_seconds()))

    def verify(self, token: str) -> str:
        """Return the user id, or raise ``InvalidTokenError``."""
        try:
            claims = jwt.decode(
                token,
                self._secret,
                algorithms=[self.algorithm],  # never accept "none" or other algorithms
                audience=self.audience,
                issuer=self._issuer,
                options={"require": ["sub", "exp", "iat", "iss", "aud"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidTokenError(str(exc)) from exc
        subject = claims.get("sub")
        if claims.get("typ") != "access" or not isinstance(subject, str):
            raise InvalidTokenError("not an access token")
        if not re.fullmatch(USER_ID_PATTERN, subject):
            raise InvalidTokenError("malformed subject")
        return subject
