from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from gateway_helpers import gateway_settings
from pydantic import SecretStr, ValidationError

from services.gateway.config import DEFAULT_DATABASE_URL, GatewaySettings
from services.gateway.main import create_gateway_app
from services.gateway.security import InvalidTokenError, PasswordHasher, TokenService


class TestPasswordHasher:
    def test_hash_is_argon2id_and_never_the_password(self) -> None:
        hasher = PasswordHasher()
        digest = hasher.hash("s3cret-password")
        assert digest.startswith("$argon2id$")
        assert "s3cret-password" not in digest
        assert hasher.hash("s3cret-password") != digest, "salted: same input, new hash"

    def test_verify(self) -> None:
        hasher = PasswordHasher()
        digest = hasher.hash("s3cret-password")
        assert hasher.verify(digest, "s3cret-password")
        assert not hasher.verify(digest, "wrong")
        assert not hasher.verify("not-a-hash", "s3cret-password")
        assert not hasher.needs_rehash(digest)


class TestTokenService:
    def test_round_trip(self) -> None:
        tokens = TokenService("k" * 32, expires_minutes=10)
        issued = tokens.issue("u_abc")
        assert issued.expires_in == 600
        assert tokens.verify(issued.token) == "u_abc"

    def test_tampered_token_rejected(self) -> None:
        tokens = TokenService("k" * 32, expires_minutes=10)
        token = tokens.issue("u_abc").token
        tampered = token[:-2] + ("AA" if not token.endswith("AA") else "BB")
        with pytest.raises(InvalidTokenError):
            tokens.verify(tampered)

    def test_other_issuer_rejected(self) -> None:
        token = TokenService("k" * 32, 10, issuer="someone-else").issue("u_abc").token
        with pytest.raises(InvalidTokenError):
            TokenService("k" * 32, 10).verify(token)

    def test_short_secret_refused(self) -> None:
        with pytest.raises(ValueError, match="32"):
            TokenService("short", expires_minutes=10)


class TestSettings:
    def test_production_requires_real_infrastructure(self) -> None:
        with pytest.raises(ValidationError) as excinfo:
            gateway_settings(environment="production", jwt_secret=None)
        message = str(excinfo.value)
        for expected in ("PostgreSQL", "REDIS_URL", "JWT_SECRET", "DB_AUTO_CREATE"):
            assert expected in message

    def test_valid_production_settings(self) -> None:
        settings = gateway_settings(
            environment="production",
            database_url=SecretStr("postgresql+asyncpg://app:pw@postgres:5432/idea_validator"),
            redis_url=SecretStr("redis://redis:6379/0"),
            jwt_secret=SecretStr("p" * 40),
            db_auto_create=False,
        )
        assert settings.resolved_jwt_secret() == "p" * 40

    def test_empty_env_values_mean_unset(self, monkeypatch: pytest.MonkeyPatch) -> None:
        # Mirrors copying .env.example unchanged: `NAME=` lines.
        for name in ("DATABASE_URL", "REDIS_URL", "JWT_SECRET"):
            monkeypatch.setenv(name, "")
        settings = GatewaySettings(_env_file=None)
        assert settings.database_url.get_secret_value() == DEFAULT_DATABASE_URL
        assert settings.redis_url is None
        assert settings.jwt_secret is None
        assert len(settings.resolved_jwt_secret()) >= 32

    def test_secrets_are_masked(self) -> None:
        settings = gateway_settings()
        assert "test-secret" not in repr(settings)


class TestReadiness:
    def test_ready_checks_database_and_cache(self, api: TestClient) -> None:
        body = api.get("/ready").json()
        assert body["status"] == "ok"
        assert body["checks"] == {"database": "ok", "cache": "ok"}

    def test_unreachable_database_makes_ready_503_but_health_200(self, tmp_path: object) -> None:
        settings = gateway_settings(
            database_url=SecretStr("sqlite+aiosqlite:///Z:/no/such/dir/x.db"), db_auto_create=False
        )
        with TestClient(create_gateway_app(settings)) as client:
            ready = client.get("/ready")
            assert ready.status_code == 503
            assert ready.json()["checks"]["database"] == "unavailable"
            assert client.get("/health").status_code == 200
