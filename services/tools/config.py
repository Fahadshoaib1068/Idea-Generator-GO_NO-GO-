"""M5 configuration: the domain allow-list and fetch limits.

Loaded from ``config/tool-layer.json`` (path overridable with ``TOOL_LAYER_CONFIG``),
which becomes a ConfigMap on Kubernetes. Code never hard-codes a domain.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from schemas.common import Source

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "tool-layer.json"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BearerAuth(_Strict):
    type: Literal["bearer"]
    token_env: str
    required: bool = Field(
        default=False, description="True: refuse the request when the token is not set"
    )


class HeaderKeyAuth(_Strict):
    """An API key sent in a named header (Gemini: ``x-goog-api-key``)."""

    type: Literal["header"]
    header: str
    token_env: str
    required: bool = True


class RedditAppAuth(_Strict):
    type: Literal["reddit_app"]
    client_id_env: str
    client_secret_env: str
    token_url: str


class DomainRule(_Strict):
    # Data sources name their card platform; model APIs set purpose "model" instead.
    source: Source | None = None
    purpose: Literal["source", "model"] = "source"
    min_interval_seconds: float = Field(default=1.0, ge=0)
    robots: bool = True
    internal_only: bool = Field(
        default=False, description="Only M5 itself may call it (e.g. an OAuth token endpoint)"
    )
    max_retry_after_seconds: float | None = Field(
        default=None,
        ge=0,
        description="Per-host cap on waiting for 429 Retry-After (model APIs: fail fast to rules)",
    )
    allow_post: bool = Field(
        default=False,
        description="Allow POST with a JSON body (GraphQL APIs such as Product Hunt)",
    )
    auth: BearerAuth | HeaderKeyAuth | RedditAppAuth | None = Field(
        default=None, discriminator="type"
    )
    note: str = ""

    @model_validator(mode="after")
    def _source_for_source_hosts(self) -> DomainRule:
        if self.purpose == "source" and self.source is None:
            raise ValueError("a source host must name its source")
        return self


class ToolLayerConfig(_Strict):
    version: str
    user_agent: str = Field(min_length=10)
    require_https: bool = True
    timeout_seconds: float = Field(default=10.0, gt=0)
    max_response_bytes: int = Field(default=2_000_000, gt=0)
    max_redirects: int = Field(default=3, ge=0, le=10)
    max_retries: int = Field(default=2, ge=0, le=5)
    retry_backoff_seconds: float = Field(default=1.0, ge=0)
    max_retry_after_seconds: float = Field(default=30.0, ge=0)
    cache_ttl_seconds: int = Field(default=3600, ge=1)
    robots_cache_ttl_seconds: int = Field(default=86_400, ge=1)
    domains: dict[str, DomainRule]

    @field_validator("domains")
    @classmethod
    def _normalise_hosts(cls, domains: dict[str, DomainRule]) -> dict[str, DomainRule]:
        normalised = {}
        for host, rule in domains.items():
            key = host.strip().lower().rstrip(".")
            if not key or "/" in key or ":" in key or "*" in key:
                raise ValueError(f"allow-list entries must be bare host names, got {host!r}")
            normalised[key] = rule
        return normalised

    def rule_for(self, host: str) -> DomainRule | None:
        """Exact host match only: allowing example.com does not allow evil.example.com."""
        return self.domains.get(host.lower().rstrip("."))


def load_config(path: str | Path | None = None) -> ToolLayerConfig:
    file = Path(path) if path else DEFAULT_CONFIG_PATH
    return ToolLayerConfig.model_validate(json.loads(file.read_text(encoding="utf-8")))
