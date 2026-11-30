"""The database itself rejects invalid rows, even if application validation is bypassed."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.storage.models import (
    DimensionScoreRecord,
    Idea,
    IdeaVersion,
    Profile,
    Run,
    User,
    VerdictRecord,
)

pytestmark = pytest.mark.anyio


async def add_user(session: AsyncSession, user_id: str = "u_1", email: str = "a@x.io") -> None:
    session.add(User(id=user_id, email=email, password_hash="h"))
    await session.flush()


async def expect_integrity_error(session: AsyncSession, row: Any) -> None:
    session.add(row)
    with pytest.raises(IntegrityError):
        await session.flush()
    await session.rollback()


def profile(**overrides: Any) -> Profile:
    values: dict[str, Any] = {
        "user_id": "u_1",
        "skills": [],
        "hours_per_week": 10,
        "weeks_available": 12,
        "team_size": 1,
        "compute": "laptop",
        "goal": "portfolio",
        "interests": [],
        "version": 1,
    }
    values.update(overrides)
    return Profile(**values)


async def test_unique_email(session: AsyncSession) -> None:
    await add_user(session)
    await expect_integrity_error(session, User(id="u_2", email="a@x.io", password_hash="h"))


async def test_email_must_be_lowercase(session: AsyncSession) -> None:
    await expect_integrity_error(session, User(id="u_3", email="Upper@x.io", password_hash="h"))


async def test_profile_requires_existing_user(session: AsyncSession) -> None:
    await expect_integrity_error(session, profile(user_id="u_nobody"))


@pytest.mark.parametrize(
    "overrides",
    [
        {"hours_per_week": 0},
        {"hours_per_week": 200},
        {"weeks_available": 0},
        {"team_size": 11},
        {"compute": "quantum"},
        {"goal": "fame"},
        {"version": 0},
    ],
)
async def test_profile_check_constraints(session: AsyncSession, overrides: dict[str, Any]) -> None:
    await add_user(session)
    await expect_integrity_error(session, profile(**overrides))


async def test_idea_version_unique_per_idea(session: AsyncSession) -> None:
    await add_user(session)
    session.add(Idea(id="idea_1", user_id="u_1", title="t", source="own"))
    session.add(IdeaVersion(idea_id="idea_1", version=1, text="a"))
    await session.flush()
    await expect_integrity_error(session, IdeaVersion(idea_id="idea_1", version=1, text="b"))


async def test_idea_source_and_run_kind_checked(session: AsyncSession) -> None:
    await add_user(session)
    await expect_integrity_error(
        session, Idea(id="idea_2", user_id="u_1", title="t", source="stolen")
    )
    await add_user(session)
    await expect_integrity_error(
        session, Run(id="run_1", user_id="u_1", kind="dream", state="queued", request={})
    )


async def test_verdict_and_dimension_constraints(session: AsyncSession) -> None:
    await add_user(session)
    session.add(Idea(id="idea_1", user_id="u_1", title="t", source="own"))
    version = IdeaVersion(idea_id="idea_1", version=1, text="a")
    session.add(version)
    await session.flush()
    version_id = version.id

    await expect_integrity_error(
        session,
        VerdictRecord(
            version_id=version_id, verdict="MAYBE", stability="STABLE", confidence=0.5, payload={}
        ),
    )

    await add_user(session)
    session.add(Idea(id="idea_1", user_id="u_1", title="t", source="own"))
    version = IdeaVersion(idea_id="idea_1", version=1, text="a")
    session.add(version)
    await session.flush()
    record = VerdictRecord(
        version_id=version.id, verdict="GO", stability="STABLE", confidence=0.8, payload={}
    )
    session.add(record)
    await session.flush()
    session.add(
        DimensionScoreRecord(verdict_id=record.id, dimension="risk", score=3, conf=0.5, evidence=[])
    )
    await session.flush()
    await expect_integrity_error(
        session,
        DimensionScoreRecord(
            verdict_id=record.id, dimension="risk", score=4, conf=0.5, evidence=[]
        ),
    )


async def test_deleting_user_cascades(session: AsyncSession) -> None:
    await add_user(session)
    session.add(profile())
    session.add(Idea(id="idea_1", user_id="u_1", title="t", source="own"))
    await session.flush()
    user = await session.get(User, "u_1")
    await session.delete(user)
    await session.flush()
    session.expunge_all()
    assert await session.get(Profile, "u_1") is None
    assert await session.get(Idea, "idea_1") is None
