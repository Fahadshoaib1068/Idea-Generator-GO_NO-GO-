from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from schemas import (
    Dimension,
    DimensionScore,
    Thresholds,
    TraceKind,
    TraceRecord,
    Verdict,
    VerdictLabel,
    Weights,
)


class TestDimensionScore:
    def test_guide_example_is_valid(self, score_data: dict[str, Any]) -> None:
        score = DimensionScore.model_validate(score_data)
        assert score.dimension is Dimension.DEMAND_PAIN
        assert score.features["n_sources"] == 4

    def test_score_without_evidence_rejected(self, score_data: dict[str, Any]) -> None:
        score_data["evidence_ids"] = []
        with pytest.raises(ValidationError, match="evidence"):
            DimensionScore.model_validate(score_data)

    def test_abstention_without_evidence_allowed(self, score_data: dict[str, Any]) -> None:
        score_data.update(evidence_ids=[], abstained=True, confidence=0, score=0)
        assert DimensionScore.model_validate(score_data).abstained

    def test_abstention_must_have_zero_confidence(self, score_data: dict[str, Any]) -> None:
        score_data.update(evidence_ids=[], abstained=True, confidence=0.4)
        with pytest.raises(ValidationError, match="confidence"):
            DimensionScore.model_validate(score_data)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("score", 5.5),
            ("score", -0.1),
            ("confidence", 1.2),
            ("dimension", "vibes"),
            ("rubric_version", "demand_pain_v3"),
            ("evidence_ids", ["not-an-id"]),
            ("model", ""),
        ],
    )
    def test_invalid_values_rejected(
        self, score_data: dict[str, Any], field: str, value: object
    ) -> None:
        score_data[field] = value
        with pytest.raises(ValidationError):
            DimensionScore.model_validate(score_data)

    def test_rubric_must_match_dimension(self, score_data: dict[str, Any]) -> None:
        score_data["rubric_version"] = "risk@v1"
        with pytest.raises(ValidationError, match="rubric_version"):
            DimensionScore.model_validate(score_data)

    def test_duplicate_evidence_ids_rejected(self, score_data: dict[str, Any]) -> None:
        score_data["evidence_ids"] = ["card_8f21#c2", "card_8f21#c2"]
        with pytest.raises(ValidationError, match="duplicates"):
            DimensionScore.model_validate(score_data)


class TestWeightsAndThresholds:
    @pytest.mark.parametrize(
        "preset",
        [
            (25, 20, 20, 15, 15, 5),  # startup
            (15, 15, 15, 25, 10, 20),  # portfolio
            (10, 10, 15, 35, 10, 20),  # course project
        ],
    )
    def test_description_presets_are_valid(self, preset: tuple[int, ...]) -> None:
        names = [d.value for d in Dimension]
        weights = Weights.model_validate(dict(zip(names, preset, strict=True)))
        assert weights.for_dimension(Dimension.FEASIBILITY) == preset[3]

    def test_weights_must_sum_to_100(self) -> None:
        with pytest.raises(ValidationError, match="add to 100"):
            Weights(
                demand_pain=20,
                competition=20,
                differentiation=20,
                feasibility=20,
                risk=20,
                learning=20,
            )

    def test_threshold_defaults_match_description(self) -> None:
        thresholds = Thresholds()
        assert (thresholds.T_go, thresholds.T_no, thresholds.floor) == (70, 50, 1.5)

    def test_t_no_above_t_go_rejected(self) -> None:
        with pytest.raises(ValidationError, match="T_no"):
            Thresholds(T_go=60, T_no=65)


class TestVerdict:
    def test_guide_example_is_valid(self, verdict_data: dict[str, Any]) -> None:
        verdict = Verdict.model_validate(verdict_data)
        assert verdict.verdict is VerdictLabel.GO
        assert verdict.gates.failed() == []

    def test_label_values_match_guide(self) -> None:
        assert {v.value for v in VerdictLabel} == {"GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE"}

    def test_flipped_sensitivity_must_be_borderline(self, verdict_data: dict[str, Any]) -> None:
        verdict_data["stability"] = "STABLE"
        with pytest.raises(ValidationError, match="BORDERLINE"):
            Verdict.model_validate(verdict_data)

    def test_go_with_failed_gate_rejected(self, verdict_data: dict[str, Any]) -> None:
        verdict_data["gates"]["risk"] = "fail"
        with pytest.raises(ValidationError, match="gate"):
            Verdict.model_validate(verdict_data)

    def test_pivot_needs_weakest_dimension(self, verdict_data: dict[str, Any]) -> None:
        verdict_data.update(verdict="PIVOT", weakest_dimension=None)
        with pytest.raises(ValidationError, match="weakest"):
            Verdict.model_validate(verdict_data)

    def test_insufficient_evidence_without_score(self, verdict_data: dict[str, Any]) -> None:
        verdict_data.update(
            verdict="INSUFFICIENT_EVIDENCE",
            score=None,
            scores=[],
            stability="STABLE",
            sensitivity={"runs": 0, "flipped": 0},
            gates={"evidence": "fail"},
            reasons=["Only 1 source on 1 platform; need 3 sources on 2 platforms"],
        )
        verdict = Verdict.model_validate(verdict_data)
        assert verdict.gates.failed() == ["evidence"]

    def test_duplicate_dimensions_rejected(
        self, verdict_data: dict[str, Any], score_data: dict[str, Any]
    ) -> None:
        verdict_data["scores"] = [score_data, score_data]
        with pytest.raises(ValidationError, match="at most once"):
            Verdict.model_validate(verdict_data)

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("verdict", "MAYBE"),
            ("score", 101),
            ("confidence", -0.1),
            ("version", 0),
            ("idea_id", "5"),
            ("sensitivity", {"runs": 2, "flipped": 3}),
        ],
    )
    def test_invalid_values_rejected(
        self, verdict_data: dict[str, Any], field: str, value: object
    ) -> None:
        verdict_data[field] = value
        with pytest.raises(ValidationError):
            Verdict.model_validate(verdict_data)


class TestTraceRecord:
    def test_guide_example_is_valid(self, trace_data: dict[str, Any]) -> None:
        trace = TraceRecord.model_validate(trace_data)
        assert trace.kind is TraceKind.TOOL_CALL
        assert trace.timestamp.year == 2026

    def test_serialises_time_as_ts(self, trace_data: dict[str, Any]) -> None:
        dumped = TraceRecord.model_validate(trace_data).model_dump(mode="json")
        assert "ts" in dumped
        assert "timestamp" not in dumped

    def test_accepts_python_field_name(self, trace_data: dict[str, Any]) -> None:
        trace_data["timestamp"] = trace_data.pop("ts")
        assert TraceRecord.model_validate(trace_data).timestamp.year == 2026

    def test_timestamp_defaults_to_now(self, trace_data: dict[str, Any]) -> None:
        del trace_data["ts"]
        assert TraceRecord.model_validate(trace_data).timestamp.tzinfo is not None

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("kind", "thinking"),
            ("tokens_in", -1),
            ("cost_usd", -0.01),
            ("run_id", "90"),
            ("parent_step", 12),
        ],
    )
    def test_invalid_values_rejected(
        self, trace_data: dict[str, Any], field: str, value: object
    ) -> None:
        trace_data[field] = value
        with pytest.raises(ValidationError):
            TraceRecord.model_validate(trace_data)

    def test_tool_call_needs_tool(self, trace_data: dict[str, Any]) -> None:
        trace_data["tool"] = None
        with pytest.raises(ValidationError, match="tool"):
            TraceRecord.model_validate(trace_data)

    def test_llm_call_needs_model(self, trace_data: dict[str, Any]) -> None:
        trace_data.update(kind="llm_call", model=None)
        with pytest.raises(ValidationError, match="model"):
            TraceRecord.model_validate(trace_data)
