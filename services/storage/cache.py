"""M2 cache: one small interface, a Redis implementation and an in-memory one.

Design (see docs/decisions/0004-persistence-auth-and-cache.md):

- **Version-aware keys.** A verdict key contains the user's profile version and
  the rubric, weights and engine versions. Changing any of them produces a new
  key, so a stale verdict can never be served after a rule or profile change.
  Retrieval keys contain the knowledge-base index version.
- **Explicit invalidation** as well: a profile update deletes the user's verdict
  keys, and a re-index deletes the retrieval namespace.
- **Visible hits.** Every lookup returns ``CacheLookup.hit`` and increments
  hit / miss counters exposed on /metrics.
- **TTL on every entry**, so abandoned versions expire on their own.
"""

from __future__ import annotations

import hashlib
import json
import time
from collections import Counter
from dataclasses import dataclass
from typing import Any, Protocol

from pydantic import BaseModel
from redis.asyncio import Redis

from schemas.api import SearchRequest, SearchResponse
from schemas.verdict import Verdict

KEY_SCHEMA = "v1"  # bump to orphan every key if the key layout changes


class Cache(Protocol):
    async def get(self, key: str) -> str | None: ...

    async def set(self, key: str, value: str, ttl_seconds: int) -> None: ...

    async def delete(self, key: str) -> None: ...

    async def delete_prefix(self, prefix: str) -> int: ...

    async def ping(self) -> bool: ...


class InMemoryCache:
    """Process-local cache for development and unit tests. Not shared between pods."""

    def __init__(self, clock: Any = time.monotonic) -> None:
        self._data: dict[str, tuple[str, float]] = {}
        self._clock = clock

    async def get(self, key: str) -> str | None:
        item = self._data.get(key)
        if item is None:
            return None
        value, expires_at = item
        if self._clock() >= expires_at:
            del self._data[key]
            return None
        return value

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        self._data[key] = (value, self._clock() + ttl_seconds)

    async def delete(self, key: str) -> None:
        self._data.pop(key, None)

    async def delete_prefix(self, prefix: str) -> int:
        keys = [k for k in self._data if k.startswith(prefix)]
        for key in keys:
            del self._data[key]
        return len(keys)

    async def ping(self) -> bool:
        return True


class RedisCache:
    """Redis-backed cache. ``SCAN`` (never ``KEYS``) is used for prefix deletes."""

    def __init__(self, client: Redis) -> None:
        self._client = client

    @classmethod
    def from_url(cls, url: str) -> RedisCache:
        return cls(Redis.from_url(url, decode_responses=True))

    async def get(self, key: str) -> str | None:
        value = await self._client.get(key)
        return None if value is None else str(value)

    async def set(self, key: str, value: str, ttl_seconds: int) -> None:
        await self._client.set(key, value, ex=ttl_seconds)

    async def delete(self, key: str) -> None:
        await self._client.delete(key)

    async def delete_prefix(self, prefix: str) -> int:
        deleted = 0
        batch: list[str] = []
        async for key in self._client.scan_iter(match=f"{prefix}*", count=500):
            batch.append(key)
            if len(batch) >= 500:
                deleted += await self._client.delete(*batch)
                batch.clear()
        if batch:
            deleted += await self._client.delete(*batch)
        return deleted

    async def ping(self) -> bool:
        return bool(await self._client.ping())

    async def close(self) -> None:
        await self._client.aclose()


# --- Keys ----------------------------------------------------------------------


def _safe(part: str) -> str:
    # Keys are colon-separated; keep each part free of separators and wildcards.
    return "".join(c if c.isalnum() or c in "_-.@" else "_" for c in part)


@dataclass(frozen=True)
class VerdictVersionKey:
    """Everything that can change a verdict for the same idea text."""

    profile_version: int
    rubrics: str
    weights: str
    engine: str


def verdict_user_prefix(user_id: str) -> str:
    return f"{KEY_SCHEMA}:verdict:{_safe(user_id)}:"


def verdict_key(user_id: str, idea_id: str, idea_version: int, versions: VerdictVersionKey) -> str:
    return (
        f"{verdict_user_prefix(user_id)}{_safe(idea_id)}:iv{idea_version}"
        f":p{versions.profile_version}:r{_safe(versions.rubrics)}"
        f":w{_safe(versions.weights)}:e{_safe(versions.engine)}"
    )


RETRIEVAL_PREFIX = f"{KEY_SCHEMA}:retrieval:"


def retrieval_key(request: SearchRequest, index_version: str) -> str:
    canonical = json.dumps(request.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode()).hexdigest()[:32]
    return f"{RETRIEVAL_PREFIX}i{_safe(index_version)}:{digest}"


# --- Typed caches ------------------------------------------------------------------


@dataclass(frozen=True)
class CacheLookup[T: BaseModel]:
    key: str
    hit: bool
    value: T | None


class CacheStats:
    def __init__(self) -> None:
        self.counts: Counter[tuple[str, str]] = Counter()

    def record(self, namespace: str, hit: bool) -> None:
        self.counts[(namespace, "hit" if hit else "miss")] += 1

    def render(self, service: str) -> str:
        lines = [
            "# HELP cache_lookups_total Cache lookups by namespace and result.",
            "# TYPE cache_lookups_total counter",
        ]
        for (namespace, result), count in sorted(self.counts.items()):
            lines.append(
                f'cache_lookups_total{{service="{service}",namespace="{namespace}",'
                f'result="{result}"}} {count}'
            )
        return "\n".join(lines) + "\n"


class VerdictCache:
    namespace = "verdict"

    def __init__(self, cache: Cache, ttl_seconds: int, stats: CacheStats | None = None) -> None:
        self._cache = cache
        self._ttl = ttl_seconds
        self.stats = stats or CacheStats()

    async def get(
        self, user_id: str, idea_id: str, idea_version: int, versions: VerdictVersionKey
    ) -> CacheLookup[Verdict]:
        key = verdict_key(user_id, idea_id, idea_version, versions)
        raw = await self._cache.get(key)
        value = Verdict.model_validate_json(raw) if raw is not None else None
        self.stats.record(self.namespace, value is not None)
        return CacheLookup(key=key, hit=value is not None, value=value)

    async def set(
        self,
        user_id: str,
        idea_id: str,
        idea_version: int,
        versions: VerdictVersionKey,
        verdict: Verdict,
    ) -> str:
        key = verdict_key(user_id, idea_id, idea_version, versions)
        await self._cache.set(key, verdict.model_dump_json(), self._ttl)
        return key

    async def invalidate_user(self, user_id: str) -> int:
        return await self._cache.delete_prefix(verdict_user_prefix(user_id))


class RetrievalCache:
    namespace = "retrieval"

    def __init__(self, cache: Cache, ttl_seconds: int, stats: CacheStats | None = None) -> None:
        self._cache = cache
        self._ttl = ttl_seconds
        self.stats = stats or CacheStats()

    async def get(self, request: SearchRequest, index_version: str) -> CacheLookup[SearchResponse]:
        key = retrieval_key(request, index_version)
        raw = await self._cache.get(key)
        value = None
        if raw is not None:
            # Served from cache: say so in the response itself.
            value = SearchResponse.model_validate_json(raw).model_copy(update={"cache_hit": True})
        self.stats.record(self.namespace, value is not None)
        return CacheLookup(key=key, hit=value is not None, value=value)

    async def set(
        self, request: SearchRequest, index_version: str, response: SearchResponse
    ) -> str:
        key = retrieval_key(request, index_version)
        stored = response.model_copy(update={"cache_hit": False})
        await self._cache.set(key, stored.model_dump_json(), self._ttl)
        return key

    async def invalidate_all(self) -> int:
        return await self._cache.delete_prefix(RETRIEVAL_PREFIX)
