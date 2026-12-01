"""M7 analysis job: recompute niches, monthly series, trends and gaps.

Reads every card (Postgres) and its stored headline embedding (Chroma, chunk
``#c0``). No model is loaded and nothing is fetched from the internet. Runs
after M6i ingestion (a CronJob in the platform phase)::

    python -m services.analyst.job
"""

from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import date

import numpy as np

from services.analyst.analysis import analyse
from services.analyst.store import NicheRepository
from services.kb.repository import CardRepository
from services.kb.runtime import KbRuntime, KbSettings, build_runtime

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class AnalysisReport:
    run_id: str
    cards: int
    skipped_without_vector: int
    niches: int
    gaps: int
    trends: dict[str, int]


async def run_analysis(rt: KbRuntime, today: date | None = None) -> AnalysisReport:
    async with rt.sessions() as session:
        cards = await CardRepository(session).all_cards()
    vectors = await asyncio.to_thread(rt.store.embeddings, [f"{c.id}#c0" for c in cards])
    usable = [c for c in cards if f"{c.id}#c0" in vectors]
    matrix = np.array([vectors[f"{c.id}#c0"] for c in usable], dtype=np.float64)
    if today is None:
        today = max((c.fetched_at for c in usable), default=date.today())
    results = analyse(usable, matrix, today=today) if usable else []
    run_id = f"nic_{uuid.uuid4().hex[:12]}"
    async with rt.sessions() as session:
        await NicheRepository(session).replace_all(results, run_id)
        await session.commit()
    trends: dict[str, int] = {}
    for r in results:
        trends[r.trend] = trends.get(r.trend, 0) + 1
    report = AnalysisReport(
        run_id=run_id,
        cards=len(usable),
        skipped_without_vector=len(cards) - len(usable),
        niches=len(results),
        gaps=sum(len(r.gaps) for r in results),
        trends=trends,
    )
    logger.info("niche analysis finished", extra=report.__dict__)
    return report


async def main() -> int:
    settings = KbSettings()
    rt = await build_runtime(settings, create_tables=settings.db_auto_create)
    try:
        report = await run_analysis(rt)
        print(json.dumps(report.__dict__, indent=2))
    finally:
        await rt.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
