from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from schemas import Compute, EvidenceItem, Goal, IdeaCard, Source, Stage, StudentProfile


class TestStudentProfile:
    def test_guide_example_is_valid(self, profile_data: dict[str, Any]) -> None:
        profile = StudentProfile.model_validate(profile_data)
        assert profile.goal is Goal.PORTFOLIO
        assert profile.compute is Compute.LAPTOP
        assert profile.total_hours == 10 * 12 * 2

    def test_tags_are_normalised(self, profile_data: dict[str, Any]) -> None:
        profile_data["skills"] = [" Python", "python", "", "React "]
        assert StudentProfile.model_validate(profile_data).skills == ["python", "react"]

    def test_defaults(self) -> None:
        profile = StudentProfile(user_id="u_1", hours_per_week=5, weeks_available=4, goal="startup")
        assert profile.team_size == 1
        assert profile.compute is Compute.LAPTOP
        assert profile.skills == []

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("user_id", "12"),
            ("hours_per_week", 0),
            ("hours_per_week", 200),
            ("weeks_available", 0),
            ("team_size", 0),
            ("compute", "supercomputer"),
            ("goal", "fun"),
        ],
    )
    def test_invalid_values_rejected(
        self, profile_data: dict[str, Any], field: str, value: object
    ) -> None:
        profile_data[field] = value
        with pytest.raises(ValidationError):
            StudentProfile.model_validate(profile_data)

    def test_unknown_field_rejected(self, profile_data: dict[str, Any]) -> None:
        profile_data["salary"] = 1
        with pytest.raises(ValidationError):
            StudentProfile.model_validate(profile_data)

    def test_missing_goal_rejected(self, profile_data: dict[str, Any]) -> None:
        del profile_data["goal"]
        with pytest.raises(ValidationError):
            StudentProfile.model_validate(profile_data)


class TestIdeaCard:
    def test_valid_card(self, card_data: dict[str, Any]) -> None:
        card = IdeaCard.model_validate(card_data)
        assert card.source is Source.HACKERNEWS
        assert card.stage is Stage.LAUNCHED

    def test_json_round_trip(self, card_data: dict[str, Any]) -> None:
        card = IdeaCard.model_validate(card_data)
        again = IdeaCard.model_validate_json(card.model_dump_json())
        assert again == card

    def test_optional_fields(self, card_data: dict[str, Any]) -> None:
        for key in ("funding_usd", "published_at", "problem", "customer", "stage", "text"):
            card_data.pop(key)
        card = IdeaCard.model_validate(card_data)
        assert card.funding_usd is None
        assert card.stage is Stage.UNKNOWN

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("id", "8f21"),
            ("name", ""),
            ("funding_usd", -1),
            ("source", "myspace"),
            ("url", "not a url"),
            ("stage", "unicorn"),
            ("fetched_at", "yesterday"),
        ],
    )
    def test_invalid_values_rejected(
        self, card_data: dict[str, Any], field: str, value: object
    ) -> None:
        card_data[field] = value
        with pytest.raises(ValidationError):
            IdeaCard.model_validate(card_data)

    def test_published_after_fetched_rejected(self, card_data: dict[str, Any]) -> None:
        card_data["published_at"] = "2026-12-01"
        with pytest.raises(ValidationError, match="published_at"):
            IdeaCard.model_validate(card_data)


class TestEvidenceItem:
    def test_valid(self, evidence_data: dict[str, Any]) -> None:
        item = EvidenceItem.model_validate(evidence_data)
        assert item.evidence_id == "card_8f21#c2"

    def test_evidence_id_must_match_card(self, evidence_data: dict[str, Any]) -> None:
        evidence_data["card_id"] = "card_0000"
        with pytest.raises(ValidationError, match="card_id"):
            EvidenceItem.model_validate(evidence_data)

    @pytest.mark.parametrize("bad_id", ["card_8f21", "card_8f21#2", "8f21#c2", "card_8f21#cX"])
    def test_malformed_evidence_id(self, evidence_data: dict[str, Any], bad_id: str) -> None:
        evidence_data["evidence_id"] = bad_id
        with pytest.raises(ValidationError):
            EvidenceItem.model_validate(evidence_data)

    def test_empty_quote_rejected(self, evidence_data: dict[str, Any]) -> None:
        evidence_data["quote"] = "   "
        with pytest.raises(ValidationError):
            EvidenceItem.model_validate(evidence_data)
