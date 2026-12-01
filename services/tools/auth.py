"""API credentials live ONLY inside M5. Scouts and agents never see a key.

Keys come from environment variables (Kubernetes Secrets) named in the
config. They are added as request headers and are never logged.
"""

from __future__ import annotations

import base64
import os
import time
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass

from services.tools.config import BearerAuth, HeaderKeyAuth, RedditAppAuth


class CredentialsMissingError(Exception):
    pass


TokenRequester = Callable[[str, dict[str, str], dict[str, str]], Awaitable[dict[str, object]]]


@dataclass
class _Token:
    value: str
    expires_at: float


class AuthProvider:
    def __init__(self, env: Mapping[str, str] | None = None) -> None:
        self._env = env if env is not None else os.environ
        self._tokens: dict[str, _Token] = {}

    def _get(self, name: str) -> str | None:
        value = self._env.get(name, "").strip()
        return value or None

    async def headers(
        self,
        auth: BearerAuth | HeaderKeyAuth | RedditAppAuth | None,
        request_token: TokenRequester,
    ) -> dict[str, str]:
        if auth is None:
            return {}
        if isinstance(auth, HeaderKeyAuth):
            key = self._get(auth.token_env)
            if not key:
                if auth.required:
                    raise CredentialsMissingError(f"set {auth.token_env}")
                return {}
            return {auth.header: key}
        if isinstance(auth, BearerAuth):
            token = self._get(auth.token_env)
            if not token and auth.required:
                raise CredentialsMissingError(f"set {auth.token_env}")
            # GitHub works without a token (lower limits), so a missing one is fine there.
            return {"Authorization": f"Bearer {token}"} if token else {}
        return {"Authorization": f"Bearer {await self._reddit_token(auth, request_token)}"}

    async def _reddit_token(self, auth: RedditAppAuth, request_token: TokenRequester) -> str:
        cached = self._tokens.get(auth.token_url)
        if cached and cached.expires_at > time.monotonic() + 60:
            return cached.value
        client_id = self._get(auth.client_id_env)
        secret = self._get(auth.client_secret_env)
        if not client_id or not secret:
            raise CredentialsMissingError(
                f"set {auth.client_id_env} and {auth.client_secret_env} (Reddit app credentials)"
            )
        basic = base64.b64encode(f"{client_id}:{secret}".encode()).decode()
        payload = await request_token(
            auth.token_url,
            {"Authorization": f"Basic {basic}"},
            {"grant_type": "client_credentials"},
        )
        token = payload.get("access_token")
        if not isinstance(token, str) or not token:
            raise CredentialsMissingError("Reddit did not return an access token")
        expires_in = payload.get("expires_in")
        lifetime = float(expires_in) if isinstance(expires_in, int | float) else 3600.0
        self._tokens[auth.token_url] = _Token(token, time.monotonic() + lifetime)
        return token
