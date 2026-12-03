"""Reranking: the last step of hybrid search (Description Section 4, M6).

Fusion gives a candidate list from vector and keyword search; a cross-encoder
then reads the query and each candidate together and orders them by relevance.

- ``CrossEncoderReranker``: ``cross-encoder/ms-marco-MiniLM-L-6-v2`` (about 90 MB,
  CPU). Only the top fused candidates are reranked, which keeps it cheap.
- ``FusionOrderReranker``: keeps the fused order. Used in unit tests, and as the
  fallback when the model cannot be loaded (the response says which was used).
"""

from __future__ import annotations

from typing import Any, Protocol

DEFAULT_RERANK_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


class Reranker(Protocol):
    @property
    def name(self) -> str: ...

    def rerank(self, query: str, candidates: list[tuple[str, str]]) -> list[tuple[str, float]]:
        """``candidates`` are (id, text) in fused order; returns (id, score), best first."""
        ...


class FusionOrderReranker:
    name = "fusion-order"

    def rerank(self, query: str, candidates: list[tuple[str, str]]) -> list[tuple[str, float]]:
        n = len(candidates)
        return [(cid, float(n - i)) for i, (cid, _) in enumerate(candidates)]


class CrossEncoderReranker:
    def __init__(self, model_name: str = DEFAULT_RERANK_MODEL) -> None:
        from sentence_transformers import CrossEncoder  # heavy: imported on first use

        self._model: Any = CrossEncoder(model_name, device="cpu", max_length=256)
        self._name = model_name

    @property
    def name(self) -> str:
        return self._name

    def rerank(self, query: str, candidates: list[tuple[str, str]]) -> list[tuple[str, float]]:
        if not candidates:
            return []
        scores = self._model.predict(
            [(query, text) for _, text in candidates], show_progress_bar=False
        )
        ranked = [(cid, float(s)) for (cid, _), s in zip(candidates, scores, strict=True)]
        # Stable: equal scores keep the fused order.
        return sorted(ranked, key=lambda item: -item[1])
