"""Scout runs: all selected sources concurrently, each isolated.

- Every source gets its own timeout and retries (on top of M5's HTTP retries).
- A failing or unavailable source is reported and skipped; the others still
  finish (partial success).
- Results are de-duplicated through the ``CardStore``; running twice is safe.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from datetime import UTC, datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from schemas.cards import IdeaCard
from services.scouts.connectors import (
    SourceConnector,
    SourceTemporaryError,
    SourceUnavailableError,
)
from services.scouts.store import CardStore

logger = logging.getLogger(__name__)


class ScoutMode(StrEnum):
    ON_DEMAND = "on_demand"
    SCHEDULED = "scheduled"


class SourceStatus(StrEnum):
    OK = "ok"
    UNAVAILABLE = "unavailable"
    FAILED = "failed"


class SourceResult(BaseModel):
    source: str
    status: SourceStatus
    fetched: int = 0
    added: int = 0
    duplicates: int = 0
    attempts: int = 0
    seconds: float = 0.0
    error: str | None = None


class ScoutReport(BaseModel):
    run_id: str
    mode: ScoutMode
    query: str | None
    started_at: datetime
    finished_at: datetime
    sources: list[SourceResult]
    cards: list[IdeaCard] = Field(default_factory=list)

    @property
    def added(self) -> int:
        return sum(s.added for s in self.sources)

    @property
    def partial(self) -> bool:
        statuses = {s.status for s in self.sources}
        return SourceStatus.OK in statuses and len(statuses) > 1


class ScoutRunner:
    def __init__(
        self,
        connectors: list[SourceConnector],
        store: CardStore,
        *,
        timeout_seconds: float = 60.0,
        max_attempts: int = 2,
        backoff_seconds: float = 2.0,
    ) -> None:
        self.connectors = connectors
        self.store = store
        self.timeout_seconds = timeout_seconds
        self.max_attempts = max_attempts
        self.backoff_seconds = backoff_seconds

    async def run(
        self,
        *,
        query: str | None = None,
        limit: int = 10,
        sources: list[str] | None = None,
    ) -> ScoutReport:
        """``query`` set = on-demand search; ``None`` = scheduled collection of new items."""
        mode = ScoutMode.ON_DEMAND if query else ScoutMode.SCHEDULED
        chosen = [c for c in self.connectors if not sources or c.name in sources]
        started = datetime.now(UTC)
        results = await asyncio.gather(*(self._one(c, query, limit) for c in chosen))
        cards = [card for _, batch in results for card in batch]
        report = ScoutReport(
            run_id=f"scout_{uuid.uuid4().hex[:12]}",
            mode=mode,
            query=query,
            started_at=started,
            finished_at=datetime.now(UTC),
            sources=[result for result, _ in results],
            cards=cards,
        )
        logger.info(
            "scout run finished",
            extra={
                "scout_run": report.run_id,
                "mode": mode.value,
                "sources": {s.source: s.status.value for s in report.sources},
                "added": report.added,
            },
        )
        return report

    async def _one(
        self, connector: SourceConnector, query: str | None, limit: int
    ) -> tuple[SourceResult, list[IdeaCard]]:
        started = time.perf_counter()
        attempts = 0
        error: str | None = None
        status = SourceStatus.FAILED
        cards: list[IdeaCard] = []
        while attempts < self.max_attempts:
            attempts += 1
            try:
                call = connector.search(query, limit) if query else connector.latest(limit)
                cards = await asyncio.wait_for(call, timeout=self.timeout_seconds)
                status, error = SourceStatus.OK, None
                break
            except SourceUnavailableError as exc:
                status, error = SourceStatus.UNAVAILABLE, str(exc)
                break  # retrying will not help (blocked, no credentials, rate limited)
            except (SourceTemporaryError, TimeoutError) as exc:
                status = SourceStatus.FAILED
                error = "timeout" if isinstance(exc, TimeoutError) else str(exc)
                if attempts < self.max_attempts:
                    await asyncio.sleep(self.backoff_seconds)
            except Exception as exc:  # a connector bug must not stop other sources
                logger.exception("scout connector crashed", extra={"source": connector.name})
                status, error = SourceStatus.FAILED, f"internal error: {type(exc).__name__}"
                break
        result = SourceResult(source=connector.name, status=status, attempts=attempts, error=error)
        if cards:
            stored = await self.store.upsert(cards)
            result.fetched, result.added, result.duplicates = (
                len(cards),
                stored.added,
                stored.duplicates,
            )
        result.seconds = round(time.perf_counter() - started, 3)
        if status is not SourceStatus.OK:
            logger.warning(
                "scout source not ok",
                extra={"source": connector.name, "status": status.value, "error": error},
            )
        return result, cards
