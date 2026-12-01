"""M6 hybrid search: vector + keyword, rank fusion, reranking, filters, cache.

1. **Filters** (source, published date range, niche) restrict which chunks count.
2. **Vector search** (Chroma, all-MiniLM-L6-v2) and **keyword search** (BM25)
   each return their best ``candidates`` chunks.
3. **Reciprocal rank fusion** merges the two lists (``1 / (rrf_k + rank)``), so a
   chunk that is good in either list rises without tuning score scales.
4. **Reranking**: a cross-encoder re-orders the top ``rerank_top`` fused chunks.
5. **One hit per card** (its best chunk), then ``top_k``. Each hit is an
   ``EvidenceItem`` whose id is the chunk id, so every citation names its card.

Results are cached in Redis under a key that includes the index version, which
changes after every ingestion run, so stale results are never served.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from schemas.api import SearchHit, SearchRequest, SearchResponse
from schemas.cards import EvidenceItem
from services.kb.embeddings import Embedder
from services.kb.keyword import BM25Index
from services.kb.repository import CardRepository
from services.kb.rerank import Reranker
from services.kb.vectorstore import ChunkRecord, VectorQuery, VectorStore, date_int
from services.storage.cache import RetrievalCache


@dataclass(frozen=True)
class RetrievalConfig:
    candidates: int = 50
    rerank_top: int = 30
    rrf_k: int = 60
    version_check_seconds: float = 30.0
    # Ablations for the retrieval evaluation (vector only, keyword only, hybrid).
    use_vector: bool = True
    use_keyword: bool = True


def rrf(rankings: list[list[str]], k: int) -> list[tuple[str, float]]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            scores[item] = scores.get(item, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda pair: (-pair[1], pair[0]))


class HybridRetriever:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        store: VectorStore,
        embedder: Embedder,
        reranker: Reranker,
        *,
        cache: RetrievalCache | None = None,
        config: RetrievalConfig | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.sessions = sessions
        self.store = store
        self.embedder = embedder
        self.reranker = reranker
        self.cache = cache
        self.config = config or RetrievalConfig()
        self._clock = clock
        self._bm25 = BM25Index()
        self._records: dict[str, ChunkRecord] = {}
        self._version: str | None = None
        self._checked_at = float("-inf")
        self._lock = asyncio.Lock()

    @property
    def index_version(self) -> str | None:
        return self._version

    async def refresh(self, force: bool = False) -> str:
        """Rebuild the keyword index when an ingestion run has changed the data."""
        if (
            not force
            and self._version
            and self._clock() - self._checked_at < (self.config.version_check_seconds)
        ):
            return self._version
        async with self._lock:
            async with self.sessions() as session:
                version = await CardRepository(session).index_version()
            self._checked_at = self._clock()
            if force or version != self._version:
                records = await asyncio.to_thread(self.store.all_records)
                index = BM25Index()
                index.build((r.chunk_id, r.text) for r in records)
                self._records = {r.chunk_id: r for r in records}
                self._bm25 = index
                self._version = version
            return version

    def _allowed(self, request: SearchRequest) -> tuple[set[str] | None, VectorQuery | None]:
        f = request.filters
        sources = tuple(s.value for s in f.sources)
        start = date_int(f.published_after.date()) if f.published_after else None
        end = date_int(f.published_before.date()) if f.published_before else None
        niches = {n.strip().lower() for n in f.niches if n.strip()}
        if not (sources or start or end or niches):
            return None, None
        query = VectorQuery([], 0, sources, start, end)
        allowed = {
            cid
            for cid, record in self._records.items()
            if (not sources or record.source in sources)
            and (start is None or record.published >= start)
            and (end is None or (record.published and record.published <= end))
            and (not niches or niches & set(record.niches))
        }
        return allowed, query

    async def search(self, request: SearchRequest) -> SearchResponse:
        version = await self.refresh()
        if self.cache is not None:
            cached = await self.cache.get(request, version)
            if cached.hit and cached.value is not None:
                return cached.value
        response = await self._search(request)
        if self.cache is not None:
            await self.cache.set(request, version, response)
        return response

    async def _search(self, request: SearchRequest) -> SearchResponse:
        allowed, base = self._allowed(request)
        if allowed is not None and not allowed:
            return SearchResponse(hits=[])
        n = self.config.candidates
        vector_ids: list[str] = []
        if self.config.use_vector:
            (embedding,) = await asyncio.to_thread(self.embedder.embed, [request.query])
            vector_query = VectorQuery(
                embedding,
                # Niche filters are applied after the vector query, so fetch extra.
                n * 4 if request.filters.niches else n,
                base.sources if base else (),
                base.published_from if base else None,
                base.published_to if base else None,
            )
            vector_hits = await asyncio.to_thread(self.store.query, vector_query)
            vector_ids = [cid for cid, _ in vector_hits if allowed is None or cid in allowed][:n]
        keyword_ids: list[str] = []
        if self.config.use_keyword:
            keyword_ids = [cid for cid, _ in self._bm25.search(request.query, n, allowed)]
        fused = rrf([vector_ids, keyword_ids], self.config.rrf_k)
        candidates = [
            (cid, self._records[cid].text)
            for cid, _ in fused[: self.config.rerank_top]
            if cid in self._records
        ]
        ranked = await asyncio.to_thread(self.reranker.rerank, request.query, candidates)

        best: dict[str, tuple[str, float]] = {}
        order: list[str] = []
        for chunk_id, score in ranked:
            card_id = self._records[chunk_id].card_id
            if card_id not in best:
                best[card_id] = (chunk_id, score)
                order.append(card_id)
        async with self.sessions() as session:
            cards = await CardRepository(session).get_many(order)
        now = datetime.now(UTC)
        hits = []
        for card_id in order:
            stored = cards.get(card_id)
            if stored is None:
                continue  # chunk without a card (interrupted ingestion): never cited
            chunk_id, score = best[card_id]
            hits.append(
                SearchHit(
                    evidence=EvidenceItem(
                        evidence_id=chunk_id,
                        card_id=card_id,
                        quote=self._records[chunk_id].text[:2000],
                        source=stored.card.source,
                        url=stored.card.url,
                        retrieved_at=now,
                    ),
                    score=round(score, 6),
                )
            )
            if len(hits) == request.top_k:
                break
        return SearchResponse(hits=hits)
