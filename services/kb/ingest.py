"""M6i ingestion: scouted cards -> de-duplicated cards (Postgres) + chunks (Chroma).

Steps for every card: validate, de-duplicate, chunk, embed, index.

De-duplication makes runs repeatable:
- The same item from the same source has the same card id (M4 ``card_id``).
- The same product from another platform has the same canonical URL; it becomes
  another *sighting* (``card_sources`` row) of the existing card, not a new card.
- An unchanged card (same content hash) is skipped; a changed one is updated
  and its chunks are re-embedded.

Every run writes one ``ingestion_runs`` row per source (added, updated, dropped).

CLI (CronJob entry point)::

    python -m services.kb.ingest --snapshot data/snapshots/cards.jsonl
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import uuid
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from pydantic import ValidationError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from schemas.cards import IdeaCard
from services.kb.chunking import chunk_card
from services.kb.embeddings import Embedder
from services.kb.repository import CardRepository, canonical_url, content_hash
from services.kb.vectorstore import ChunkRecord, VectorStore, date_int

logger = logging.getLogger(__name__)

EMBED_BATCH = 128


@dataclass
class SourceCounts:
    added: int = 0
    updated: int = 0
    dropped: int = 0
    chunks: int = 0


@dataclass
class IngestionReport:
    run_id: str
    sources: dict[str, SourceCounts] = field(default_factory=dict)
    invalid: int = 0
    orphans_removed: int = 0

    @property
    def added(self) -> int:
        return sum(c.added for c in self.sources.values())

    @property
    def updated(self) -> int:
        return sum(c.updated for c in self.sources.values())

    @property
    def dropped(self) -> int:
        return sum(c.dropped for c in self.sources.values())


def read_snapshot(path: str | Path) -> tuple[list[IdeaCard], int]:
    """Cards from a JSON-lines snapshot; invalid lines are counted, not fatal."""
    cards, invalid = [], 0
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                cards.append(IdeaCard.model_validate_json(line))
            except (ValidationError, json.JSONDecodeError):
                invalid += 1
    return cards, invalid


class Ingestor:
    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        store: VectorStore,
        embedder: Embedder,
    ) -> None:
        self.sessions = sessions
        self.store = store
        self.embedder = embedder

    def _records(self, card: IdeaCard) -> list[ChunkRecord]:
        return [
            ChunkRecord(
                chunk_id=chunk.chunk_id,
                card_id=card.id,
                text=chunk.text,
                source=card.source.value,
                published=date_int(card.published_at),
                fetched=date_int(card.fetched_at),
                niches=tuple(card.niche_tags),
            )
            for chunk in chunk_card(card)
        ]

    def _index(self, records: list[ChunkRecord]) -> None:
        for start in range(0, len(records), EMBED_BATCH):
            batch = records[start : start + EMBED_BATCH]
            self.store.upsert(batch, self.embedder.embed([r.text for r in batch]))

    async def ingest(
        self, cards: Sequence[IdeaCard], run_id: str | None = None, invalid: int = 0
    ) -> IngestionReport:
        report = IngestionReport(run_id=run_id or f"ing_{uuid.uuid4().hex[:12]}", invalid=invalid)
        async with self.sessions() as session:
            repo = CardRepository(session)
            runs = {}
            for source in sorted({c.source.value for c in cards}):
                runs[source] = await repo.start_run(report.run_id, source)
                report.sources[source] = SourceCounts()
            try:
                to_index: list[ChunkRecord] = []
                reindexed: list[str] = []
                seen: set[str] = set()
                for card in cards:
                    counts = report.sources[card.source.value]
                    canonical = canonical_url(str(card.url))
                    if card.id in seen or canonical in seen:
                        counts.dropped += 1  # duplicate inside this batch
                        continue
                    seen.update((card.id, canonical))
                    digest = content_hash(card)
                    row = await repo.find(card.id, canonical)
                    if row is None:
                        records = self._records(card)
                        row = repo.insert(card, canonical, digest, len(records))
                        repo.add_sighting(row, card)
                        to_index.extend(records)
                        counts.added += 1
                        counts.chunks += len(records)
                    elif row.id == card.id and row.content_hash != digest:
                        records = self._records(card)
                        repo.apply(row, card)
                        row.content_hash = digest
                        row.chunk_count = len(records)
                        repo.add_sighting(row, card)
                        reindexed.append(card.id)
                        to_index.extend(records)
                        counts.updated += 1
                        counts.chunks += len(records)
                    elif repo.add_sighting(row, card):
                        counts.updated += 1  # same product seen on another platform or URL
                    else:
                        counts.dropped += 1  # already known, unchanged
                await session.flush()
                # Vector store first: if Postgres then fails, the run is repeated and
                # upserts by chunk id simply overwrite; orphans are removed below.
                for card_id in reindexed:
                    self.store.delete_card(card_id)
                self._index(to_index)
                now = datetime.now(UTC)
                for source, run in runs.items():
                    counts = report.sources[source]
                    run.added, run.updated = counts.added, counts.updated
                    run.dropped, run.chunks = counts.dropped, counts.chunks
                    run.status, run.finished_at = "succeeded", now
                await session.commit()
            except Exception as exc:
                await session.rollback()
                await self._record_failure(report.run_id, list(runs), str(exc))
                raise
            report.orphans_removed = await self.remove_orphans(repo)
        logger.info(
            "ingestion finished",
            extra={
                "run_id": report.run_id,
                "added": report.added,
                "updated": report.updated,
                "dropped": report.dropped,
                "invalid": report.invalid,
            },
        )
        return report

    async def _record_failure(self, run_id: str, sources: list[str], error: str) -> None:
        async with self.sessions() as session:
            repo = CardRepository(session)
            for source in sources:
                run = await repo.start_run(run_id, source)
                run.status, run.error = "failed", error[:2000]
                run.finished_at = datetime.now(UTC)
            await session.commit()

    async def remove_orphans(self, repo: CardRepository) -> int:
        """Chunks whose card is not in Postgres (an interrupted earlier run)."""
        known = await repo.all_ids()
        orphans = {r.card_id for r in self.store.all_records()} - known
        for card_id in orphans:
            self.store.delete_card(card_id)
        return len(orphans)


def summary(report: IngestionReport) -> dict[str, object]:
    return {
        "run_id": report.run_id,
        "added": report.added,
        "updated": report.updated,
        "dropped": report.dropped,
        "invalid": report.invalid,
        "orphans_removed": report.orphans_removed,
        "by_source": {
            s: {"added": c.added, "updated": c.updated, "dropped": c.dropped, "chunks": c.chunks}
            for s, c in sorted(report.sources.items())
        },
    }


async def main(argv: list[str] | None = None) -> int:
    from services.kb.runtime import KbSettings, build_runtime

    parser = argparse.ArgumentParser(description="M6i: ingest a card snapshot into M6")
    parser.add_argument("--snapshot", help="JSON-lines cards (default: SCOUT_SNAPSHOT_PATH)")
    args = parser.parse_args(argv)
    settings = KbSettings()
    runtime = await build_runtime(settings, create_tables=settings.db_auto_create)
    try:
        cards, invalid = read_snapshot(args.snapshot or settings.scout_snapshot_path)
        report = await runtime.ingestor().ingest(cards, invalid=invalid)
        by_source = Counter(c.source.value for c in cards)
        print(json.dumps({**summary(report), "read": dict(by_source)}, indent=2))
    finally:
        await runtime.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
