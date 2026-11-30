"""Dimension score (Guide Section 2.2), produced by an M9 scorer using M10."""

from __future__ import annotations

from pydantic import Field, model_validator

from schemas.common import RUBRIC_VERSION_PATTERN, ContractModel, Dimension, EvidenceId

FeatureValue = float | int | bool | str


class DimensionScore(ContractModel):
    dimension: Dimension
    score: float = Field(ge=0, le=5, description="0 to 5, higher is better for the student")
    confidence: float = Field(ge=0, le=1)
    evidence_ids: list[EvidenceId] = Field(default_factory=list)
    features: dict[str, FeatureValue] = Field(
        default_factory=dict,
        description="Numbers computed in code from the knowledge base, e.g. n_sources",
    )
    reason: str = Field(default="", max_length=2000)
    rubric_version: str = Field(pattern=RUBRIC_VERSION_PATTERN, examples=["demand_pain@v3"])
    model: str = Field(min_length=1, examples=["scorer-lora@v2"])
    abstained: bool = Field(
        default=False,
        description="True when the scorer had no evidence and declined to score",
    )

    @model_validator(mode="after")
    def _evidence_rule(self) -> DimensionScore:
        # "Every score cites evidence ids, otherwise the scorer abstains." (M9)
        if self.abstained:
            if self.confidence != 0:
                raise ValueError("an abstained score must have confidence 0")
        elif not self.evidence_ids:
            raise ValueError("a score must cite at least one evidence id or abstain")
        if len(set(self.evidence_ids)) != len(self.evidence_ids):
            raise ValueError("evidence_ids must not contain duplicates")
        rubric_dimension = self.rubric_version.split("@", 1)[0]
        if rubric_dimension != self.dimension.value:
            raise ValueError("rubric_version must belong to the scored dimension")
        return self
