"""Orchestrator fixtures: real M2 storage on in-memory SQLite, in-memory cache,
and MOCK agents (see services/orchestrator/mocks.py)."""

from __future__ import annotations

from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from schemas import Goal, StudentProfile
from services.orchestrator.agents import AgentSet
from services.orchestrator.mocks import mock_agent_set
from services.orchestrator.service import Orchestrator, OrchestratorSettings
from services.storage.cache import InMemoryCache, VerdictCache
from services.storage.database import create_engine, create_session_factory
from services.storage.models import Base
from services.storage.repositories import ProfileRepository, UserRepository

FAST = OrchestratorSettings(
    budget_usd=0.05,
    budget_tokens=50_000,
    timeout_seconds=0.5,
    max_attempts=3,
    backoff_seconds=0.0,
)


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@dataclass
class World:
    sessions: async_sessionmaker[AsyncSession]
    cache: VerdictCache
    user_id: str
    profile: StudentProfile

    def orchestrator(
        self, agents: AgentSet | None = None, settings: OrchestratorSettings = FAST
    ) -> Orchestrator:
        return Orchestrator(agents or mock_agent_set(), self.sessions, self.cache, settings)

    async def set_profile(self, **changes: object) -> StudentProfile:
        profile = self.profile.model_copy(update=changes)
        async with self.sessions() as session, session.begin():
            await ProfileRepository(session).upsert(profile)
        self.profile = profile
        return profile


@pytest.fixture
async def world() -> AsyncIterator[World]:
    engine = create_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    sessions = create_session_factory(engine)
    async with sessions() as session, session.begin():
        user = await UserRepository(session).create("student@example.com", "hash")
    world = World(
        sessions=sessions,
        cache=VerdictCache(InMemoryCache(), ttl_seconds=600),
        user_id=user.id,
        profile=StudentProfile(
            user_id=user.id,
            skills=["python"],
            hours_per_week=15,
            weeks_available=12,
            team_size=2,
            goal=Goal.PORTFOLIO,
            interests=["education"],
        ),
    )
    await world.set_profile()
    yield world
    await engine.dispose()


@pytest.fixture
def agents() -> Callable[[], AgentSet]:
    return mock_agent_set
