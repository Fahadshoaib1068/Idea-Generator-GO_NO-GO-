"""Postgres access for the knowledge base: cards, card sources, ingestion runs.

Cards here and chunks in the vector store share ids (``card_x`` and
``card_x#cN``), so a search hit always resolves to a card and its sources.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import AnyHttpUrl
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from schemas.cards import IdeaCard, Stage
from schemas.common import Source
from services.storage.models import CardRecord, CardSourceRecord, IngestionRun

_TRACKING = re.compile(r"^(utm_.*|ref|ref_src|source|fbclid|gclid)$", re.IGNORECASE)


def canonical_url(url: str) -> str:
    """Same product, same key: lower-case host without www, no fragment, no
    tracking parameters, no trailing slash."""
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower().removeprefix("www.")
    query = urlencode(sorted((k, v) for k, v in parse_qsl(parts.query) if not _TRACKING.match(k)))
    path = parts.path.rstrip("/") or ""
    return urlunsplit(("https", host, path, query, ""))


def content_hash(card: IdeaCard) -> str:
    parts = [
        card.name,
        card.summary,
        card.problem,
        card.customer,
        card.text,
        ",".join(card.niche_tags),
        card.stage.value,
    ]
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


def to_card(row: CardRecord) -> IdeaCard:
    return IdeaCard(
        id=row.id,
        name=row.name,
        summary=row.summary,
        problem=row.problem,
        customer=row.customer,
        niche_tags=list(row.niche_tags or []),
        stage=Stage(row.stage),
        funding_usd=row.funding_usd,
        source=Source(row.source),
        url=AnyHttpUrl(row.url),
        published_at=row.published_at,
        fetched_at=row.fetched_at,
        text=row.text,
    )


@dataclass(frozen=True)
class StoredCard:
    card: IdeaCard
    platforms: tuple[str, ...]
    urls: tuple[str, ...]


class CardRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find(self, card_id: str, canonical: str) -> CardRecord | None:
        row = await self.session.get(
            CardRecord, card_id, options=[selectinload(CardRecord.sources)]
        )
        if row is not None:
            return row
        result = await self.session.execute(
            select(CardRecord)
            .where(CardRecord.canonical_url == canonical)
            .options(selectinload(CardRecord.sources))
        )
        return result.scalar_one_or_none()

    def insert(self, card: IdeaCard, canonical: str, digest: str, chunk_count: int) -> CardRecord:
        row = CardRecord(
            id=card.id,
            canonical_url=canonical,
            content_hash=digest,
            chunk_count=chunk_count,
            sources=[],
        )
        self.apply(row, card)
        self.session.add(row)
        return row

    @staticmethod
    def apply(row: CardRecord, card: IdeaCard) -> None:
        row.name = card.name
        row.summary = card.summary
        row.problem = card.problem
        row.customer = card.customer
        row.niche_tags = list(card.niche_tags)
        row.stage = card.stage.value
        row.funding_usd = card.funding_usd
        row.source = card.source.value
        row.url = str(card.url)
        row.published_at = card.published_at
        row.fetched_at = card.fetched_at
        row.text = card.text

    @staticmethod
    def add_sighting(row: CardRecord, card: IdeaCard) -> bool:
        """Record that ``card`` was seen on its platform. False if already known."""
        url = str(card.url)
        for sighting in row.sources:
            if sighting.platform == card.source.value and sighting.url == url:
                if card.fetched_at > sighting.fetched_at:
                    sighting.fetched_at = card.fetched_at
                return False
        row.sources.append(
            CardSourceRecord(platform=card.source.value, url=url, fetched_at=card.fetched_at)
        )
        return True

    async def get_many(self, card_ids: list[str]) -> dict[str, StoredCard]:
        if not card_ids:
            return {}
        result = await self.session.execute(
            select(CardRecord)
            .where(CardRecord.id.in_(card_ids))
            .options(selectinload(CardRecord.sources))
        )
        return {
            row.id: StoredCard(
                card=to_card(row),
                platforms=tuple(sorted({s.platform for s in row.sources} or {row.source})),
                urls=tuple(s.url for s in row.sources),
            )
            for row in result.scalars()
        }

    async def all_cards(self) -> list[IdeaCard]:
        result = await self.session.execute(select(CardRecord).order_by(CardRecord.id))
        return [to_card(row) for row in result.scalars()]

    async def all_ids(self) -> set[str]:
        return set((await self.session.execute(select(CardRecord.id))).scalars())

    async def index_version(self) -> str:
        """Changes whenever an ingestion run finishes: part of every retrieval cache key."""
        last = await self.session.scalar(select(func.max(IngestionRun.id)))
        cards = await self.session.scalar(select(func.count()).select_from(CardRecord))
        return f"i{last or 0}-c{cards or 0}"

    # --- ingestion runs -------------------------------------------------------------

    async def start_run(self, run_id: str, source: str) -> IngestionRun:
        run = IngestionRun(run_id=run_id, source=source, status="running")
        self.session.add(run)
        await self.session.flush()
        return run

    async def recent_runs(self, limit: int = 10) -> list[IngestionRun]:
        result = await self.session.execute(
            select(IngestionRun).order_by(IngestionRun.id.desc()).limit(limit)
        )
        return list(result.scalars())

    # --- freshness and coverage ---------------------------------------------------

    async def stats(self, today: date | None = None, fresh_days: int = 30) -> KbStats:
        today = today or datetime.now(UTC).date()
        rows = (
            await self.session.execute(
                select(
                    CardRecord.source,
                    CardRecord.fetched_at,
                    CardRecord.published_at,
                    CardRecord.niche_tags,
                    CardRecord.chunk_count,
                )
            )
        ).all()
        sightings = (
            await self.session.execute(
                select(
                    CardSourceRecord.platform, func.count(func.distinct(CardSourceRecord.card_id))
                ).group_by(CardSourceRecord.platform)
            )
        ).all()
        stats = KbStats(cards=len(rows))
        cutoff = today - timedelta(days=fresh_days)
        tags: Counter[str] = Counter()
        for source, fetched, published, niche_tags, chunks in rows:
            per = stats.sources.setdefault(source, SourceStats())
            per.cards += 1
            per.newest_fetched = max(filter(None, [per.newest_fetched, fetched]))
            if published:
                per.newest_published = max(filter(None, [per.newest_published, published]))
            stats.chunks += chunks
            if fetched >= cutoff:
                stats.fresh_cards += 1
            tags.update(niche_tags or [])
        stats.platform_sightings = {platform: count for platform, count in sightings}
        stats.niche_tags = len(tags)
        stats.niches_with_5_plus = sum(1 for count in tags.values() if count >= 5)
        stats.top_niches = tags.most_common(15)
        stats.fresh_days = fresh_days
        return stats


@dataclass
class SourceStats:
    cards: int = 0
    newest_fetched: date | None = None
    newest_published: date | None = None


@dataclass
class KbStats:
    cards: int = 0
    chunks: int = 0
    fresh_cards: int = 0
    fresh_days: int = 30
    sources: dict[str, SourceStats] = field(default_factory=dict)
    platform_sightings: dict[str, int] = field(default_factory=dict)
    niche_tags: int = 0
    niches_with_5_plus: int = 0
    top_niches: list[tuple[str, int]] = field(default_factory=list)
