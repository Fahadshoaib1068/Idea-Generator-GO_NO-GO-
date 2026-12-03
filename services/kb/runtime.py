"""M6 wiring: settings and the objects the service and the ingestion job share."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal

from pydantic import Field, SecretStr, ValidationInfo, field_validator
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from services.common.config import ServiceSettings
from services.kb.embeddings import (
    DEFAULT_EMBEDDING_MODEL,
    Embedder,
    HashingEmbedder,
    SentenceTransformerEmbedder,
)
from services.kb.ingest import Ingestor
from services.kb.rerank import (
    DEFAULT_RERANK_MODEL,
    CrossEncoderReranker,
    FusionOrderReranker,
    Reranker,
)
from services.kb.retriever import HybridRetriever, RetrievalConfig
from services.kb.vectorstore import ChromaVectorStore, InMemoryVectorStore, VectorStore
from services.storage.cache import Cache, CacheStats, InMemoryCache, RedisCache, RetrievalCache
from services.storage.database import create_engine, create_session_factory
from services.storage.models import Base

logger = logging.getLogger(__name__)

DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///./local-dev.db"


class KbSettings(ServiceSettings):
    service_name: str = "kb"
    # Cards live in the shared M2 PostgreSQL (SQLite file for local runs).
    database_url: SecretStr = SecretStr(DEFAULT_DATABASE_URL)
    db_auto_create: bool = True  # SQLite development only; PostgreSQL uses Alembic
    redis_url: SecretStr | None = None
    retrieval_cache_ttl_seconds: int = Field(default=3_600, ge=1)
    # Vector store: a Chroma server (Kubernetes) or an on-disk Chroma (laptop, CI).
    vector_store: Literal["chroma", "memory"] = "chroma"
    chroma_host: str | None = None
    chroma_port: int = 8000
    chroma_path: str = "data/chroma"
    # Models: real ones by default; "hashing" / "none" exist for fast offline tests.
    kb_embedder: Literal["sentence-transformers", "hashing"] = "sentence-transformers"
    kb_embedding_model: str = DEFAULT_EMBEDDING_MODEL
    kb_reranker: Literal["cross-encoder", "none"] = "cross-encoder"
    kb_rerank_model: str = DEFAULT_RERANK_MODEL
    kb_candidates: int = Field(default=50, ge=5, le=500)
    kb_rerank_top: int = Field(default=30, ge=1, le=200)
    scout_snapshot_path: str = "data/snapshots/cards.jsonl"

    @field_validator("database_url", "redis_url", "chroma_host", mode="before")
    @classmethod
    def _empty_means_unset(cls, value: object, info: ValidationInfo) -> object:
        raw = value.get_secret_value() if isinstance(value, SecretStr) else value
        if isinstance(raw, str) and not raw.strip():
            return DEFAULT_DATABASE_URL if info.field_name == "database_url" else None
        return value


def build_embedder(settings: KbSettings) -> Embedder:
    if settings.kb_embedder == "hashing":
        return HashingEmbedder()
    return SentenceTransformerEmbedder(settings.kb_embedding_model)


def build_reranker(settings: KbSettings) -> Reranker:
    if settings.kb_reranker == "none":
        return FusionOrderReranker()
    try:
        return CrossEncoderReranker(settings.kb_rerank_model)
    except Exception:
        # Search still works in fused order; the fallback is logged and visible in /stats.
        logger.warning("reranker unavailable, using fusion order", exc_info=True)
        return FusionOrderReranker()


def build_store(settings: KbSettings) -> VectorStore:
    if settings.vector_store == "memory":
        return InMemoryVectorStore()
    return ChromaVectorStore(
        path=settings.chroma_path, host=settings.chroma_host, port=settings.chroma_port
    )


@dataclass
class KbRuntime:
    settings: KbSettings
    engine: AsyncEngine
    sessions: async_sessionmaker[AsyncSession]
    store: VectorStore
    cache: Cache
    stats: CacheStats
    _embedder: Embedder | None = None
    _reranker: Reranker | None = None
    _retriever: HybridRetriever | None = None

    @property
    def embedder(self) -> Embedder:
        # Loaded on first use: jobs that only read stored vectors (M7) never load it.
        if self._embedder is None:
            self._embedder = build_embedder(self.settings)
        return self._embedder

    def ingestor(self) -> Ingestor:
        return Ingestor(self.sessions, self.store, self.embedder)

    @property
    def reranker(self) -> Reranker:
        if self._reranker is None:
            self._reranker = build_reranker(self.settings)
        return self._reranker

    def retriever(self) -> HybridRetriever:
        if self._retriever is None:
            self._retriever = HybridRetriever(
                self.sessions,
                self.store,
                self.embedder,
                self.reranker,
                cache=RetrievalCache(
                    self.cache, self.settings.retrieval_cache_ttl_seconds, self.stats
                ),
                config=RetrievalConfig(
                    candidates=self.settings.kb_candidates,
                    rerank_top=self.settings.kb_rerank_top,
                ),
            )
        return self._retriever

    async def close(self) -> None:
        if isinstance(self.cache, RedisCache):
            await self.cache.close()
        await self.engine.dispose()


async def build_runtime(
    settings: KbSettings,
    *,
    create_tables: bool = False,
    store: VectorStore | None = None,
    embedder: Embedder | None = None,
    reranker: Reranker | None = None,
    cache: Cache | None = None,
) -> KbRuntime:
    url = settings.database_url.get_secret_value()
    engine = create_engine(url)
    if create_tables and url.startswith("sqlite"):
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
    if cache is None:
        cache = (
            RedisCache.from_url(settings.redis_url.get_secret_value())
            if settings.redis_url is not None
            else InMemoryCache()
        )
    return KbRuntime(
        settings=settings,
        engine=engine,
        sessions=create_session_factory(engine),
        store=store or build_store(settings),
        cache=cache,
        stats=CacheStats(),
        _embedder=embedder,
        _reranker=reranker,
    )
