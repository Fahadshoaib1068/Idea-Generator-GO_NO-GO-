"""Idea card (Guide Section 2.1) and evidence item (Section 2.2), owned by M6."""

from __future__ import annotations

from datetime import date, datetime
from enum import StrEnum

from pydantic import AnyHttpUrl, Field, field_validator, model_validator

from schemas.common import CardId, ContractModel, EvidenceId, NonEmptyStr, Source


class Stage(StrEnum):
    """Company or product stage. The guide lists "launched | seed | ... | unknown"."""

    IDEA = "idea"
    PROTOTYPE = "prototype"
    LAUNCHED = "launched"
    PRE_SEED = "pre_seed"
    SEED = "seed"
    SERIES_A = "series_a"
    SERIES_B_PLUS = "series_b_plus"
    ACQUIRED = "acquired"
    DEFUNCT = "defunct"
    UNKNOWN = "unknown"


class IdeaCard(ContractModel):
    id: CardId
    name: NonEmptyStr = Field(max_length=200)
    summary: NonEmptyStr = Field(max_length=500, description="One line on what it does")
    problem: str = ""
    customer: str = ""
    niche_tags: list[str] = Field(default_factory=list, max_length=20)
    stage: Stage = Stage.UNKNOWN
    funding_usd: int | None = Field(default=None, ge=0)
    source: Source
    url: AnyHttpUrl
    published_at: date | None = None
    fetched_at: date
    text: str = Field(default="", description="Cleaned text used for embeddings")

    @field_validator("niche_tags")
    @classmethod
    def _clean_tags(cls, values: list[str]) -> list[str]:
        seen: dict[str, None] = {}
        for value in values:
            tag = value.strip().lower()
            if tag:
                seen.setdefault(tag, None)
        return list(seen)

    @model_validator(mode="after")
    def _published_not_after_fetch(self) -> IdeaCard:
        if self.published_at is not None and self.published_at > self.fetched_at:
            raise ValueError("published_at cannot be later than fetched_at")
        return self


class EvidenceItem(ContractModel):
    evidence_id: EvidenceId
    card_id: CardId
    quote: NonEmptyStr = Field(max_length=2000)
    source: Source
    url: AnyHttpUrl
    retrieved_at: datetime

    @model_validator(mode="after")
    def _evidence_belongs_to_card(self) -> EvidenceItem:
        # card_8f21#c2 must belong to card_8f21, so every citation traces to its card.
        if self.evidence_id.split("#", 1)[0] != self.card_id:
            raise ValueError("evidence_id must start with its card_id")
        return self
