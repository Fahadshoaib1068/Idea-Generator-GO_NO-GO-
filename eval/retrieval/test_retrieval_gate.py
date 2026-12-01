"""CI retrieval quality gate (Guide Section 8.1): ``pytest eval/retrieval -q``.

Builds a fresh knowledge base from the committed snapshot with the real models
(all-MiniLM-L6-v2 embeddings in an on-disk Chroma, cross-encoder reranking),
runs the hand-written queries and fails if the deployed configuration (hybrid
search + reranking) scores below ``baseline.json`` minus a small tolerance.
No live API and no credentials are involved.
"""

from __future__ import annotations

import asyncio
import importlib.util
import json
import os
from pathlib import Path
from typing import Any

import pytest

HERE = Path(__file__).resolve().parent
TOLERANCE = 0.02
GATED = ("recall@5", "recall@10", "mrr@10")


def _models_installed() -> bool:
    return all(importlib.util.find_spec(m) for m in ("chromadb", "sentence_transformers"))


@pytest.fixture(scope="module")
def result() -> dict[str, Any]:
    if not _models_installed():
        if os.environ.get("RETRIEVAL_GATE_REQUIRED") == "1":
            pytest.fail("requirements-kb.txt is not installed, but the gate is required here")
        pytest.skip("install requirements-kb.txt to run the retrieval gate")
    from services.kb.evaluate import evaluate

    data: dict[str, Any] = asyncio.run(evaluate())
    out = Path(os.environ.get("RETRIEVAL_RESULT_PATH", HERE.parents[1] / "eval/results"))
    out.mkdir(parents=True, exist_ok=True)
    (out / "retrieval.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return data


def test_snapshot_and_queries_are_consistent() -> None:
    queries = json.loads((HERE / "queries.json").read_text("utf-8"))["queries"]
    ids = {
        json.loads(line)["id"] for line in (HERE / "cards.jsonl").read_text("utf-8").splitlines()
    }
    assert len(queries) >= 20, "the description asks for at least 20 hand-written queries"
    assert len({q["id"] for q in queries}) == len(queries)
    for q in queries:
        assert q["relevant"], f"{q['id']} has no relevant card"
        assert set(q["relevant"]) <= ids, f"{q['id']} names cards missing from the snapshot"
    sources = {
        json.loads(line)["source"]
        for line in (HERE / "cards.jsonl").read_text("utf-8").splitlines()
    }
    assert len(sources) >= 3, "the snapshot covers at least three sources"


def test_hybrid_rerank_meets_the_baseline(result: dict[str, Any]) -> None:
    baseline = json.loads((HERE / "baseline.json").read_text("utf-8"))["hybrid_rerank"]
    measured = result["modes"]["hybrid_rerank"]["metrics"]
    drops = {
        metric: (measured[metric], baseline[metric])
        for metric in GATED
        if measured[metric] < baseline[metric] - TOLERANCE
    }
    assert not drops, f"retrieval quality fell below the baseline (measured, baseline): {drops}"


def test_reranking_is_actually_used(result: dict[str, Any]) -> None:
    assert result["reranker"] != "fusion-order", "the cross-encoder failed to load"
