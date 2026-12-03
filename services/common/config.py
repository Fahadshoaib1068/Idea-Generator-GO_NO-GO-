"""Settings read from environment variables (or a local .env file).

Kubernetes supplies the same names through ConfigMaps and Secrets, so no
address or secret is ever hard-coded in an image (Guide Section 4.3).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Environment(StrEnum):
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class ServiceSettings(BaseSettings):
    """Settings every service shares. Services subclass this for their own."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    service_name: str = Field(default="service", min_length=1)
    service_version: str = Field(default="0.1.0", min_length=1)
    environment: Environment = Environment.DEVELOPMENT
    log_level: str = Field(default="INFO", pattern=r"^(DEBUG|INFO|WARNING|ERROR|CRITICAL)$")
    log_json: bool = True
    api_prefix: str = Field(default="/api/v1", pattern=r"^/api/v\d+$")
