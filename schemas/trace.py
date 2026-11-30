"""Trace record (Guide Section 2.3), written to M13 for every agent step."""

from __future__ import annotations

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from pydantic import ConfigDict, Field, model_validator

from schemas.common import ContractModel, NonEmptyStr, RunId


class TraceKind(StrEnum):
    TOOL_CALL = "tool_call"
    LLM_CALL = "llm_call"
    DECISION = "decision"


class TraceRecord(ContractModel):
    """One step of a run.

    The guide names the time field ``ts``. In Python it is ``timestamp``; JSON
    uses the alias ``ts`` in both directions, and either name is accepted on input.
    """

    model_config = ConfigDict(serialize_by_alias=True)

    run_id: RunId
    step_id: int = Field(ge=0)
    parent_step: int | None = Field(default=None, ge=0)
    agent: NonEmptyStr = Field(examples=["competition_scorer"])
    kind: TraceKind
    tool: str | None = Field(default=None, examples=["search_kb"])
    input: Any = None
    output: Any = None
    tokens_in: int = Field(default=0, ge=0)
    tokens_out: int = Field(default=0, ge=0)
    cost_usd: float = Field(default=0.0, ge=0)
    latency_ms: float = Field(default=0.0, ge=0)
    retries: int = Field(default=0, ge=0)
    model: str | None = None
    cache_hit: bool = False
    error: str | None = None
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC), alias="ts")

    @model_validator(mode="after")
    def _consistency(self) -> TraceRecord:
        if self.parent_step is not None and self.parent_step >= self.step_id:
            raise ValueError("parent_step must come before step_id")
        if self.kind is TraceKind.TOOL_CALL and not self.tool:
            raise ValueError("a tool_call trace must name its tool")
        if self.kind is TraceKind.LLM_CALL and not self.model:
            raise ValueError("an llm_call trace must name its model")
        return self
