"""Retrieval quality on the hand-written queries (Description Section 4, M6).

Loads the committed snapshot (``eval/retrieval/cards.jsonl``) into a fresh
knowledge base, runs every query in ``eval/retrieval/queries.json`` and scores
the ranked cards against the cards marked relevant:

- ``recall@k``: relevant cards in the top k, divided by min(k, relevant cards),
  so a query with 30 relevant cards can still reach 1.0 at k = 5;
- ``mrr@10``: 1 / rank of the first relevant card (0 if none in the top 10);
- ``hit@5``: share of queries with at least one relevant card in the top 5.

Four configurations are measured, so the report can show what each part adds:
vector only, keyword only, hybrid (fusion), and hybrid + reranking (the
deployed one, which the CI gate checks against ``baseline.json``)::

    python -m services.kb.evaluate            # real models, writes eval/results/retrieval.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from schemas.api import SearchRequest
from services.kb.embeddings import Embedder
from services.kb.ingest import read_snapshot
from services.kb.rerank import FusionOrderReranker, Reranker
from services.kb.retriever import HybridRetriever, RetrievalConfig
from services.kb.runtime import KbSettings, build_runtime
from services.kb.vectorstore import VectorStore

ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = ROOT / "eval" / "retrieval"
TOP_K = 10


@dataclass(frozen=True)
class Query:
    id: str
    query: str
    relevant: frozenset[str]


def load_queries(path: Path = EVAL_DIR / "queries.json") -> list[Query]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [Query(q["id"], q["query"], frozenset(q["relevant"])) for q in data["queries"]]


def score(ranked: list[str], relevant: frozenset[str]) -> dict[str, float]:
    def recall(k: int) -> float:
        return len(relevant & set(ranked[:k])) / min(k, len(relevant))

    first = next((i for i, cid in enumerate(ranked[:TOP_K], 1) if cid in relevant), None)
    return {
        "recall@5": recall(5),
        "recall@10": recall(10),
        "mrr@10": 1.0 / first if first else 0.0,
        "hit@5": 1.0 if relevant & set(ranked[:5]) else 0.0,
    }


def mean(rows: list[dict[str, float]]) -> dict[str, float]:
    return {key: round(sum(r[key] for r in rows) / len(rows), 4) for key in rows[0]}


async def evaluate(
    *,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    store: VectorStore | None = None,
    cards_path: Path = EVAL_DIR / "cards.jsonl",
    queries: list[Query] | None = None,
) -> dict[str, Any]:
    queries = queries or load_queries()
    # Chroma keeps its files open on Windows, so cleanup errors are ignored.
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        settings = KbSettings.model_validate(
            {
                "database_url": f"sqlite+aiosqlite:///{Path(tmp, 'eval.db').as_posix()}",
                "chroma_path": str(Path(tmp, "chroma")),
                "chroma_host": None,
                "redis_url": None,
                "log_json": False,
            }
        )
        rt = await build_runtime(
            settings, create_tables=True, store=store, embedder=embedder, reranker=reranker
        )
        try:
            cards, invalid = read_snapshot(cards_path)
            report = await rt.ingestor().ingest(cards, invalid=invalid)
            modes = {
                "vector": (RetrievalConfig(use_keyword=False), FusionOrderReranker()),
                "keyword": (RetrievalConfig(use_vector=False), FusionOrderReranker()),
                "hybrid": (RetrievalConfig(), FusionOrderReranker()),
                "hybrid_rerank": (RetrievalConfig(), rt.reranker),
            }
            results: dict[str, Any] = {}
            for name, (config, mode_reranker) in modes.items():
                retriever = HybridRetriever(
                    rt.sessions, rt.store, rt.embedder, mode_reranker, config=config
                )
                per_query: dict[str, dict[str, Any]] = {}
                rows: list[dict[str, float]] = []
                for q in queries:
                    response = await retriever.search(SearchRequest(query=q.query, top_k=TOP_K))
                    ranked = [hit.evidence.card_id for hit in response.hits]
                    rows.append(score(ranked, q.relevant))
                    per_query[q.id] = {**rows[-1], "top5": ranked[:5]}
                results[name] = {
                    "metrics": mean(rows),
                    "per_query": per_query,
                }
            return {
                "cards": report.added,
                "queries": len(queries),
                "embedding_model": rt.embedder.name,
                "reranker": rt.reranker.name,
                "modes": results,
            }
        finally:
            await rt.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m services.kb.evaluate")
    parser.add_argument("--out", default=str(ROOT / "eval" / "results" / "retrieval.json"))
    args = parser.parse_args(argv)
    result = asyncio.run(evaluate())
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    for name, mode in result["modes"].items():
        print(f"{name:14s} {mode['metrics']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
