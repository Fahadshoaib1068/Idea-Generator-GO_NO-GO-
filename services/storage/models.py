"""M2 relational model (Guide Section 2, Figure 1).

Portable SQLAlchemy types are used so the same models run on PostgreSQL
(production) and SQLite (lightweight tests). Closed sets are stored as strings
guarded by CHECK constraints, which keeps migrations simple and portable.
JSON columns become JSONB on PostgreSQL.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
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


# =============================================================================
# Knowledge base (M6, M6i, M7): Guide Section 2, Figure 1, right-hand side.
# Chunks and embeddings live in the vector store (Chroma); these tables hold
# the cards, where each card was seen, niches and ingestion runs. Every chunk
# id in Chroma is ``<card id>#c<n>``, so both stores share the same card ids.
# =============================================================================

CARD_SOURCES = ("hackernews", "github", "producthunt", "reddit", "yc")
CARD_STAGES = (
    "idea",
    "prototype",
    "launched",
    "pre_seed",
    "seed",
    "series_a",
    "series_b_plus",
    "acquired",
    "defunct",
    "unknown",
)
INGESTION_STATUSES = ("running", "succeeded", "failed")


class CardRecord(Base):
    """An idea card (schemas.cards.IdeaCard). ``summary`` is the guide's one_liner."""

    __tablename__ = "cards"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(String(500), nullable=False)
    problem: Mapped[str] = mapped_column(Text, nullable=False, default="")
    customer: Mapped[str] = mapped_column(Text, nullable=False, default="")
    niche_tags: Mapped[list[str]] = mapped_column(JsonType, default=list)
    stage: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    funding_usd: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The platform the card was first seen on; every sighting is in card_sources.
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    # Normalised URL and text hash: how re-ingestion finds the same product again.
    canonical_url: Mapped[str] = mapped_column(String(2000), nullable=False, unique=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    published_at: Mapped[date | None] = mapped_column(Date, nullable=True)
    fetched_at: Mapped[date] = mapped_column(Date, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    chunk_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # The niche M7 assigned the card to (Guide Figure 1: "cards link to niches").
    niche_id: Mapped[str | None] = mapped_column(
        ForeignKey("niches.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    sources: Mapped[list[CardSourceRecord]] = relationship(
        back_populates="card", cascade="all, delete-orphan"
    )

    __table_args__ = (
        CheckConstraint(_in("source", CARD_SOURCES), name="source_values"),
        CheckConstraint(_in("stage", CARD_STAGES), name="stage_values"),
        CheckConstraint("funding_usd IS NULL OR funding_usd >= 0", name="funding_non_negative"),
        CheckConstraint("chunk_count >= 0", name="chunk_count_non_negative"),
        Index("ix_cards_source_published", "source", "published_at"),
    )


class CardSourceRecord(Base):
    """One sighting of a card on a platform (the same product can appear on several)."""

    __tablename__ = "card_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    card_id: Mapped[str] = mapped_column(
        ForeignKey("cards.id", ondelete="CASCADE"), nullable=False, index=True
    )
    platform: Mapped[str] = mapped_column(String(20), nullable=False)
    url: Mapped[str] = mapped_column(String(2000), nullable=False)
    fetched_at: Mapped[date] = mapped_column(Date, nullable=False)

    card: Mapped[CardRecord] = relationship(back_populates="sources")

    __table_args__ = (
        UniqueConstraint("card_id", "platform", "url", name="uq_card_sources_card_platform_url"),
        CheckConstraint(_in("platform", CARD_SOURCES), name="platform_values"),
    )


NICHE_TRENDS = ("rising", "flat", "saturated")


class NicheRecord(Base):
    """A named niche (M7): a cluster of cards, its trend and its keywords."""

    __tablename__ = "niches"

    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False, unique=True)
    size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    trend_slope: Mapped[float | None] = mapped_column(Float, nullable=True)
    trend: Mapped[str] = mapped_column(String(20), nullable=False, default="flat")
    keywords: Mapped[list[str]] = mapped_column(JsonType, default=list)
    products: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    analysis_run: Mapped[str] = mapped_column(String(40), nullable=False, default="")
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)

    __table_args__ = (
        CheckConstraint("size >= 0 AND products >= 0", name="size_non_negative"),
        CheckConstraint(_in("trend", NICHE_TRENDS), name="trend_values"),
    )


class NicheStatRecord(Base):
    """Monthly time series per niche (M7)."""

    __tablename__ = "niche_stats"

    niche_id: Mapped[str] = mapped_column(
        ForeignKey("niches.id", ondelete="CASCADE"), primary_key=True
    )
    month: Mapped[str] = mapped_column(String(7), primary_key=True)  # YYYY-MM
    launches: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    mentions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    __table_args__ = (
        CheckConstraint("launches >= 0 AND mentions >= 0", name="counts_non_negative"),
    )


class IngestionRun(Base):
    """One M6i run over one source: how many cards were added, updated and dropped."""

    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    added: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    dropped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    chunks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="running")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), nullable=True)

    __table_args__ = (
        UniqueConstraint("run_id", "source", name="uq_ingestion_runs_run_id_source"),
        CheckConstraint(_in("source", CARD_SOURCES), name="source_values"),
        CheckConstraint(_in("status", INGESTION_STATUSES), name="status_values"),
        CheckConstraint(
            "added >= 0 AND updated >= 0 AND dropped >= 0 AND chunks >= 0",
            name="counts_non_negative",
        ),
    )


class GapRecord(Base):
    """A gap (M7 -> M8, M9): recurring demand in a niche with few products serving it."""

    __tablename__ = "gaps"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    niche_id: Mapped[str] = mapped_column(
        ForeignKey("niches.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    # Evidence ids (card_x#cN) of the complaints and requests behind the gap.
    evidence_ids: Mapped[list[str]] = mapped_column(JsonType, default=list)
    demand: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    supply: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    score: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)

    __table_args__ = (CheckConstraint("demand >= 0 AND supply >= 0", name="counts_non_negative"),)
