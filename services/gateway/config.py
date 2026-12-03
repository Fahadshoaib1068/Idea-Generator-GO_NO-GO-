from __future__ import annotations

import logging
import secrets

from pydantic import Field, SecretStr, ValidationInfo, field_validator, model_validator

from services.common.config import Environment, ServiceSettings

logger = logging.getLogger(__name__)

# A local SQLite file: zero infrastructure, real separate connections (background
# runs and requests use the database at the same time). Production: PostgreSQL.
DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///./local-dev.db"


class GatewaySettings(ServiceSettings):
    service_name: str = "gateway"
    gateway_rate_limit_per_minute: int = Field(default=60, ge=1)
    gateway_cors_origins: str = "http://localhost:5173"
    # Upstream addresses are set at runtime (ConfigMap); never hard-coded in the image.
    orchestrator_url: str = "http://orchestrator:8000"

    # --- M2 storage ----------------------------------------------------------
    # Production: postgresql+asyncpg://user:pass@host:5432/db (from a Secret).
    # Default is a local SQLite file (git-ignored) so the gateway starts with no
    # infrastructure. In-memory SQLite is NOT supported for the gateway: it has a
    # single shared connection, which breaks concurrent runs.
    database_url: SecretStr = SecretStr(DEFAULT_DATABASE_URL)
    # Create tables at startup. Only for SQLite development; PostgreSQL uses Alembic.
    db_auto_create: bool = True
    # Unset means a process-local in-memory cache (development only).
    redis_url: SecretStr | None = None
    verdict_cache_ttl_seconds: int = Field(default=86_400, ge=1)
    retrieval_cache_ttl_seconds: int = Field(default=3_600, ge=1)

    # --- M3 orchestrator (runs in the gateway process for now) -------------------
    run_budget_usd: float = Field(default=0.05, gt=0)
    run_budget_tokens: int = Field(default=50_000, ge=1)
    run_budget_steps: int = Field(default=60, ge=1)
    run_budget_pages: int = Field(default=40, ge=1)
    agent_timeout_seconds: float = Field(default=10.0, gt=0)
    agent_max_attempts: int = Field(default=3, ge=1, le=10)
    agent_retry_backoff_seconds: float = Field(default=0.2, ge=0)
    # Phase 4: real on-demand scouting (M4 via M5) as the Validate deep search.
    # Off by default so local runs and tests never touch the internet.
    scouts_enabled: bool = False
    # Phase 5: Validate evidence search through the M6 knowledge base at KB_URL.
    # Off by default so tests and laptop runs keep the mock search.
    kb_enabled: bool = False
    kb_url: str = "http://kb:8000"
    # Hybrid search with reranking is CPU-bound: a slow node needs more than 15 s.
    kb_timeout_seconds: float = Field(default=15.0, gt=0)
    # Phase 6: Discover niches from M7 and the debate agents from M8.
    analyst_enabled: bool = False
    analyst_url: str = "http://analyst:8000"
    ideation_enabled: bool = False
    ideation_url: str = "http://ideation:8000"
    # Phase 7: Validate scorers from M9 (which call M10).
    validators_enabled: bool = False
    validators_url: str = "http://validators:8000"
    # Phase 8: the real M11 engine (in-process when VERDICT_URL is empty), M12, M13.
    verdict_enabled: bool = False
    verdict_url: str = ""
    critic_enabled: bool = False
    critic_url: str = "http://critic:8000"
    agentops_url: str = ""
    # Without AGENTOPS_URL, traces go to this directory (empty = not exported).
    traces_dir: str = ""

    # --- Auth ------------------------------------------------------------------
    jwt_secret: SecretStr | None = None
    jwt_expires_minutes: int = Field(default=60, ge=1, le=24 * 60)
    jwt_issuer: str = "idea-validator"

    @field_validator("database_url", "redis_url", "jwt_secret", mode="before")
    @classmethod
    def _empty_means_unset(cls, value: object, info: ValidationInfo) -> object:
        # `NAME=` in a .env file means "not set", not "empty string".
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if isinstance(raw, str) and not raw.strip():
            return DEFAULT_DATABASE_URL if info.field_name == "database_url" else None
        return value

    @model_validator(mode="after")
    def _production_requirements(self) -> GatewaySettings:
        url = self.database_url.get_secret_value()
        if self.environment is Environment.PRODUCTION:
            problems = []
            if not url.startswith("postgresql"):
                problems.append("DATABASE_URL must point to PostgreSQL")
            if self.redis_url is None:
                problems.append("REDIS_URL must be set")
            if self.jwt_secret is None or len(self.jwt_secret.get_secret_value()) < 32:
                problems.append("JWT_SECRET must be set (32+ characters)")
            if self.db_auto_create:
                problems.append("DB_AUTO_CREATE must be false (use Alembic migrations)")
            if problems:
                raise ValueError("; ".join(problems))
        return self

    def resolved_jwt_secret(self) -> str:
        if self.jwt_secret is not None:
            return self.jwt_secret.get_secret_value()
        # Development / test only (production is rejected above): tokens stop
        # working when the process restarts.
        logger.warning("JWT_SECRET not set; using an ephemeral random secret")
        return secrets.token_urlsafe(48)
