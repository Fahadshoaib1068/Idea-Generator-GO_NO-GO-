"""Verdict record (Guide Section 2.3), produced only by the M11 Verdict Engine.

The language model never outputs a verdict. These models describe the result of
the deterministic engine, so they also enforce the invariants of Description
Section 5 (weights add to 100, T_no <= T_go, a flipped sensitivity run means
BORDERLINE, and so on).
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, model_validator

from schemas.common import ContractModel, Dimension, IdeaId, NonEmptyStr, RunId
from schemas.scoring import DimensionScore


class VerdictLabel(StrEnum):
    GO = "GO"
    PIVOT = "PIVOT"
    NO_GO = "NO-GO"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


class Stability(StrEnum):
    STABLE = "STABLE"
    BORDERLINE = "BORDERLINE"


class GateStatus(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    NOT_EVALUATED = "not_evaluated"


class Gates(ContractModel):
    """Hard gates, checked before any scoring (Description Section 5.2)."""

    evidence: GateStatus = GateStatus.NOT_EVALUATED
    feasibility: GateStatus = GateStatus.NOT_EVALUATED
    risk: GateStatus = GateStatus.NOT_EVALUATED
    duplicate: GateStatus = GateStatus.NOT_EVALUATED

    def failed(self) -> list[str]:
        return [name for name, status in self if status is GateStatus.FAIL]


class Weights(ContractModel):
    """Per-dimension weights. They come from the goal and add to 100."""

    demand_pain: int = Field(ge=0, le=100)
    competition: int = Field(ge=0, le=100)
    differentiation: int = Field(ge=0, le=100)
    feasibility: int = Field(ge=0, le=100)
    risk: int = Field(ge=0, le=100)
    learning: int = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _sum_to_100(self) -> Weights:
        total = sum(value for _, value in self)
        if total != 100:
            raise ValueError(f"weights must add to 100, got {total}")
        return self

    def for_dimension(self, dimension: Dimension) -> int:
        value: int = getattr(self, dimension.value)
        return value


class Thresholds(ContractModel):
    """Starting values from Section 5.3; tuned later (Guide Section 10)."""

    T_go: float = Field(default=70, ge=0, le=100)
    T_no: float = Field(default=50, ge=0, le=100)
    floor: float = Field(default=1.5, ge=0, le=5)

    @model_validator(mode="after")
    def _ordered(self) -> Thresholds:
        if self.T_no > self.T_go:
            raise ValueError("T_no must not be greater than T_go")
        return self


class WhatIfChange(ContractModel):
    change: NonEmptyStr
    new_score: float = Field(ge=0, le=100)
    new_verdict: VerdictLabel


class Sensitivity(ContractModel):
    runs: int = Field(default=0, ge=0)
    flipped: int = Field(default=0, ge=0)

    @model_validator(mode="after")
    def _flipped_within_runs(self) -> Sensitivity:
        if self.flipped > self.runs:
            raise ValueError("flipped cannot exceed runs")
        return self


class VerdictVersions(ContractModel):
    """Versions used, so every verdict can be reproduced and cached safely."""

    engine: NonEmptyStr = Field(examples=["m11@v1"])
    rubrics: NonEmptyStr = Field(examples=["r5"])
    profile_weights: NonEmptyStr = Field(examples=["w2"])


class Verdict(ContractModel):
    idea_id: IdeaId
    version: int = Field(ge=1)
    run_id: RunId
    verdict: VerdictLabel
    stability: Stability = Stability.STABLE
    score: float | None = Field(
        default=None, ge=0, le=100, description="Weighted score; None if a gate decided early"
    )
    confidence: float = Field(ge=0, le=1)
    gates: Gates = Field(default_factory=Gates)
    weights: Weights
    thresholds: Thresholds = Field(default_factory=Thresholds)
    scores: list[DimensionScore] = Field(default_factory=list, max_length=6)
    weakest_dimension: Dimension | None = None
    what_would_make_go: list[WhatIfChange] = Field(default_factory=list)
    sensitivity: Sensitivity = Field(default_factory=Sensitivity)
    versions: VerdictVersions
    reasons: list[str] = Field(
        default_factory=list,
        description="Human-readable notes: failed gate details, missing evidence, what flips it",
    )

    @model_validator(mode="after")
    def _consistency(self) -> Verdict:
        dimensions = [s.dimension for s in self.scores]
        if len(set(dimensions)) != len(dimensions):
            raise ValueError("scores must contain each dimension at most once")
        if self.sensitivity.flipped > 0 and self.stability is not Stability.BORDERLINE:
            raise ValueError("a verdict that flips under sensitivity must be BORDERLINE")
        if self.verdict is VerdictLabel.GO and self.gates.failed():
            raise ValueError("GO is impossible when a hard gate failed")
        if self.verdict is VerdictLabel.PIVOT and self.weakest_dimension is None:
            raise ValueError("PIVOT must name the weakest dimension")
        if self.verdict in (VerdictLabel.GO, VerdictLabel.PIVOT) and self.score is None:
            raise ValueError("GO and PIVOT require a weighted score")
        return self
