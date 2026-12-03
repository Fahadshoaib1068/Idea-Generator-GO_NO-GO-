"""Rule scores: the rubric anchors applied to the computed features.

Used when the scoring model (M10) and its hosted fallback are both unavailable,
and as the "computed" half that the model's judgment is compared against.
Each rule mirrors the anchors in ``rubrics/<dimension>@v1.yaml``.
"""

from __future__ import annotations

from schemas.common import Dimension
from services.validators.features import Features

RULES_MODEL = "rules@v1"


def _num(features: Features, key: str) -> float:
    value = features.get(key, 0)
    return float(value) if isinstance(value, int | float) else 0.0


def _clamp(value: float) -> float:
    return round(max(0.0, min(5.0, value)), 2)


def rule_score(dimension: Dimension, features: Features) -> tuple[float, str]:
    n = _num(features, "n_sources")
    complaints = _num(features, "complaint_count")
    if dimension is Dimension.DEMAND_PAIN:
        if n == 0:
            return 0.0, "No evidence of the problem."
        platforms = _num(features, "n_platforms")
        score = 1 + 0.5 * n + 0.75 * complaints + (0.5 if platforms >= 2 else 0)
        return _clamp(score), (
            f"{int(n)} sources on {int(platforms)} platforms, {int(complaints)} voice the problem."
        )

    close = _num(features, "n_close_products")
    if dimension is Dimension.COMPETITION:
        if features.get("duplicate_product"):
            return 0.0, f"An existing product already does this: {features['duplicate_product']}"
        table = {0: 5.0 if _num(features, "n_products") <= 2 else 4.0, 1: 4.0, 2: 3.0, 3: 3.0}
        score = table.get(int(close), 2.0 if close == 4 else 1.0)
        return score, f"{int(close)} close products among {int(_num(features, 'n_products'))}."

    if dimension is Dimension.DIFFERENTIATION:
        if features.get("duplicate_product"):
            return 0.0, "A product with the same core features exists."
        score = 2 + min(2.0, complaints) + (1 if close == 0 else 0) - 0.5 * max(0.0, close - 2)
        return _clamp(
            score
        ), f"{int(complaints)} complaints or requests; {int(close)} close products."

    if dimension is Dimension.FEASIBILITY:
        ratio = _num(features, "effort_ratio")
        bands = ((0.5, 5.0), (0.75, 4.0), (1.0, 3.0), (1.5, 2.0), (2.0, 1.0))
        score = next((s for limit, s in bands if ratio <= limit), 0.0)
        if _num(features, "skill_match") < 0.5:
            score -= 1
        if features.get("needs_gpu") and features.get("compute") == "laptop":
            score = min(score, 1.0)
        hours = _num(features, "estimated_effort_hours")
        return _clamp(score), (
            f"About {hours:.0f} h of work for {_num(features, 'available_hours'):.0f} h available "
            f"(ratio {ratio:.2f})."
        )

    if dimension is Dimension.RISK:
        terms = str(features.get("risk_terms", ""))
        if features.get("regulated_domain"):
            severe = any(t in terms for t in ("diagnos", "gambl", "surveillance", "betting"))
            return (0.0 if severe else 1.0), f"Regulated or unsafe domain: {terms}."
        if features.get("personal_data"):
            return 2.0, f"Handles sensitive data: {terms}."
        if features.get("platform_dependency"):
            score = 2.0 if "scrap" in terms else 3.0
            return score, f"Depends on a third-party platform: {terms}."
        return 5.0, "No legal, privacy or platform concern found."

    # Learning
    score = (
        3
        + min(1.0, _num(features, "interest_overlap"))
        + (1 if _num(features, "new_skills") > 0 else 0)
    )
    if _num(features, "skill_overlap") == 0 and _num(features, "interest_overlap") == 0:
        score -= 1
    return _clamp(score), (
        f"{int(_num(features, 'skill_overlap'))} known skills, "
        f"{int(_num(features, 'new_skills'))} new ones, "
        f"{int(_num(features, 'interest_overlap'))} interest matches."
    )


def rule_confidence(features: Features) -> float:
    return round(min(0.8, 0.3 + 0.1 * _num(features, "n_sources")), 2)
