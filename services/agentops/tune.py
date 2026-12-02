"""Tune the M11 thresholds against a labelled set (Guide Section 10).

The evaluation harness (``evaluate``) runs the agents once per labelled idea and
keeps each run's final M11 input. Tuning then only re-runs the deterministic
engine with other thresholds, so it is fast, free and repeatable:

    python -m services.agentops.tune --eval eval/results/verdict_eval_before.json

It searches a coarse grid of T_go, T_no and floor and keeps the values with the
best agreement, counting a **false GO** (system GO, people NO-GO) as two errors.
Ties go to the values closest to the current ones, and the grid is coarse on
purpose, so the result is not fitted too tightly to the labelled set. The report
has the confusion matrix before and after; copy the chosen values into
``config/verdict.yaml`` (the ConfigMap) only after checking them.
"""

from __future__ import annotations

import argparse
import itertools
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from schemas.api import VerdictRequest
from schemas.verdict import Thresholds, VerdictLabel
from services.verdict.engine import VerdictEngine

ROOT = Path(__file__).resolve().parents[2]
LABELS = [v.value for v in VerdictLabel]
T_GO_GRID = [60.0, 62.5, 65.0, 67.5, 70.0, 72.5, 75.0, 77.5, 80.0]
T_NO_GRID = [40.0, 42.5, 45.0, 47.5, 50.0, 52.5, 55.0, 57.5, 60.0]
FLOOR_GRID = [1.0, 1.5, 2.0, 2.5]
FALSE_GO_COST = 2  # a false GO counts as two errors


@dataclass(frozen=True)
class Case:
    id: str
    human: str
    request: VerdictRequest


@dataclass
class Outcome:
    thresholds: Thresholds
    matrix: dict[str, dict[str, int]]
    agreement: float
    false_go: int
    errors: int  # disagreements + extra cost of false GOs

    def summary(self) -> dict[str, Any]:
        return {
            "thresholds": self.thresholds.model_dump(),
            "agreement": round(self.agreement, 3),
            "false_go": self.false_go,
            "weighted_errors": self.errors,
            "confusion_matrix": self.matrix,
        }


def load_cases(report: dict[str, Any]) -> list[Case]:
    cases = []
    for row in report.get("rows", []):
        if row.get("human") and row.get("verdict_request"):
            request = VerdictRequest.model_validate(row["verdict_request"])
            cases.append(Case(row["id"], row["human"], request))
    return cases


def score_with(engine: VerdictEngine, cases: list[Case], thresholds: Thresholds) -> Outcome:
    matrix = {h: dict.fromkeys(LABELS, 0) for h in LABELS}
    agree = false_go = 0
    for case in cases:
        request = case.request.model_copy(update={"thresholds": thresholds})
        system = engine.verdict(request).verdict.value
        matrix[case.human][system] += 1
        agree += system == case.human
        false_go += system == "GO" and case.human == "NO-GO"
    n = max(len(cases), 1)
    errors = (len(cases) - agree) + (FALSE_GO_COST - 1) * false_go
    return Outcome(thresholds, matrix, agree / n, false_go, errors)


def tune(
    cases: list[Case], current: Thresholds, engine: VerdictEngine | None = None
) -> dict[str, Any]:
    engine = engine or VerdictEngine()
    before = score_with(engine, cases, current)

    def distance(t: Thresholds) -> float:
        return (
            abs(t.T_go - current.T_go) / 10
            + abs(t.T_no - current.T_no) / 10
            + abs(t.floor - current.floor)
        )

    best = before
    for t_go, t_no, floor in itertools.product(T_GO_GRID, T_NO_GRID, FLOOR_GRID):
        if t_no >= t_go:
            continue
        candidate = score_with(engine, cases, Thresholds(T_go=t_go, T_no=t_no, floor=floor))
        key = (candidate.errors, distance(candidate.thresholds))
        if key < (best.errors, distance(best.thresholds)):
            best = candidate
    return {
        "cases": len(cases),
        "before": before.summary(),
        "after": best.summary(),
        "changed": best.thresholds != current,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m services.agentops.tune")
    parser.add_argument("--eval", default=str(ROOT / "eval" / "results" / "verdict_eval.json"))
    parser.add_argument("--out", default=str(ROOT / "eval" / "results" / "verdict_tuning.json"))
    args = parser.parse_args(argv)
    report = json.loads(Path(args.eval).read_text(encoding="utf-8"))
    engine = VerdictEngine()
    result = {
        "eval_file": args.eval,
        "label_source": report.get("label_source", "human"),
        **tune(load_cases(report), engine.config.thresholds, engine),
    }
    Path(args.out).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: v for k, v in result.items() if k not in {"before", "after"}}, indent=2))
    print("before:", result["before"]["thresholds"], result["before"]["agreement"])
    print("after: ", result["after"]["thresholds"], result["after"]["agreement"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
