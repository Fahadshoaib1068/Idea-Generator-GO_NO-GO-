"""M11 Verdict Engine: plain code, no model. The same input gives the same output.

Description Section 5. The rules live in ``config/verdict.yaml`` (a ConfigMap):

1. **Hard gates**, in order. A failed gate decides the verdict whatever the score:
   - evidence: 3+ sources on 2+ platforms, else INSUFFICIENT_EVIDENCE
   - feasibility: effort ≤ the student's hours, else NO-GO with the hours gap
   - risk: no blocker, else NO-GO naming it
   - duplicate: no same-user clone (unless differentiation ≥ 3), else NO-GO naming it
2. **Weighted score**: sum of weight x score / 5 (0 to 100), weights from the goal preset.
3. **Confidence**: 0.7 x mean confidence + 0.3 x min(1, sources / 5).
   Below 0.5 → INSUFFICIENT_EVIDENCE (abstain instead of guessing).
4. **Thresholds**: GO needs score ≥ T_go and no floored dimension below the floor.
   A score ≥ T_no, or a floor breach, is PIVOT (naming the weakest dimension).
   Below T_no is NO-GO.
5. **Sensitivity**: each weight ±20 % (the difference shared among the others in
   proportion) and the least confident score ±1. Any flip → BORDERLINE, and the
   flips are listed.
6. **What would make this GO**: the smallest single-score change (in 0.5 steps)
   that reaches GO and stays GO under the same sensitivity runs, or else the
   smallest that reaches GO; for a failed gate, the change that clears it.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from schemas.api import EngineWhatIfRequest, VerdictRequest
from schemas.common import FLOORED_DIMENSIONS, Dimension
from schemas.profile import Goal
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

ENGINE_VERSION = "m11@v1"
CONFIG_PATH = Path(__file__).resolve().parents[2] / "config" / "verdict.yaml"

LEVER = {
    Dimension.DEMAND_PAIN: "show the problem in more independent sources (interviews, posts)",
    Dimension.COMPETITION: "narrow to a less crowded segment",
    Dimension.DIFFERENTIATION: "build around a documented gap that competitors miss",
    Dimension.FEASIBILITY: "cut the scope to a smaller first version",
    Dimension.RISK: "avoid sensitive data and single-platform dependence",
    Dimension.LEARNING: "add one skill you want to learn",
}


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ConfidenceRules(_Strict):
    mean_weight: float = 0.7
    sources_weight: float = 0.3
    sources_saturation: int = 5
    minimum: float = 0.5


class EvidenceGate(_Strict):
    min_sources: int = 3
    min_platforms: int = 2


class DuplicateGate(_Strict):
    differentiation_override: float = 3


class GateRules(_Strict):
    evidence: EvidenceGate = Field(default_factory=EvidenceGate)
    duplicate: DuplicateGate = Field(default_factory=DuplicateGate)


class ChallengeRules(_Strict):
    penalty_per_objection: float = 0.5
    max_penalty: float = 1.0
    confidence_penalty: float = 0.1


class SensitivityRules(_Strict):
    weight_shift: float = 0.20
    weakest_score_shift: float = 1.0


class VerdictConfig(_Strict):
    version: str
    thresholds: Thresholds
    confidence: ConfidenceRules
    gates: GateRules
    challenge: ChallengeRules
    sensitivity: SensitivityRules
    weights: dict[Goal, Weights]


@lru_cache(maxsize=4)
def load_config(path: Path = CONFIG_PATH) -> VerdictConfig:
    data: Any = yaml.safe_load(path.read_text(encoding="utf-8"))
    return VerdictConfig.model_validate(data)


@dataclass
class _Outcome:
    label: VerdictLabel
    score: float | None
    confidence: float
    gates: Gates
    weakest: Dimension | None
    reasons: list[str] = field(default_factory=list)


def weighted_score(weights: dict[Dimension, float], scores: dict[Dimension, float]) -> float:
    return round(sum(weights[d] * scores.get(d, 0.0) for d in Dimension) / 5, 2)


def shifted_weights(
    weights: dict[Dimension, float], target: Dimension, factor: float
) -> dict[Dimension, float]:
    """Move one weight by ``factor`` (e.g. -0.2) and share the difference among the
    others in proportion to their size, so the total stays 100 (Section 5.4)."""
    new = dict(weights)
    delta = weights[target] * factor
    new[target] = weights[target] + delta
    others = sum(v for d, v in weights.items() if d is not target)
    for d in new:
        if d is not target and others:
            new[d] = weights[d] - delta * weights[d] / others
    return new


class VerdictEngine:
    def __init__(self, config: VerdictConfig | None = None) -> None:
        self.config = config or load_config()
        self.version = ENGINE_VERSION

    # --- the decision --------------------------------------------------------------

    def _weights(self, request: VerdictRequest) -> Weights:
        return request.weights or self.config.weights[request.profile.goal]

    def _thresholds(self, request: VerdictRequest) -> Thresholds:
        return request.thresholds or self.config.thresholds

    def confidence(self, request: VerdictRequest) -> float:
        rules = self.config.confidence
        confidences = [s.confidence for s in request.scores]
        mean = sum(confidences) / len(confidences) if confidences else 0.0
        coverage = min(1.0, request.n_sources / rules.sources_saturation)
        return round(rules.mean_weight * mean + rules.sources_weight * coverage, 4)

    def _decide(
        self,
        request: VerdictRequest,
        weights: dict[Dimension, float],
        scores: dict[Dimension, float],
        confidence: float,
    ) -> _Outcome:
        gates = Gates()
        reasons: list[str] = []
        rules = self.config.gates
        thresholds = self._thresholds(request)
        weakest = min(
            (d for d in FLOORED_DIMENSIONS if d in scores),
            key=lambda d: (scores[d], list(Dimension).index(d)),
            default=None,
        )

        def gate_fail(label: VerdictLabel, reason: str) -> _Outcome:
            reasons.append(reason)
            return _Outcome(label, None, confidence, gates, weakest, reasons)

        gates.evidence = GateStatus.PASS
        if (
            request.n_sources < rules.evidence.min_sources
            or request.n_platforms < rules.evidence.min_platforms
        ):
            gates.evidence = GateStatus.FAIL
            return gate_fail(
                VerdictLabel.INSUFFICIENT_EVIDENCE,
                f"Evidence gate: {request.n_sources} sources on {request.n_platforms} "
                f"platform(s); needs {rules.evidence.min_sources} sources on "
                f"{rules.evidence.min_platforms} platforms. The engine does not guess.",
            )
        gates.feasibility = GateStatus.PASS
        available = request.profile.total_hours
        if request.estimated_effort_hours > available:
            gates.feasibility = GateStatus.FAIL
            gap = request.estimated_effort_hours - available
            return gate_fail(
                VerdictLabel.NO_GO,
                f"Feasibility gate: about {request.estimated_effort_hours:.0f} h of work for "
                f"{available:.0f} h available ({gap:.0f} h short).",
            )
        gates.risk = GateStatus.PASS
        if request.risk_blocker:
            gates.risk = GateStatus.FAIL
            return gate_fail(VerdictLabel.NO_GO, f"Risk gate: {request.risk_blocker}.")
        gates.duplicate = GateStatus.PASS
        differentiation = scores.get(Dimension.DIFFERENTIATION, 0.0)
        if request.duplicate_product and differentiation < rules.duplicate.differentiation_override:
            gates.duplicate = GateStatus.FAIL
            return gate_fail(
                VerdictLabel.NO_GO,
                f"Duplicate gate: {request.duplicate_product} already does this for the "
                f"same users (differentiation {differentiation:g} < "
                f"{rules.duplicate.differentiation_override:g}).",
            )

        score = weighted_score(weights, scores)
        if confidence < self.config.confidence.minimum:
            reasons.append(
                f"Confidence {confidence:.2f} is below {self.config.confidence.minimum}: "
                "the evidence is too thin or the scorers abstained."
            )
            return _Outcome(
                VerdictLabel.INSUFFICIENT_EVIDENCE, score, confidence, gates, weakest, reasons
            )
        breach = [d for d in FLOORED_DIMENSIONS if d in scores and scores[d] < thresholds.floor]
        if score >= thresholds.T_go and not breach:
            label = VerdictLabel.GO
        elif score >= thresholds.T_no:
            label = VerdictLabel.PIVOT
            if breach:
                reasons.append(
                    f"{', '.join(d.value for d in breach)} below the floor {thresholds.floor:g}."
                )
        else:
            label = VerdictLabel.NO_GO
            reasons.append(f"Score {score:g} is below T_no {thresholds.T_no:g}.")
        if label is VerdictLabel.PIVOT and weakest is not None:
            reasons.insert(0, f"Weakest dimension: {weakest.value} ({scores[weakest]:g}).")
        return _Outcome(label, score, confidence, gates, weakest, reasons)

    def _inputs(
        self, request: VerdictRequest
    ) -> tuple[dict[Dimension, float], dict[Dimension, float]]:
        weights = self._weights(request)
        return (
            {d: float(weights.for_dimension(d)) for d in Dimension},
            {s.dimension: s.score for s in request.scores},
        )

    def _verdict(self, request: VerdictRequest, outcome: _Outcome, **extra: Any) -> Verdict:
        weakest = outcome.weakest
        if outcome.label is VerdictLabel.PIVOT and weakest is None:
            weakest = Dimension.DEMAND_PAIN
        return Verdict(
            idea_id=request.idea_id,
            version=request.version,
            run_id=request.run_id,
            verdict=outcome.label,
            score=outcome.score,
            confidence=outcome.confidence,
            gates=outcome.gates,
            weights=self._weights(request),
            thresholds=self._thresholds(request),
            scores=request.scores,
            weakest_dimension=weakest,
            versions=VerdictVersions(
                engine=self.version,
                rubrics=extra.pop("rubrics", "r1"),
                profile_weights=self.config.version,
            ),
            reasons=outcome.reasons,
            **extra,
        )

    def verdict(self, request: VerdictRequest, rubrics: str = "r1") -> Verdict:
        weights, scores = self._inputs(request)
        outcome = self._decide(request, weights, scores, self.confidence(request))
        return self._verdict(request, outcome, rubrics=rubrics)

    # --- stability -----------------------------------------------------------------

    def sensitivity_runs(
        self, request: VerdictRequest, scores: dict[Dimension, float] | None = None
    ) -> list[tuple[str, VerdictLabel, float | None]]:
        """Every perturbation of Section 5.3, as (what changed, verdict, score)."""
        weights, base_scores = self._inputs(request)
        scores = scores if scores is not None else base_scores
        confidence = self.confidence(request)
        shift = self.config.sensitivity.weight_shift
        runs = []
        for d in Dimension:
            for sign, word in ((-1, "lower"), (1, "higher")):
                moved = shifted_weights(weights, d, sign * shift)
                outcome = self._decide(request, moved, scores, confidence)
                runs.append(
                    (
                        f"{d.value} weight {word} by {shift:.0%} "
                        f"({weights[d]:g} -> {moved[d]:.1f})",
                        outcome.label,
                        outcome.score,
                    )
                )
        unsure = [s for s in request.scores if not s.abstained]
        if unsure:
            target = min(unsure, key=lambda s: (s.confidence, list(Dimension).index(s.dimension)))
            step = self.config.sensitivity.weakest_score_shift
            for sign in (-1, 1):
                moved_scores = dict(scores)
                moved_scores[target.dimension] = max(
                    0.0, min(5.0, scores[target.dimension] + sign * step)
                )
                outcome = self._decide(request, weights, moved_scores, confidence)
                runs.append(
                    (
                        f"least confident score ({target.dimension.value}) "
                        f"{scores[target.dimension]:g} -> {moved_scores[target.dimension]:g}",
                        outcome.label,
                        outcome.score,
                    )
                )
        return runs

    def _stable(
        self, request: VerdictRequest, label: VerdictLabel, scores: dict[Dimension, float]
    ) -> bool:
        return all(run_label is label for _, run_label, _ in self.sensitivity_runs(request, scores))

    def what_would_make(
        self, request: VerdictRequest, target: VerdictLabel = VerdictLabel.GO
    ) -> list[WhatIfChange]:
        weights, scores = self._inputs(request)
        confidence = self.confidence(request)
        base = self._decide(request, weights, scores, confidence)
        already = base.label is target
        if already and self._stable(request, target, scores):
            return []
        changes: list[WhatIfChange] = []
        if base.gates.feasibility is GateStatus.FAIL:
            gap = request.estimated_effort_hours - request.profile.total_hours
            fixed = request.model_copy(
                update={"estimated_effort_hours": request.profile.total_hours}
            )
            outcome = self._decide(fixed, weights, scores, confidence)
            changes.append(
                WhatIfChange(
                    change=f"Cut the scope by about {gap:.0f} hours "
                    "(or add that many hours or a team member)",
                    new_score=outcome.score or 0.0,
                    new_verdict=outcome.label,
                )
            )
            return changes
        if base.gates.evidence is GateStatus.FAIL:
            changes.append(
                WhatIfChange(
                    change="Find evidence from more independent sources on at least two platforms",
                    new_score=0.0,
                    new_verdict=VerdictLabel.INSUFFICIENT_EVIDENCE,
                )
            )
            return changes
        if base.gates.risk is GateStatus.FAIL:
            changes.append(
                WhatIfChange(
                    change=f"Remove the risk blocker: {request.risk_blocker}",
                    new_score=0.0,
                    new_verdict=VerdictLabel.NO_GO,
                )
            )
            return changes
        candidates: list[tuple[float, bool, Dimension, float, _Outcome]] = []
        for d in Dimension:
            current = scores.get(d, 0.0)
            step = 0.5
            while current + step <= 5.0 + 1e-9:
                moved = dict(scores)
                moved[d] = round(current + step, 2)
                outcome = self._decide(request, weights, moved, confidence)
                if outcome.label is target:
                    stable = self._stable(request, target, moved)
                    # A borderline GO asks for the change that makes it a stable GO.
                    if stable or not already:
                        candidates.append((step, stable, d, moved[d], outcome))
                        break
                step += 0.5
                continue
                step += 0.5
        # Prefer a change that is stable under sensitivity, then the smallest one.
        candidates.sort(key=lambda c: (not c[1], c[0], list(Dimension).index(c[2])))
        for _step, stable, d, new_value, outcome in candidates[:3]:
            changes.append(
                WhatIfChange(
                    change=f"Raise {d.value} from {scores.get(d, 0.0):g} to {new_value:g} "
                    f"(for example: {LEVER[d]})" + ("" if stable else "; still borderline"),
                    new_score=outcome.score or 0.0,
                    new_verdict=outcome.label,
                )
            )
        return changes

    def whatif(self, request: EngineWhatIfRequest, rubrics: str = "r1") -> Verdict:
        """The Stability step: sensitivity runs plus what would make it GO."""
        base = request.base
        weights, scores = self._inputs(base)
        outcome = self._decide(base, weights, scores, self.confidence(base))
        runs = self.sensitivity_runs(base) if outcome.score is not None else []
        flips = [(what, label) for what, label, _ in runs if label is not outcome.label]
        if flips:
            outcome.reasons.append(
                "Borderline: "
                + "; ".join(f"{what} gives {label.value}" for what, label in flips[:3])
            )
        return self._verdict(
            base,
            outcome,
            rubrics=rubrics,
            stability=Stability.BORDERLINE if flips else Stability.STABLE,
            sensitivity=Sensitivity(runs=len(runs), flipped=len(flips)),
            what_would_make_go=self.what_would_make(base, request.target),
        )
