"""Shared helpers for gateway tests (imported by conftest and test modules)."""

from __future__ import annotations

import tempfile
from pathlib import Path

from pydantic import SecretStr

from services.gateway.config import GatewaySettings

TEST_SECRET = "test-secret-that-is-at-least-32-characters-long"


def temp_sqlite_url() -> str:
    """A fresh SQLite file per app. A file (not :memory:) gives each session its
    own connection, like PostgreSQL, so background runs and requests can overlap."""
    path = Path(tempfile.mkdtemp(prefix="idea-validator-test-")) / "gateway.db"
    return f"sqlite+aiosqlite:///{path.as_posix()}"


def gateway_settings(**overrides: object) -> GatewaySettings:
    """Settings for tests: temporary SQLite file, in-memory cache, fixed JWT secret,
    fast agent retries. Built with ``model_validate`` so no environment variable or
    .env leaks in."""
    values: dict[str, object] = {
        "environment": "test",
        "database_url": SecretStr(temp_sqlite_url()),
        "jwt_secret": SecretStr(TEST_SECRET),
        "redis_url": None,
        "log_json": False,
        "agent_timeout_seconds": 2.0,
        "agent_retry_backoff_seconds": 0.0,
    }
    values.update(overrides)
    return GatewaySettings.model_validate(values)
