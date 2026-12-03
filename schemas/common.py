"""Shared building blocks for every schema: base model, enums and id patterns.

All modules exchange JSON (Guide Section 2). Schemas are defined once here and
imported by every service, so a field name means the same thing everywhere.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class ContractModel(BaseModel):
    """Base for every exchanged record.

    - ``extra="forbid"`` rejects unknown fields, so typos fail loudly.
    - ``str_strip_whitespace`` removes accidental padding from text fields.
    - ``validate_assignment`` keeps a model valid after it is mutated.
    """

    model_config = ConfigDict(
        extra="forbid",
        str_strip_whitespace=True,
        validate_assignment=True,
        populate_by_name=True,
        use_enum_values=False,
    )


# --- Identifier patterns ----------------------------------------------------
# Examples from the guide: card_8f21, card_8f21#c2, idea_5, run_90, u_12.
CARD_ID_PATTERN = r"^card_[A-Za-z0-9_-]+$"
EVIDENCE_ID_PATTERN = r"^card_[A-Za-z0-9_-]+#c\d+$"
IDEA_ID_PATTERN = r"^idea_[A-Za-z0-9_-]+$"
RUN_ID_PATTERN = r"^run_[A-Za-z0-9_-]+$"
USER_ID_PATTERN = r"^u_[A-Za-z0-9_-]+$"
# Rubric version, for example demand_pain@v3.
RUBRIC_VERSION_PATTERN = r"^[a-z_]+@v\d+$"

CardId = Annotated[str, Field(pattern=CARD_ID_PATTERN, examples=["card_8f21"])]
EvidenceId = Annotated[str, Field(pattern=EVIDENCE_ID_PATTERN, examples=["card_8f21#c2"])]
IdeaId = Annotated[str, Field(pattern=IDEA_ID_PATTERN, examples=["idea_5"])]
RunId = Annotated[str, Field(pattern=RUN_ID_PATTERN, examples=["run_90"])]
UserId = Annotated[str, Field(pattern=USER_ID_PATTERN, examples=["u_12"])]
NonEmptyStr = Annotated[str, Field(min_length=1)]


class Source(StrEnum):
    """Public platforms an idea card can come from (Description Section 1.1)."""

    HACKERNEWS = "hackernews"
    GITHUB = "github"
    PRODUCTHUNT = "producthunt"
    REDDIT = "reddit"
    YC = "yc"


class Dimension(StrEnum):
    """The six scored dimensions (Description Section 5.1). Higher is better."""

    DEMAND_PAIN = "demand_pain"
    COMPETITION = "competition"
    DIFFERENTIATION = "differentiation"
    FEASIBILITY = "feasibility"
    RISK = "risk"
    LEARNING = "learning"


# The first five dimensions are subject to the score floor (Section 5.3).
FLOORED_DIMENSIONS: tuple[Dimension, ...] = (
    Dimension.DEMAND_PAIN,
    Dimension.COMPETITION,
    Dimension.DIFFERENTIATION,
    Dimension.FEASIBILITY,
    Dimension.RISK,
)
