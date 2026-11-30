"""Shared JSON contracts for every module (Guide Section 2).

Import from here, for example ``from schemas import Verdict``.
"""

from schemas.cards import EvidenceItem, IdeaCard, Stage
from schemas.common import FLOORED_DIMENSIONS, ContractModel, Dimension, Source
from schemas.profile import Compute, Goal, StudentProfile
from schemas.scoring import DimensionScore
from schemas.trace import TraceKind, TraceRecord
from schemas.verdict import (
    Gates,
    GateStatus,
    Sensitivity,
    Stability,
    Thresholds,
    Verdict,
    VerdictLabel,
    VerdictVersions,
    Weights,
    WhatIfChange,
)

__all__ = [
    "FLOORED_DIMENSIONS",
    "Compute",
    "ContractModel",
    "Dimension",
    "DimensionScore",
    "EvidenceItem",
    "GateStatus",
    "Gates",
    "Goal",
    "IdeaCard",
    "Sensitivity",
    "Source",
    "Stability",
    "Stage",
    "StudentProfile",
    "Thresholds",
    "TraceKind",
    "TraceRecord",
    "Verdict",
    "VerdictLabel",
    "VerdictVersions",
    "Weights",
    "WhatIfChange",
]
