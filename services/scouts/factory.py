"""Build a scout runner from settings. The only choice is HOW scouts reach M5:

- ``SCOUT_TOOLS_MODE=http`` (Kubernetes): call the M5 service at ``TOOLS_URL``.
- ``SCOUT_TOOLS_MODE=inprocess`` (laptop): an in-process M5 ``ToolLayer`` with
  the same allow-list, robots, rate limits, cache and sanitiser.

Either way scouts only ever hold a ``ToolClient``.
"""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from pydantic import Field

from services.common.config import ServiceSettings
from services.scouts.connectors import default_connectors
from services.scouts.runner import ScoutRunner
from services.scouts.store import CardStore, JsonlCardStore
from services.tools.client import HttpToolClient, ToolClient
from services.tools.config import load_config
from services.tools.fetcher import ToolLayer

DEFAULT_SNAPSHOT = Path("data") / "snapshots" / "cards.jsonl"


class ScoutSettings(ServiceSettings):
    service_name: str = "scouts"
    scout_tools_mode: Literal["inprocess", "http"] = "inprocess"
    tools_url: str = "http://tools:8000"
    tool_layer_config: str | None = None
    scout_snapshot_path: str = str(DEFAULT_SNAPSHOT)
    scout_timeout_seconds: float = Field(default=60.0, gt=0)
    scout_max_attempts: int = Field(default=2, ge=1, le=5)
    scout_backoff_seconds: float = Field(default=2.0, ge=0)


def build_tool_client(settings: ScoutSettings) -> ToolClient:
    if settings.scout_tools_mode == "http":
        return HttpToolClient(settings.tools_url)
    return ToolLayer(load_config(settings.tool_layer_config))


def build_runner(
    settings: ScoutSettings, tools: ToolClient | None = None, store: CardStore | None = None
) -> ScoutRunner:
    client = tools or build_tool_client(settings)
    return ScoutRunner(
        default_connectors(client),
        store or JsonlCardStore(settings.scout_snapshot_path),
        timeout_seconds=settings.scout_timeout_seconds,
        max_attempts=settings.scout_max_attempts,
        backoff_seconds=settings.scout_backoff_seconds,
    )
