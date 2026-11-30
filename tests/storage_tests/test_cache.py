"""Cache behaviour. Each test runs on the in-memory cache, on RedisCache backed by
fakeredis (protocol emulation, not a real server) and, when TEST_REDIS_URL is
set, on a real Redis server."""

from __future__ import annotations

from typing import Any

import pytest

from schemas import Verdict
from schemas.api import SearchFilters, SearchRequest, SearchResponse
from services.storage.cache import (
    Cache,
    CacheStats,
    InMemoryCache,
    RetrievalCache,
    VerdictCache,
    VerdictVersionKey,
    retrieval_key,
    verdict_key,
)

pytestmark = pytest.mark.anyio

VERSIONS = VerdictVersionKey(profile_version=1, rubrics="r5", weights="w2", engine="m11@v1")


@pytest.fixture
def verdict(verdict_data: dict[str, Any]) -> Verdict:
    return Verdict.model_validate(verdict_data)


class TestVerdictKeys:
    def test_key_contains_every_version(self) -> None:
        key = verdict_key("u_1", "idea_5", 2, VERSIONS)
        for part in ("u_1", "idea_5", "iv2", "p1", "rr5", "ww2", "em11@v1"):
            assert part in key

    @pytest.mark.parametrize(
        "changed",
        [
            VerdictVersionKey(2, "r5", "w2", "m11@v1"),
            VerdictVersionKey(1, "r6", "w2", "m11@v1"),
            VerdictVersionKey(1, "r5", "w3", "m11@v1"),
            VerdictVersionKey(1, "r5", "w2", "m11@v2"),
        ],
    )
    def test_any_version_change_changes_the_key(self, changed: VerdictVersionKey) -> None:
        assert verdict_key("u_1", "idea_5", 2, VERSIONS) != verdict_key("u_1", "idea_5", 2, changed)

    def test_key_parts_cannot_inject_wildcards(self) -> None:
        key = verdict_key("u_1*", "idea_5:x", 1, VERSIONS)
        assert "*" not in key
        assert "idea_5:x" not in key

    def test_retrieval_key_is_stable_and_query_sensitive(self) -> None:
        a = SearchRequest(query="study planner", filters=SearchFilters(niches=["edu"]))
        same = SearchRequest(query="study planner", filters=SearchFilters(niches=["edu"]))
        other = SearchRequest(query="study planner", top_k=20)
        assert retrieval_key(a, "i1") == retrieval_key(same, "i1")
        assert retrieval_key(a, "i1") != retrieval_key(other, "i1")
        assert retrieval_key(a, "i1") != retrieval_key(a, "i2")


class TestVerdictCache:
    async def test_miss_then_hit(self, cache: Cache, verdict: Verdict) -> None:
        stats = CacheStats()
        verdicts = VerdictCache(cache, ttl_seconds=60, stats=stats)
        miss = await verdicts.get("u_1", "idea_5", 2, VERSIONS)
        assert (miss.hit, miss.value) == (False, None)

        await verdicts.set("u_1", "idea_5", 2, VERSIONS, verdict)
        hit = await verdicts.get("u_1", "idea_5", 2, VERSIONS)
        assert hit.hit
        assert hit.value == verdict
        assert stats.counts[("verdict", "miss")] == 1
        assert stats.counts[("verdict", "hit")] == 1
        assert 'namespace="verdict",result="hit"} 1' in stats.render("gateway")

    async def test_profile_or_rubric_change_misses(self, cache: Cache, verdict: Verdict) -> None:
        verdicts = VerdictCache(cache, ttl_seconds=60)
        await verdicts.set("u_1", "idea_5", 2, VERSIONS, verdict)
        new_profile = VerdictVersionKey(2, "r5", "w2", "m11@v1")
        new_rubric = VerdictVersionKey(1, "r6", "w2", "m11@v1")
        assert not (await verdicts.get("u_1", "idea_5", 2, new_profile)).hit
        assert not (await verdicts.get("u_1", "idea_5", 2, new_rubric)).hit
        assert (await verdicts.get("u_1", "idea_5", 2, VERSIONS)).hit

    async def test_users_do_not_share_entries(self, cache: Cache, verdict: Verdict) -> None:
        verdicts = VerdictCache(cache, ttl_seconds=60)
        await verdicts.set("u_1", "idea_5", 2, VERSIONS, verdict)
        assert not (await verdicts.get("u_2", "idea_5", 2, VERSIONS)).hit

    async def test_invalidate_user_only_removes_that_user(
        self, cache: Cache, verdict: Verdict
    ) -> None:
        verdicts = VerdictCache(cache, ttl_seconds=60)
        await verdicts.set("u_1", "idea_5", 1, VERSIONS, verdict)
        await verdicts.set("u_1", "idea_6", 1, VERSIONS, verdict)
        await verdicts.set("u_10", "idea_5", 1, VERSIONS, verdict)
        assert await verdicts.invalidate_user("u_1") == 2
        assert not (await verdicts.get("u_1", "idea_5", 1, VERSIONS)).hit
        assert (await verdicts.get("u_10", "idea_5", 1, VERSIONS)).hit


class TestRetrievalCache:
    async def test_hit_is_visible_in_response(self, cache: Cache) -> None:
        retrieval = RetrievalCache(cache, ttl_seconds=60)
        request = SearchRequest(query="slow exports")
        assert not (await retrieval.get(request, "i1")).hit
        await retrieval.set(request, "i1", SearchResponse(hits=[], cache_hit=False))
        lookup = await retrieval.get(request, "i1")
        assert lookup.hit
        assert lookup.value is not None
        assert lookup.value.cache_hit is True

    async def test_reindex_invalidates(self, cache: Cache) -> None:
        retrieval = RetrievalCache(cache, ttl_seconds=60)
        verdicts = VerdictCache(cache, ttl_seconds=60)
        request = SearchRequest(query="slow exports")
        await retrieval.set(request, "i1", SearchResponse(hits=[]))
        assert not (await retrieval.get(request, "i2")).hit, "new index version must miss"
        assert await retrieval.invalidate_all() == 1
        assert not (await retrieval.get(request, "i1")).hit
        assert await verdicts.invalidate_user("u_none") == 0


async def test_in_memory_entries_expire() -> None:
    now = [100.0]
    cache = InMemoryCache(clock=lambda: now[0])
    await cache.set("k", "v", ttl_seconds=10)
    assert await cache.get("k") == "v"
    now[0] = 111.0
    assert await cache.get("k") is None


async def test_ping(cache: Cache) -> None:
    assert await cache.ping()
