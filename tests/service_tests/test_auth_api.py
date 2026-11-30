from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from fastapi.testclient import TestClient

from services.gateway.security import TokenService

API = "/api/v1"
PASSWORD = "correct horse battery"


def register(api: TestClient, email: str = "student@example.com") -> dict[str, object]:
    response = api.post(f"{API}/auth/register", json={"email": email, "password": PASSWORD})
    assert response.status_code == 201, response.text
    body: dict[str, object] = response.json()
    return body


def auth(token: object) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


class TestRegister:
    def test_returns_a_working_token(self, api: TestClient) -> None:
        body = register(api)
        assert body["token_type"] == "bearer"
        assert str(body["user_id"]).startswith("u_")
        assert body["expires_in"] == 3600
        # The token works on a protected endpoint (404: no profile yet).
        response = api.get(f"{API}/profile", headers=auth(body["access_token"]))
        assert response.status_code == 404

    def test_duplicate_email_is_409_case_insensitive(self, api: TestClient) -> None:
        register(api, "student@example.com")
        response = api.post(
            f"{API}/auth/register", json={"email": "Student@Example.com", "password": PASSWORD}
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "conflict"

    @pytest.mark.parametrize(
        "body",
        [
            {"email": "not-an-email", "password": PASSWORD},
            {"email": "a@example.com", "password": "short"},
            {"email": "a@example.com"},
            {"email": "a@example.com", "password": PASSWORD, "role": "admin"},
        ],
    )
    def test_invalid_input_is_422(self, api: TestClient, body: dict[str, str]) -> None:
        assert api.post(f"{API}/auth/register", json=body).status_code == 422


class TestLogin:
    def test_success(self, api: TestClient) -> None:
        registered = register(api)
        response = api.post(
            f"{API}/auth/login", json={"email": "STUDENT@example.com", "password": PASSWORD}
        )
        assert response.status_code == 200
        assert response.json()["user_id"] == registered["user_id"]

    @pytest.mark.parametrize(
        "body",
        [
            {"email": "student@example.com", "password": "wrong password"},
            {"email": "nobody@example.com", "password": PASSWORD},
        ],
    )
    def test_failures_are_401_with_one_message(self, api: TestClient, body: dict[str, str]) -> None:
        register(api)
        response = api.post(f"{API}/auth/login", json=body)
        assert response.status_code == 401
        assert response.json()["error"]["message"] == "Invalid email or password"
        assert response.headers["WWW-Authenticate"] == "Bearer"


class TestTokens:
    def _status(self, api: TestClient, token: str) -> int:
        return api.get(f"{API}/profile", headers=auth(token)).status_code

    def test_garbage_token(self, api: TestClient) -> None:
        assert self._status(api, "not.a.jwt") == 401

    def test_expired_token(self, api: TestClient) -> None:
        user_id = str(register(api)["user_id"])
        old = api.app.state.tokens.issue(user_id, now=datetime.now(UTC) - timedelta(hours=1))
        assert self._status(api, old.token) == 401

    def test_token_signed_with_another_secret(self, api: TestClient) -> None:
        user_id = str(register(api)["user_id"])
        forged = TokenService("x" * 40, expires_minutes=5).issue(user_id)
        assert self._status(api, forged.token) == 401

    def test_unsigned_token_rejected(self, api: TestClient) -> None:
        user_id = str(register(api)["user_id"])
        now = int(datetime.now(UTC).timestamp())
        claims = {
            "sub": user_id,
            "iat": now,
            "exp": now + 600,
            "iss": "idea-validator",
            "aud": TokenService.audience,
            "typ": "access",
        }
        unsigned = jwt.encode(claims, key=None, algorithm="none")
        assert self._status(api, unsigned) == 401

    def test_token_for_unknown_user(self, api: TestClient) -> None:
        token = api.app.state.tokens.issue("u_doesnotexist").token
        assert self._status(api, token) == 401

    def test_wrong_scheme(self, api: TestClient) -> None:
        token = register(api)["access_token"]
        response = api.get(f"{API}/profile", headers={"Authorization": f"Basic {token}"})
        assert response.status_code == 401
