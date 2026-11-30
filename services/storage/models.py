"""M2 relational model (Guide Section 2, Figure 1).

Portable SQLAlchemy types are used so the same models run on PostgreSQL
(production) and SQLite (lightweight tests). Closed sets are stored as strings
guarded by CHECK constraints, which keeps migrations simple and portable.
JSON columns become JSONB on PostgreSQL.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Text,
    TypeDecorator,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.engine import Dialect
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

# Deterministic constraint names make migrations reviewable and reversible.
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

JsonType = JSON().with_variant(JSONB(), "postgresql")

COMPUTE_VALUES = ("laptop", "free_gpu", "paid")
GOAL_VALUES = ("startup", "portfolio", "course_project")
IDEA_SOURCES = ("own", "generated")
RUN_KINDS = ("discover", "validate")
RUN_STATES = (
    "queued",
    "running",
    "waiting_for_answer",
    "waiting_for_approval",
    "succeeded",
    "failed",
    "cancelled",
)
VERDICT_VALUES = ("GO", "PIVOT", "NO-GO", "INSUFFICIENT_EVIDENCE")
STABILITY_VALUES = ("STABLE", "BORDERLINE")
DIMENSIONS = ("demand_pain", "competition", "differentiation", "feasibility", "risk", "learning")
APPROVAL_DECISIONS = ("pending", "approve", "decline")


def _in(column: str, values: tuple[str, ...]) -> str:
    quoted = ", ".join(f"'{v}'" for v in values)
    return f"{column} IN ({quoted})"


def utcnow() -> datetime:
    return datetime.now(UTC)


class UTCDateTime(TypeDecorator[datetime]):
    """Timezone-aware UTC timestamps on every backend.

    PostgreSQL stores ``timestamptz``; SQLite has no time zones and returns naive
    values, so they are stamped as UTC on the way out. Naive input is rejected.
    """

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("naive datetime; use timezone-aware UTC values")
        return value.astimezone(UTC)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        return value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    # Argon2id hash. The plaintext password is never stored.
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    profile: Mapped[Profile | None] = relationship(
        back_populates="user", cascade="all, delete-orphan", uselist=False
    )

    __table_args__ = (CheckConstraint("email = lower(email)", name="email_lowercase"),)


class Profile(Base):
    __tablename__ = "profiles"

    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    skills: Mapped[list[str]] = mapped_column(JsonType, default=list)
    hours_per_week: Mapped[float] = mapped_column(Float, nullable=False)
    weeks_available: Mapped[int] = mapped_column(Integer, nullable=False)
    team_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    compute: Mapped[str] = mapped_column(String(20), nullable=False, default="laptop")
    goal: Mapped[str] = mapped_column(String(20), nullable=False)
    interests: Mapped[list[str]] = mapped_column(JsonType, default=list)
    # Bumped on every update; part of every verdict cache key.
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    user: Mapped[User] = relationship(back_populates="profile")

    __table_args__ = (
        CheckConstraint("hours_per_week > 0 AND hours_per_week <= 168", name="hours_range"),
        CheckConstraint("weeks_available BETWEEN 1 AND 52", name="weeks_range"),
        CheckConstraint("team_size BETWEEN 1 AND 10", name="team_range"),
        CheckConstraint(_in("compute", COMPUTE_VALUES), name="compute_values"),
        CheckConstraint(_in("goal", GOAL_VALUES), name="goal_values"),
        CheckConstraint("version >= 1", name="version_positive"),
    )


class Idea(Base):
    __tablename__ = "ideas"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False, default="own")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    versions: Mapped[list[IdeaVersion]] = relationship(
        back_populates="idea", cascade="all, delete-orphan", order_by="IdeaVersion.version"
    )

    __table_args__ = (CheckConstraint(_in("source", IDEA_SOURCES), name="source_values"),)


class IdeaVersion(Base):
    __tablename__ = "idea_versions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idea_id: Mapped[str] = mapped_column(ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    idea: Mapped[Idea] = relationship(back_populates="versions")

    __table_args__ = (
        UniqueConstraint("idea_id", "version", name="uq_idea_versions_idea_id_version"),
        CheckConstraint("version >= 1", name="version_positive"),
    )


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    state: Mapped[str] = mapped_column(String(30), nullable=False, default="queued")
    idea_id: Mapped[str | None] = mapped_column(
        ForeignKey("ideas.id", ondelete="SET NULL"), nullable=True
    )
    request: Mapped[dict[str, Any]] = mapped_column(JsonType, default=dict)
    cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    __table_args__ = (
        CheckConstraint(_in("kind", RUN_KINDS), name="kind_values"),
        CheckConstraint(_in("state", RUN_STATES), name="state_values"),
        CheckConstraint("cost_usd >= 0", name="cost_non_negative"),
    )


class VerdictRecord(Base):
    __tablename__ = "verdicts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    version_id: Mapped[int] = mapped_column(
        ForeignKey("idea_versions.id", ondelete="CASCADE"), nullable=False, index=True
    )
    run_id: Mapped[str | None] = mapped_column(
        ForeignKey("runs.id", ondelete="SET NULL"), nullable=True
    )
    verdict: Mapped[str] = mapped_column(String(30), nullable=False)
    stability: Mapped[str] = mapped_column(String(20), nullable=False, default="STABLE")
    score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    # Full Verdict JSON (schemas.verdict.Verdict), the source of truth for the card.
    payload: Mapped[dict[str, Any]] = mapped_column(JsonType, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    dimension_scores: Mapped[list[DimensionScoreRecord]] = relationship(
        back_populates="verdict_record", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(_in("verdict", VERDICT_VALUES), name="verdict_values"),
        CheckConstraint(_in("stability", STABILITY_VALUES), name="stability_values"),
        CheckConstraint("score IS NULL OR (score >= 0 AND score <= 100)", name="score_range"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="confidence_range"),
    )


class DimensionScoreRecord(Base):
    __tablename__ = "dimension_scores"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    verdict_id: Mapped[int] = mapped_column(
        ForeignKey("verdicts.id", ondelete="CASCADE"), nullable=False
    )
    dimension: Mapped[str] = mapped_column(String(30), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    conf: Mapped[float] = mapped_column(Float, nullable=False)
    evidence: Mapped[list[str]] = mapped_column(JsonType, default=list)

    verdict_record: Mapped[VerdictRecord] = relationship(back_populates="dimension_scores")

    __table_args__ = (
        UniqueConstraint("verdict_id", "dimension", name="uq_dimension_scores_verdict_dimension"),
        CheckConstraint(_in("dimension", DIMENSIONS), name="dimension_values"),
        CheckConstraint("score >= 0 AND score <= 5", name="score_range"),
        CheckConstraint("conf >= 0 AND conf <= 1", name="conf_range"),
    )


class Approval(Base):
    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    run_id: Mapped[str] = mapped_column(
        ForeignKey("runs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    estimated_cost_usd: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    decision: Mapped[str] = mapped_column(String(20), nullable=False, default="pending")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    __table_args__ = (
        CheckConstraint(_in("decision", APPROVAL_DECISIONS), name="decision_values"),
        CheckConstraint("estimated_cost_usd >= 0", name="cost_non_negative"),
    )


class TraceIndex(Base):
    """One summary row per run; full traces live in M13 (traces/*.jsonl)."""

    __tablename__ = "traces_index"

    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), primary_key=True)
    cost: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    latency_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(30), nullable=False)


class Conversation(Base):
    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    idea_id: Mapped[str] = mapped_column(
        ForeignKey("ideas.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    turns: Mapped[list[dict[str, Any]]] = mapped_column(JsonType, default=list)


Index("ix_runs_user_created", Run.user_id, Run.created_at)
