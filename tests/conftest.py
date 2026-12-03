from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Any

import pytest

# Modules that build an app at import time (services.gateway.main) must not
# write a database into the repository during tests.
_TEST_DB_DIR = Path(tempfile.mkdtemp(prefix="idea-validator-tests-"))
os.environ.setdefault("DATABASE_URL", f"sqlite+aiosqlite:///{(_TEST_DB_DIR / 'app.db').as_posix()}")


@pytest.fixture
def profile_data() -> dict[str, Any]:
    # Guide Section 2.1 example.
    return {
        "user_id": "u_12",
        "skills": ["python", "react"],
        "hours_per_week": 10,
        "weeks_available": 12,
        "team_size": 2,
        "compute": "laptop",
        "goal": "portfolio",
        "interests": ["education"],
    }


@pytest.fixture
def card_data() -> dict[str, Any]:
    return {
        "id": "card_8f21",
        "name": "ExampleApp",
        "summary": "One line on what it does",
        "problem": "Export is slow",
        "customer": "Data analysts",
        "niche_tags": ["devtools"],
        "stage": "launched",
        "funding_usd": 1500000,
        "source": "hackernews",
        "url": "https://news.ycombinator.com/item?id=1",
        "published_at": "2026-03-02",
        "fetched_at": "2026-11-10",
        "text": "Cleaned text used for embeddings",
    }


@pytest.fixture
def evidence_data() -> dict[str, Any]:
    return {
        "evidence_id": "card_8f21#c2",
        "card_id": "card_8f21",
        "quote": "Export is slow",
        "source": "hackernews",
        "url": "https://news.ycombinator.com/item?id=1",
        "retrieved_at": "2026-11-20T10:00:00Z",
    }


@pytest.fixture
def score_data() -> dict[str, Any]:
    return {
        "dimension": "demand_pain",
        "score": 3.5,
        "confidence": 0.7,
        "evidence_ids": ["card_8f21#c2", "card_77a1#c0"],
        "features": {"n_sources": 4, "trend_growth": 0.31},
        "reason": "Short explanation that cites the ids above",
        "rubric_version": "demand_pain@v3",
        "model": "scorer-lora@v2",
    }


@pytest.fixture
def verdict_data(score_data: dict[str, Any]) -> dict[str, Any]:
    return {
        "idea_id": "idea_5",
        "version": 2,
        "run_id": "run_90",
        "verdict": "GO",
        "stability": "BORDERLINE",
        "score": 70.5,
        "confidence": 0.74,
        "gates": {"evidence": "pass", "feasibility": "pass", "risk": "pass", "duplicate": "pass"},
        "weights": {
            "demand_pain": 15,
            "competition": 15,
            "differentiation": 15,
            "feasibility": 25,
            "risk": 10,
            "learning": 20,
        },
        "thresholds": {"T_go": 70, "T_no": 50, "floor": 1.5},
        "scores": [score_data],
        "weakest_dimension": "competition",
        "what_would_make_go": [
            {"change": "Narrow to X segment", "new_score": 73.5, "new_verdict": "GO"}
        ],
        "sensitivity": {"runs": 14, "flipped": 3},
        "versions": {"engine": "m11@v1", "rubrics": "r5", "profile_weights": "w2"},
    }


@pytest.fixture
def trace_data() -> dict[str, Any]:
    return {
        "run_id": "run_90",
        "step_id": 12,
        "parent_step": 9,
        "agent": "competition_scorer",
        "kind": "tool_call",
        "tool": "search_kb",
        "input": "...",
        "output": "...",
        "tokens_in": 812,
        "tokens_out": 140,
        "cost_usd": 0.0004,
        "latency_ms": 930,
        "retries": 0,
        "model": "scorer-lora@v2",
        "cache_hit": False,
        "error": None,
        "ts": "2026-11-20T10:00:00Z",
    }
