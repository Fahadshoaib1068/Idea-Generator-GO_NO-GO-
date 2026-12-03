"""Versioned rubric files (``rubrics/<dimension>@v<N>.yaml``, Guide Section 10).

Each file has an anchor for every score 0 to 5, the computed features the
scorer uses, and at least one worked example per level. The loader checks all
of that, so a broken rubric fails at start-up, not in the middle of a run.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from schemas.common import Dimension

RUBRICS_DIR = Path(__file__).resolve().parents[2] / "rubrics"


class RubricExample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    input: str
    expected: dict[str, object]


class Rubric(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dimension: Dimension
    version: int = Field(ge=1)
    scale: str
    question: str
    anchors: dict[int, str]
    features: list[str]
    output_schema: str
    examples: list[RubricExample]

    @property
    def ref(self) -> str:
        """``demand_pain@v1``: the id every score records (``rubric_version``)."""
        return f"{self.dimension.value}@v{self.version}"

    @model_validator(mode="after")
    def _complete(self) -> Rubric:
        if sorted(self.anchors) != [0, 1, 2, 3, 4, 5]:
            raise ValueError(f"{self.ref}: needs an anchor for every score 0-5")
        levels = {
            int(score)
            for e in self.examples
            if isinstance(score := e.expected.get("score"), int | float)
        }
        if levels != {0, 1, 2, 3, 4, 5}:
            raise ValueError(f"{self.ref}: needs at least one example per level")
        return self

    def anchor_text(self) -> str:
        return "\n".join(f"{s}: {self.anchors[s]}" for s in sorted(self.anchors, reverse=True))


def load_rubric(path: Path) -> Rubric:
    rubric = Rubric.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    if path.stem != rubric.ref:
        raise ValueError(f"{path.name} must be named {rubric.ref}.yaml")
    return rubric


@lru_cache(maxsize=4)
def load_rubrics(directory: Path = RUBRICS_DIR) -> dict[Dimension, Rubric]:
    """The newest version of each dimension's rubric."""
    found: dict[Dimension, Rubric] = {}
    for path in sorted(directory.glob("*@v*.yaml")):
        rubric = load_rubric(path)
        current = found.get(rubric.dimension)
        if current is None or rubric.version > current.version:
            found[rubric.dimension] = rubric
    missing = set(Dimension) - set(found)
    if missing:
        raise ValueError(f"missing rubrics: {sorted(str(d) for d in missing)}")
    return found


def rubric_set_version(rubrics: dict[Dimension, Rubric]) -> str:
    """One label for the whole set, recorded on every verdict (e.g. r1)."""
    versions = [rubrics[d].version for d in Dimension]
    if len(set(versions)) == 1:
        return f"r{versions[0]}"
    return "r" + ".".join(str(v) for v in versions)
