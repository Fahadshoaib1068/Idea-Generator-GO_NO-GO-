"""Student profile (Guide Section 2.1), stored by M2."""

from __future__ import annotations

from enum import StrEnum

from pydantic import Field, field_validator

from schemas.common import ContractModel, UserId


class Compute(StrEnum):
    LAPTOP = "laptop"
    FREE_GPU = "free_gpu"
    PAID = "paid"


class Goal(StrEnum):
    STARTUP = "startup"
    PORTFOLIO = "portfolio"
    COURSE_PROJECT = "course_project"


def _normalise_tags(values: list[str]) -> list[str]:
    """Lower-case, strip, drop blanks and duplicates while keeping order."""
    seen: dict[str, None] = {}
    for value in values:
        tag = value.strip().lower()
        if tag:
            seen.setdefault(tag, None)
    return list(seen)


class StudentProfile(ContractModel):
    user_id: UserId
    skills: list[str] = Field(default_factory=list, max_length=50, examples=[["python", "react"]])
    hours_per_week: float = Field(gt=0, le=168, examples=[10])
    weeks_available: int = Field(ge=1, le=52, examples=[12])
    team_size: int = Field(default=1, ge=1, le=10, examples=[2])
    compute: Compute = Compute.LAPTOP
    goal: Goal
    interests: list[str] = Field(default_factory=list, max_length=50, examples=[["education"]])

    @field_validator("skills", "interests")
    @classmethod
    def _clean_tags(cls, values: list[str]) -> list[str]:
        return _normalise_tags(values)

    @property
    def total_hours(self) -> float:
        """Hours the whole team can spend, used by the feasibility gate."""
        return self.hours_per_week * self.weeks_available * self.team_size
