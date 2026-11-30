from __future__ import annotations

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from schemas import Goal, StudentProfile, Verdict, VerdictLabel
from services.storage.repositories import (
    DuplicateError,
    IdeaRepository,
    ProfileRepository,
    RunRepository,
    UserRepository,
    VerdictRepository,
)

pytestmark = pytest.mark.anyio


async def make_user(session: AsyncSession, email: str = "a@example.com") -> str:
    return (await UserRepository(session).create(email, "argon2-hash-placeholder")).id


class TestUserRepository:
    async def test_create_and_read(self, session: AsyncSession) -> None:
        users = UserRepository(session)
        created = await users.create("Mixed@Example.com", "hash")
        assert created.id.startswith("u_")
        assert created.email == "mixed@example.com"
        assert (await users.get(created.id)) == created
        assert (await users.get_by_email("MIXED@example.com")) == created
        assert await users.get_by_email("other@example.com") is None

    async def test_duplicate_email_rejected(self, session: AsyncSession) -> None:
        users = UserRepository(session)
        await users.create("a@example.com", "hash")
        with pytest.raises(DuplicateError):
            await users.create("A@example.com", "hash2")

    async def test_update_password_hash(self, session: AsyncSession) -> None:
        users = UserRepository(session)
        user = await users.create("a@example.com", "old")
        await users.update_password_hash(user.id, "new")
        refreshed = await users.get(user.id)
        assert refreshed is not None
        assert refreshed.password_hash == "new"


class TestProfileRepository:
    def _profile(self, user_id: str, hours: float = 10) -> StudentProfile:
        return StudentProfile(
            user_id=user_id,
            skills=["Python"],
            hours_per_week=hours,
            weeks_available=12,
            team_size=2,
            goal=Goal.PORTFOLIO,
            interests=["education"],
        )

    async def test_create_read_update_bumps_version(self, session: AsyncSession) -> None:
        user_id = await make_user(session)
        profiles = ProfileRepository(session)
        assert await profiles.get(user_id) is None

        first = await profiles.upsert(self._profile(user_id))
        assert first.version == 1
        assert first.profile.skills == ["python"]

        same = await profiles.upsert(self._profile(user_id))
        assert same.version == 1, "saving identical values must not bump the version"

        changed = await profiles.upsert(self._profile(user_id, hours=20))
        assert changed.version == 2
        stored = await profiles.get(user_id)
        assert stored is not None
        assert stored.profile.hours_per_week == 20
        assert stored.profile == changed.profile


class TestIdeaRepository:
    async def test_ideas_versions_and_listing(self, session: AsyncSession) -> None:
        user_id = await make_user(session)
        other_id = await make_user(session, "b@example.com")
        ideas = IdeaRepository(session)

        idea = await ideas.create(user_id, "Study planner", "Version one text")
        await ideas.create(other_id, "Someone else's idea", "text")
        v2 = await ideas.add_version(idea.id, "Version two text")
        assert v2.version == 2

        listed = await ideas.list_for_user(user_id)
        assert [i.id for i in listed] == [idea.id]
        assert listed[0].latest_version == 2
        versions = await ideas.list_versions(idea.id)
        assert [v.version for v in versions] == [1, 2]
        fetched = await ideas.get(idea.id)
        assert fetched is not None
        assert fetched.latest_version == 2
        assert await ideas.get("idea_missing") is None


class TestRunAndVerdictRepositories:
    async def test_run_lifecycle(self, session: AsyncSession) -> None:
        user_id = await make_user(session)
        runs = RunRepository(session)
        run = await runs.create(user_id, "validate", {"title": "x"})
        assert run.id.startswith("run_")
        assert run.state == "queued"
        updated = await runs.update(run.id, state="running", cost_usd=0.002)
        assert updated is not None
        assert (updated.state, updated.cost_usd) == ("running", 0.002)
        assert await runs.update("run_missing", state="failed") is None

    async def test_verdict_round_trip(
        self, session: AsyncSession, verdict_data: dict[str, object]
    ) -> None:
        user_id = await make_user(session)
        idea = await IdeaRepository(session).create(user_id, "Idea", "text")
        version = (await IdeaRepository(session).list_versions(idea.id))[0]
        run = await RunRepository(session).create(user_id, "validate", idea_id=idea.id)
        verdict = Verdict.model_validate(
            {**verdict_data, "idea_id": idea.id, "run_id": run.id, "version": 1}
        )
        verdicts = VerdictRepository(session)
        assert await verdicts.latest_for_version(version.id) is None
        await verdicts.save(version.id, verdict)
        stored = await verdicts.latest_for_version(version.id)
        assert stored == verdict
        assert stored is not None
        assert stored.verdict is VerdictLabel.GO
