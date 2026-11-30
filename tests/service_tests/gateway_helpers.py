"""Shared helpers for gateway tests (imported by conftest and test modules)."""

from __future__ import annotations

from pydantic import SecretStr

from services.gateway.config import GatewaySettings

TEST_SECRET = "test-secret-that-is-at-least-32-characters-long"


def gateway_settings(**overrides: object) -> GatewaySettings:
    """Settings for tests: in-memory SQLite, in-memory cache, fixed JWT secret.
    Built with ``model_validate`` so no environment variable or .env leaks in."""
    values: dict[str, object] = {
        "environment": "test",
        "database_url": SecretStr("sqlite+aiosqlite:///:memory:"),
        "jwt_secret": SecretStr(TEST_SECRET),
        "redis_url": None,
        "log_json": False,
    }
    values.update(overrides)
    return GatewaySettings.model_validate(values)
