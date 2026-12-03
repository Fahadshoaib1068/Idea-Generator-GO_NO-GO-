"""M11 Verdict Engine: every gate, every threshold edge, confidence, the floor,
sensitivity (BORDERLINE), what-if, determinism, and the worked example of
Description Section 5.4."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from schemas import Goal, StudentProfile
from schemas.api import EngineWhatIfRequest, VerdictRequest
from schemas.common import Dimension
from schemas.scoring import DimensionScore
from schemas.verdict import GateStatus, Stability, Thresholds, VerdictLabel, Weights
from services.verdict.engine import VerdictEngine, load_config, shifted_weights, weighted_score
from services.verdict.main import create_verdict_app

ENGINE = VerdictEngine()
EXAMPLE = {
    "demand_pain": 3.5,
    "competition": 2.0,
    "differentiation": 3.0,
    "feasibility": 4.0,
    "risk": 3.5,
    "learning": 4.5,
}


def scores(
    values: dict[str, float] | None = None,
    conf: float = 0.8,
    least: str | None = "competition",
    least_conf: float = 0.6,
) -> list[DimensionScore]:
    values = values or EXAMPLE
    return [
        DimensionScore(
            dimension=Dimension(k),
            score=v,
            confidence=least_conf if k == least else conf,
            evidence_ids=["card_a#c0"],
            rubric_version=f"{k}@v1",
            model="test",
        )
        for k, v in values.items()
    ]


def request(**changes: Any) -> VerdictRequest:
    profile = StudentProfile(
        user_id="u_1", hours_per_week=10, weeks_available=12, team_size=2, goal=Goal.PORTFOLIO
    )
    base: dict[str, Any] = dict(
        idea_id="idea_1",
        version=1,
        run_id="run_1",
        profile=profile,
        scores=scores(),
        n_sources=5,
        n_platforms=2,
        estimated_effort_hours=100,
    )
    base.update(changes)
    return VerdictRequest(**base)


# --- the worked example (Section 5.4) -------------------------------------------------


def test_worked_example_go_then_borderline_then_stable_fix() -> None:
    verdict = ENGINE.verdict(request())
    assert (verdict.verdict, verdict.score) == (VerdictLabel.GO, 70.5)
    stability = ENGINE.whatif(EngineWhatIfRequest(base=request()))
    assert stability.stability is Stability.BORDERLINE
    assert any("feasibility weight lower" in r for r in stability.reasons)
    fix = stability.what_would_make_go[0]
    assert "competition from 2 to 3" in fix.change and fix.new_score == 73.5
    assert fix.new_verdict is VerdictLabel.GO


def test_shared_weight_shift_matches_the_example() -> None:
    weights = {
        Dimension(k): float(v)
        for k, v in Weights.model_validate(load_config().weights[Goal.PORTFOLIO].model_dump())
        .model_dump()
        .items()
    }
    moved = shifted_weights(weights, Dimension.FEASIBILITY, -0.2)
    assert round(sum(moved.values()), 6) == 100
    assert weighted_score(moved, {Dimension(k): v for k, v in EXAMPLE.items()}) == pytest.approx(
        69.87
    )


# --- gates (Section 5.2), checked first and in order -----------------------------------


@pytest.mark.parametrize(
    ("changes", "gate", "label"),
    [
        ({"n_sources": 2}, "evidence", VerdictLabel.INSUFFICIENT_EVIDENCE),
        ({"n_platforms": 1}, "evidence", VerdictLabel.INSUFFICIENT_EVIDENCE),
        ({"estimated_effort_hours": 241}, "feasibility", VerdictLabel.NO_GO),
        ({"risk_blocker": "Medical diagnosis"}, "risk", VerdictLabel.NO_GO),
        ({"duplicate_product": "AnkiDroid"}, "duplicate", VerdictLabel.NO_GO),
    ],
)
def test_each_failed_gate_decides_whatever_the_score(
    changes: dict[str, Any], gate: str, label: VerdictLabel
) -> None:
    great = {k: 5.0 for k in EXAMPLE} | {"differentiation": 2.0}  # below the override
    verdict = ENGINE.verdict(request(scores=scores(great), **changes))
    assert verdict.verdict is label
    assert getattr(verdict.gates, gate) is GateStatus.FAIL
    assert verdict.score is None and verdict.reasons


def test_gate_edges_pass_exactly_at_the_limit() -> None:
    assert ENGINE.verdict(request(n_sources=3, n_platforms=2)).gates.evidence is GateStatus.PASS
    hours = request().profile.total_hours
    assert (
        ENGINE.verdict(request(estimated_effort_hours=hours)).gates.feasibility is GateStatus.PASS
    )


def test_duplicate_passes_when_differentiation_is_at_least_3() -> None:
    values = {**EXAMPLE, "differentiation": 3.0}
    verdict = ENGINE.verdict(request(scores=scores(values), duplicate_product="X"))
    assert verdict.gates.duplicate is GateStatus.PASS
    values["differentiation"] = 2.5
    assert (
        ENGINE.verdict(request(scores=scores(values), duplicate_product="X")).verdict
        is VerdictLabel.NO_GO
    )


def test_gates_run_in_order_first_failure_names_the_reason() -> None:
    verdict = ENGINE.verdict(request(n_sources=1, risk_blocker="x"))
    assert verdict.gates.evidence is GateStatus.FAIL
    assert verdict.gates.risk is GateStatus.NOT_EVALUATED, "later gates are not evaluated"


# --- thresholds, floor, confidence (Section 5.3) ----------------------------------------


def uniform(value: float, conf: float = 0.8) -> list[DimensionScore]:
    return scores({k: value for k in EXAMPLE}, conf=conf, least=None)


@pytest.mark.parametrize(
    ("value", "label"),
    [
        (3.5, VerdictLabel.GO),
        (3.45, VerdictLabel.PIVOT),
        (2.5, VerdictLabel.PIVOT),
        (2.45, VerdictLabel.NO_GO),
    ],
)
def test_threshold_edges(value: float, label: VerdictLabel) -> None:
    # Uniform scores: weighted score = value x 20 (70 at 3.5, 50 at 2.5).
    assert ENGINE.verdict(request(scores=uniform(value))).verdict is label


def test_floor_breach_turns_a_high_score_into_pivot_naming_the_weakest() -> None:
    values = {k: 5.0 for k in EXAMPLE} | {"risk": 1.0}
    verdict = ENGINE.verdict(request(scores=scores(values, least=None)))
    assert verdict.score is not None and verdict.score >= 70
    assert verdict.verdict is VerdictLabel.PIVOT and verdict.weakest_dimension is Dimension.RISK


def test_learning_has_no_floor() -> None:
    values = {k: 5.0 for k in EXAMPLE} | {"learning": 0.5}
    assert ENGINE.verdict(request(scores=scores(values, least=None))).verdict is VerdictLabel.GO


def test_low_confidence_abstains_instead_of_guessing() -> None:
    # 0.7 x 0.4 + 0.3 x min(1, 3/5) = 0.46 < 0.5
    verdict = ENGINE.verdict(request(scores=uniform(5.0, conf=0.4), n_sources=3))
    assert verdict.confidence == pytest.approx(0.46)
    assert verdict.verdict is VerdictLabel.INSUFFICIENT_EVIDENCE


def test_custom_weights_and_thresholds_are_used() -> None:
    thresholds = Thresholds(T_go=80, T_no=60, floor=1.5)
    assert ENGINE.verdict(request(thresholds=thresholds)).verdict is VerdictLabel.PIVOT


# --- sensitivity and what-if -------------------------------------------------------------


def test_clear_go_is_stable_with_14_runs() -> None:
    stability = ENGINE.whatif(EngineWhatIfRequest(base=request(scores=uniform(4.5))))
    assert stability.stability is Stability.STABLE
    assert (stability.sensitivity.runs, stability.sensitivity.flipped) == (14, 0)
    assert stability.what_would_make_go == []


def test_pivot_gets_the_smallest_change_to_go() -> None:
    values = {**EXAMPLE, "competition": 1.0}
    stability = ENGINE.whatif(EngineWhatIfRequest(base=request(scores=scores(values))))
    assert stability.verdict is VerdictLabel.PIVOT
    assert (
        stability.what_would_make_go
        and stability.what_would_make_go[0].new_verdict is VerdictLabel.GO
    )


def test_feasibility_gate_what_if_names_the_hours() -> None:
    stability = ENGINE.whatif(EngineWhatIfRequest(base=request(estimated_effort_hours=300)))
    assert "60 hours" in stability.what_would_make_go[0].change


def test_same_input_same_output() -> None:
    a = ENGINE.whatif(EngineWhatIfRequest(base=request())).model_dump()
    b = ENGINE.whatif(EngineWhatIfRequest(base=request())).model_dump()
    assert a == b


# --- config and service ------------------------------------------------------------------


def test_rules_come_from_the_config_map_file() -> None:
    config = load_config()
    assert config.thresholds.T_go == 70 and config.thresholds.T_no == 50
    assert all(sum(w.model_dump().values()) == 100 for w in config.weights.values())


def test_verdict_service() -> None:
    with TestClient(create_verdict_app()) as client:
        body = request().model_dump(mode="json")
        verdict = client.post("/verdict", json=body).json()
        assert verdict["verdict"] == "GO" and verdict["versions"]["engine"] == "m11@v1"
        whatif = client.post("/whatif", json={"base": body}).json()
        assert whatif["stability"] == "BORDERLINE"
        assert client.get("/rules").json()["thresholds"]["T_go"] == 70
