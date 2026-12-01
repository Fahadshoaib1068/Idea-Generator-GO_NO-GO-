"""Vector store for M6 chunks: ChromaDB (Guide Figure 1, "vector store").

Each record is one chunk: id ``<card id>#c<n>``, the chunk text, its embedding
and metadata (card id, source, published and fetched dates as YYYYMMDD
integers, niche tags). Postgres keeps the cards themselves under the same ids.

- ``ChromaVectorStore``: a Chroma server (``CHROMA_HOST``, as on Kubernetes) or an
  embedded, on-disk Chroma (``CHROMA_PATH``, for a laptop or CI).
- ``InMemoryVectorStore``: brute-force cosine search for unit tests.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Protocol

COLLECTION = "kb_chunks"
UNKNOWN_DATE = 0


def date_int(value: date | None) -> int:
    return int(value.strftime("%Y%m%d")) if value else UNKNOWN_DATE


def niches_field(tags: list[str]) -> str:
    """Tags as ``|a|b|`` so one string field can hold a list."""
    return "|" + "|".join(tags) + "|" if tags else ""


@dataclass(frozen=True)
class ChunkRecord:
    chunk_id: str
    card_id: str
    text: str
    source: str
    published: int
    fetched: int
    niches: tuple[str, ...] = field(default_factory=tuple)

    def metadata(self) -> dict[str, str | int]:
        return {
            "card_id": self.card_id,
            "source": self.source,
            "published": self.published,
            "fetched": self.fetched,
            "niches": niches_field(list(self.niches)),
        }

    @classmethod
    def from_metadata(cls, chunk_id: str, text: str, meta: dict[str, Any]) -> ChunkRecord:
        niches = tuple(t for t in str(meta.get("niches", "")).split("|") if t)
        return cls(
            chunk_id=chunk_id,
            card_id=str(meta["card_id"]),
            text=text,
            source=str(meta["source"]),
            published=int(meta.get("published", UNKNOWN_DATE)),
            fetched=int(meta.get("fetched", UNKNOWN_DATE)),
            niches=niches,
        )


@dataclass(frozen=True)
class VectorQuery:
    embedding: list[float]
    k: int
    sources: tuple[str, ...] = ()
    published_from: int | None = None  # inclusive YYYYMMDD
    published_to: int | None = None  # inclusive YYYYMMDD


class VectorStore(Protocol):
    def upsert(self, records: list[ChunkRecord], embeddings: list[list[float]]) -> None: ...

    def delete_card(self, card_id: str) -> None: ...

    def query(self, query: VectorQuery) -> list[tuple[str, float]]: ...

    def all_records(self) -> list[ChunkRecord]: ...

    def embeddings(self, chunk_ids: list[str]) -> dict[str, list[float]]: ...

    def count(self) -> int: ...

    def ping(self) -> bool: ...


def _matches(record: ChunkRecord, query: VectorQuery) -> bool:
    if query.sources and record.source not in query.sources:
        return False
    if query.published_from is not None and record.published < query.published_from:
        return False
    return not (query.published_to is not None and record.published > query.published_to)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return dot / norm if norm else 0.0


class InMemoryVectorStore:
    def __init__(self) -> None:
        self._records: dict[str, tuple[ChunkRecord, list[float]]] = {}

    def upsert(self, records: list[ChunkRecord], embeddings: list[list[float]]) -> None:
        for record, embedding in zip(records, embeddings, strict=True):
            self._records[record.chunk_id] = (record, embedding)

    def delete_card(self, card_id: str) -> None:
        for chunk_id in [k for k, (r, _) in self._records.items() if r.card_id == card_id]:
            del self._records[chunk_id]

    def query(self, query: VectorQuery) -> list[tuple[str, float]]:
        scored = [
            (chunk_id, _cosine(query.embedding, embedding))
            for chunk_id, (record, embedding) in self._records.items()
            if _matches(record, query)
        ]
        scored.sort(key=lambda item: (-item[1], item[0]))
        return scored[: query.k]

    def all_records(self) -> list[ChunkRecord]:
        return [record for record, _ in self._records.values()]

    def embeddings(self, chunk_ids: list[str]) -> dict[str, list[float]]:
        return {cid: self._records[cid][1] for cid in chunk_ids if cid in self._records}

    def count(self) -> int:
        return len(self._records)

    def ping(self) -> bool:
        return True


class ChromaVectorStore:
    """Chroma collection with cosine distance. Similarity = 1 - distance."""

    def __init__(self, *, path: str | None = None, host: str | None = None, port: int = 8000):
        import chromadb  # heavy: imported on first use

        if host:
            self._client: Any = chromadb.HttpClient(host=host, port=port)
        else:
            self._client = chromadb.PersistentClient(path=path or "data/chroma")
        self._collection: Any = self._client.get_or_create_collection(
            COLLECTION, metadata={"hnsw:space": "cosine"}
        )

    def upsert(self, records: list[ChunkRecord], embeddings: list[list[float]]) -> None:
        if not records:
            return
        self._collection.upsert(
            ids=[r.chunk_id for r in records],
            documents=[r.text for r in records],
            embeddings=embeddings,
            metadatas=[r.metadata() for r in records],
        )

    def delete_card(self, card_id: str) -> None:
        self._collection.delete(where={"card_id": card_id})

    def query(self, query: VectorQuery) -> list[tuple[str, float]]:
        if self.count() == 0:
            return []
        conditions: list[dict[str, Any]] = []
        if query.sources:
            conditions.append({"source": {"$in": list(query.sources)}})
        if query.published_from is not None:
            conditions.append({"published": {"$gte": query.published_from}})
        if query.published_to is not None:
            conditions.append({"published": {"$lte": query.published_to}})
        where: dict[str, Any] | None = None
        if len(conditions) == 1:
            where = conditions[0]
        elif conditions:
            where = {"$and": conditions}
        result = self._collection.query(
            query_embeddings=[query.embedding],
            n_results=min(query.k, self.count()),
            where=where,
            include=["distances"],
        )
        ids = result["ids"][0]
        distances = result["distances"][0]
        return [(chunk_id, 1.0 - float(d)) for chunk_id, d in zip(ids, distances, strict=True)]

    def all_records(self) -> list[ChunkRecord]:
        records: list[ChunkRecord] = []
        total = self.count()
        page = 1000
        for offset in range(0, total, page):
            batch = self._collection.get(
                limit=page, offset=offset, include=["documents", "metadatas"]
            )
            for chunk_id, text, meta in zip(
                batch["ids"], batch["documents"], batch["metadatas"], strict=True
            ):
                records.append(ChunkRecord.from_metadata(chunk_id, text or "", dict(meta)))
        return records

    def embeddings(self, chunk_ids: list[str]) -> dict[str, list[float]]:
        found: dict[str, list[float]] = {}
        for start in range(0, len(chunk_ids), 500):
            batch = self._collection.get(ids=chunk_ids[start : start + 500], include=["embeddings"])
            for cid, vector in zip(batch["ids"], batch["embeddings"], strict=True):
                found[cid] = [float(v) for v in vector]
        return found

    def count(self) -> int:
        return int(self._collection.count())

    def ping(self) -> bool:
        self._client.heartbeat()
        return True
