"""Storage fixtures.

Backends are parametrised:

- ``sqlite``: always runs (aiosqlite, in-memory). A real SQL database, but NOT
  PostgreSQL.
- ``postgres``: runs only when ``TEST_POSTGRES_URL`` is set, for example
  ``postgresql+asyncpg://app:app@localhost:5432/idea_validator_test``. Use a
  throwaway database: tables are created and dropped.
- Cache ``memory`` and ``fakeredis`` always run. ``fakeredis`` emulates the Redis
  protocol in-process; it exercises RedisCache's code but is NOT a real server.
- Cache ``redis`` runs only when ``TEST_REDIS_URL`` is set (use a dedicated DB
  number, for example ``redis://localhost:6379/15``; it is flushed).
"""

from __future__ import annotations

import os
from collections.abc import AsyncIterator

import pytest
from fakeredis import FakeAsyncRedis
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from services.storage.cache import Cache, InMemoryCache, RedisCache
from services.storage.database import create_engine, create_session_factory
from services.storage.models import Base

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")
REDIS_URL = os.environ.get("TEST_REDIS_URL")

DB_BACKENDS = [
    pytest.param("sqlite", id="sqlite"),
    pytest.param(
        "postgres",
        id="postgres",
        marks=[
            pytest.mark.integration,
            pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL not set"),
        ],
    ),
]

CACHE_BACKENDS = [
    pytest.param("memory", id="memory"),
    pytest.param("fakeredis", id="fakeredis"),
    pytest.param(
        "redis",
        id="redis",
        marks=[
            pytest.mark.integration,
            pytest.mark.skipif(not REDIS_URL, reason="TEST_REDIS_URL not set"),
        ],
    ),
]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def database_url(backend: str) -> str:
    if backend == "postgres":
        assert POSTGRES_URL
        return POSTGRES_URL
    return "sqlite+aiosqlite:///:memory:"


@pytest.fixture(params=DB_BACKENDS)
async def engine(request: pytest.FixtureRequest) -> AsyncIterator[AsyncEngine]:
    engine = create_engine(database_url(request.param))
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
        await connection.run_sync(Base.metadata.create_all)
    yield engine
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def session(engine: AsyncEngine) -> AsyncIterator[AsyncSession]:
    factory = create_session_factory(engine)
    async with factory() as session:
        yield session
        await session.rollback()


@pytest.fixture(params=CACHE_BACKENDS)
async def cache(request: pytest.FixtureRequest) -> AsyncIterator[Cache]:
    if request.param == "memory":
        yield InMemoryCache()
        return
    if request.param == "fakeredis":
        fake = RedisCache(FakeAsyncRedis(decode_responses=True))
        yield fake
        await fake.close()
        return
    assert REDIS_URL
    client: Redis = Redis.from_url(REDIS_URL, decode_responses=True)
    await client.flushdb()
    real = RedisCache(client)
    yield real
    await client.flushdb()
    await real.close()
