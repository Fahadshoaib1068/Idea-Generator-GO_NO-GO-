"""Threshold tuning on a labelled set (Guide Section 10)."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "verdict_tests"))

from test_engine import request, scores

from schemas.verdict import Thresholds
from services.agentops.tune import Case, load_cases, tune

HIGH = {
    d: 5.0
    for d in ("demand_pain", "competition", "differentiation", "feasibility", "risk", "learning")
}


def test_tuning_moves_t_go_when_a_close_go_was_labelled_pivot() -> None:
    cases = [
        Case("a", "PIVOT", request()),  # worked example: 70.5, GO with T_go 70
        Case("b", "GO", request(scores=scores(HIGH))),
        Case(
            "c",
            "PIVOT",
            request(scores=scores({**HIGH, "competition": 1.0, "differentiation": 2.0})),
        ),
    ]
    result = tune(cases, Thresholds())
    assert result["after"]["agreement"] >= result["before"]["agreement"]
    assert result["after"]["agreement"] == 1.0
    assert result["after"]["thresholds"]["T_go"] > 70.5
    assert result["changed"] is True


def test_nothing_changes_when_the_current_values_already_agree() -> None:
    result = tune([Case("b", "GO", request(scores=scores(HIGH)))], Thresholds())
    assert result["changed"] is False
    assert result["after"]["thresholds"] == Thresholds().model_dump()


def test_cases_come_only_from_labelled_rows_with_an_m11_input() -> None:
    rows = [
        {"id": "x", "human": "GO", "verdict_request": request().model_dump(mode="json")},
        {"id": "y", "human": None, "verdict_request": request().model_dump(mode="json")},
        {"id": "z", "human": "GO", "verdict_request": None},
    ]
    assert [c.id for c in load_cases({"rows": rows})] == ["x"]
