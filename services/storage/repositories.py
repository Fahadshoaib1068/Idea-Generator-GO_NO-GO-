"""Repository layer (M2): data access only, no business rules.

Each repository takes an ``AsyncSession`` (one transaction per request) and
returns plain domain objects or shared schemas, never ORM rows, so the service
layer never depends on SQLAlchemy.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from schemas.profile import Compute, Goal, StudentProfile
from schemas.verdict import Verdict
from services.storage.models import (
    Approval,
    DimensionScoreRecord,
    Idea,
    IdeaVersion,
    Profile,
    Run,
    TraceIndex,
    User,
    VerdictRecord,
    utcnow,
)


class DuplicateError(Exception):
    """A unique constraint would be violated (for example an existing email)."""


def new_id(prefix: str) -> str:
    """Opaque, unguessable ids that match the shared patterns (u_, idea_, run_)."""
    return f"{prefix}_{secrets.token_hex(8)}"


# --- Domain records ----------------------------------------------------------


@dataclass(frozen=True)
class UserRecord:
    id: str
    email: str
    password_hash: str
    created_at: datetime


@dataclass(frozen=True)
class ProfileRecord:
    profile: StudentProfile
    version: int
    updated_at: datetime


@dataclass(frozen=True)
class IdeaRecord:
    id: str
    user_id: str
    title: str
    source: str
    created_at: datetime
    latest_version: int


@dataclass(frozen=True)
class IdeaVersionRecord:
    id: int
    idea_id: str
    version: int
    text: str
    created_at: datetime


@dataclass(frozen=True)
class RunRecord:
    id: str
    user_id: str
    kind: str
    state: str
    idea_id: str | None
    request: dict[str, Any]
    cost_usd: float
    error: str | None
    created_at: datetime
    updated_at: datetime


def _run(row: Run) -> RunRecord:
    return RunRecord(
        id=row.id,
        user_id=row.user_id,
        kind=row.kind,
        state=row.state,
        idea_id=row.idea_id,
        request=dict(row.request or {}),
        cost_usd=row.cost_usd,
        error=row.error,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _version(row: IdeaVersion) -> IdeaVersionRecord:
    return IdeaVersionRecord(
        id=row.id,
        idea_id=row.idea_id,
        version=row.version,
        text=row.text,
        created_at=row.created_at,
    )


# --- Users -----------------------------------------------------------------------


class UserRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, email: str, password_hash: str) -> UserRecord:
        row = User(id=new_id("u"), email=email.lower(), password_hash=password_hash)
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise DuplicateError("email already registered") from exc
        return UserRecord(row.id, row.email, row.password_hash, row.created_at)

    async def get_by_email(self, email: str) -> UserRecord | None:
        row = await self._session.scalar(select(User).where(User.email == email.lower()))
        return UserRecord(row.id, row.email, row.password_hash, row.created_at) if row else None

    async def get(self, user_id: str) -> UserRecord | None:
        row = await self._session.get(User, user_id)
        return UserRecord(row.id, row.email, row.password_hash, row.created_at) if row else None

    async def update_password_hash(self, user_id: str, password_hash: str) -> None:
        row = await self._session.get(User, user_id)
        if row is not None:
            row.password_hash = password_hash
            await self._session.flush()


# --- Profiles ---------------------------------------------------------------------


class ProfileRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    @staticmethod
    def _record(row: Profile) -> ProfileRecord:
        profile = StudentProfile(
            user_id=row.user_id,
            skills=list(row.skills or []),
            hours_per_week=row.hours_per_week,
            weeks_available=row.weeks_available,
            team_size=row.team_size,
            compute=Compute(row.compute),
            goal=Goal(row.goal),
            interests=list(row.interests or []),
        )
        return ProfileRecord(profile=profile, version=row.version, updated_at=row.updated_at)

    async def get(self, user_id: str) -> ProfileRecord | None:
        row = await self._session.get(Profile, user_id)
        return self._record(row) if row else None

    async def upsert(self, profile: StudentProfile) -> ProfileRecord:
        """Create or replace the profile. Every change bumps ``version``."""
        values = profile.model_dump(mode="json", exclude={"user_id"})
        row = await self._session.get(Profile, profile.user_id)
        if row is None:
            row = Profile(user_id=profile.user_id, version=1, **values)
            self._session.add(row)
        else:
            changed = any(getattr(row, key) != value for key, value in values.items())
            if changed:
                for key, value in values.items():
                    setattr(row, key, value)
                row.version += 1
        await self._session.flush()
        await self._session.refresh(row)
        return self._record(row)


# --- Ideas and versions -----------------------------------------------------------


class IdeaRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def _latest_version(self, idea_id: str) -> int:
        value = await self._session.scalar(
            select(func.max(IdeaVersion.version)).where(IdeaVersion.idea_id == idea_id)
        )
        return int(value or 0)

    async def create(self, user_id: str, title: str, text: str, source: str = "own") -> IdeaRecord:
        idea = Idea(id=new_id("idea"), user_id=user_id, title=title, source=source)
        idea.versions.append(IdeaVersion(version=1, text=text))
        self._session.add(idea)
        await self._session.flush()
        return IdeaRecord(idea.id, user_id, title, source, idea.created_at, 1)

    async def add_version(self, idea_id: str, text: str) -> IdeaVersionRecord:
        version = await self._latest_version(idea_id) + 1
        row = IdeaVersion(idea_id=idea_id, version=version, text=text)
        self._session.add(row)
        try:
            await self._session.flush()
        except IntegrityError as exc:
            await self._session.rollback()
            raise DuplicateError("version already exists") from exc
        return _version(row)

    async def get(self, idea_id: str) -> IdeaRecord | None:
        row = await self._session.get(Idea, idea_id)
        if row is None:
            return None
        latest = await self._latest_version(idea_id)
        return IdeaRecord(row.id, row.user_id, row.title, row.source, row.created_at, latest)

    async def list_for_user(self, user_id: str) -> list[IdeaRecord]:
        latest = (
            select(IdeaVersion.idea_id, func.max(IdeaVersion.version).label("latest"))
            .group_by(IdeaVersion.idea_id)
            .subquery()
        )
        rows = await self._session.execute(
            select(Idea, latest.c.latest)
            .join(latest, latest.c.idea_id == Idea.id)
            .where(Idea.user_id == user_id)
            .order_by(Idea.created_at.desc(), Idea.id)
        )
        records = []
        typed_rows = cast(list[tuple[Idea, int]], rows.all())
        for idea, latest_version in typed_rows:
            records.append(
                IdeaRecord(
                    idea.id,
                    idea.user_id,
                    idea.title,
                    idea.source,
                    idea.created_at,
                    latest_version,
                )
            )
        return records

    async def list_versions(self, idea_id: str) -> list[IdeaVersionRecord]:
        rows = await self._session.scalars(
            select(IdeaVersion).where(IdeaVersion.idea_id == idea_id).order_by(IdeaVersion.version)
        )
        return [_version(row) for row in rows]


# --- Runs ---------------------------------------------------------------------------


class RunRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        user_id: str,
        kind: str,
        request: dict[str, Any] | None = None,
        idea_id: str | None = None,
    ) -> RunRecord:
        row = Run(
            id=new_id("run"),
            user_id=user_id,
            kind=kind,
            state="queued",
            idea_id=idea_id,
            request=request or {},
            cost_usd=0.0,
        )
        self._session.add(row)
        await self._session.flush()
        await self._session.refresh(row)
        return _run(row)

    async def get(self, run_id: str) -> RunRecord | None:
        row = await self._session.get(Run, run_id)
        return _run(row) if row else None

    async def update(
        self,
        run_id: str,
        *,
        state: str | None = None,
        cost_usd: float | None = None,
        error: str | None = None,
        idea_id: str | None = None,
    ) -> RunRecord | None:
        row = await self._session.get(Run, run_id)
        if row is None:
            return None
        if state is not None:
            row.state = state
        if cost_usd is not None:
            row.cost_usd = cost_usd
        if error is not None:
            row.error = error
        if idea_id is not None:
            row.idea_id = idea_id
        await self._session.flush()
        await self._session.refresh(row)
        return _run(row)


# --- Approvals and trace index ---------------------------------------------------------


class ApprovalRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self, approval_id: str, run_id: str, action: str, estimated_cost_usd: float
    ) -> None:
        if await self._session.get(Approval, approval_id) is not None:
            return
        self._session.add(
            Approval(
                id=approval_id,
                run_id=run_id,
                action=action,
                estimated_cost_usd=estimated_cost_usd,
                decision="pending",
            )
        )
        await self._session.flush()

    async def decide(self, approval_id: str, decision: str) -> bool:
        row = await self._session.get(Approval, approval_id)
        if row is None:
            return False
        row.decision = decision
        row.decided_at = utcnow()
        await self._session.flush()
        return True

    async def get_decision(self, approval_id: str) -> str | None:
        row = await self._session.get(Approval, approval_id)
        return row.decision if row else None


class TraceIndexRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def upsert(self, run_id: str, cost: float, latency_ms: float, status: str) -> None:
        row = await self._session.get(TraceIndex, run_id)
        if row is None:
            row = TraceIndex(run_id=run_id, cost=cost, latency_ms=latency_ms, status=status)
            self._session.add(row)
        else:
            row.cost, row.latency_ms, row.status = cost, latency_ms, status
        await self._session.flush()

    async def get(self, run_id: str) -> tuple[float, float, str] | None:
        row = await self._session.get(TraceIndex, run_id)
        return (row.cost, row.latency_ms, row.status) if row else None


# --- Verdicts -------------------------------------------------------------------------


class VerdictRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, version_id: int, verdict: Verdict) -> int:
        """Store the full verdict plus one row per dimension score."""
        row = VerdictRecord(
            version_id=version_id,
            run_id=verdict.run_id,
            verdict=verdict.verdict.value,
            stability=verdict.stability.value,
            score=verdict.score,
            confidence=verdict.confidence,
            payload=verdict.model_dump(mode="json"),
        )
        for score in verdict.scores:
            row.dimension_scores.append(
                DimensionScoreRecord(
                    dimension=score.dimension.value,
                    score=score.score,
                    conf=score.confidence,
                    evidence=list(score.evidence_ids),
                )
            )
        self._session.add(row)
        await self._session.flush()
        return row.id

    async def latest_for_version(self, version_id: int) -> Verdict | None:
        row = await self._session.scalar(
            select(VerdictRecord)
            .where(VerdictRecord.version_id == version_id)
            .order_by(VerdictRecord.created_at.desc(), VerdictRecord.id.desc())
            .limit(1)
        )
        return Verdict.model_validate(row.payload) if row else None
