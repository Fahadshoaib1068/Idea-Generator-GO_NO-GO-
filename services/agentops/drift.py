"""M13 drift report, run after each ingestion (Guide Section 7).

- **Data freshness**: share of cards fetched in the last 30 days, newest fetch
  per source.
- **Niche coverage**: niches, niches with gaps, cards without a niche.
- **Verdict distribution shift**: verdict shares in the last ``window`` days
  against the window before, with the total variation distance (0 = same,
  1 = completely different). Above 0.2 the report flags it.

    python -m services.agentops.drift            # writes eval/results/drift/<date>.json
"""

from __future__ import annotations

import asyncio
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from services.kb.repository import CardRepository
from services.storage.models import CardRecord, GapRecord, NicheRecord, VerdictRecord

ROOT = Path(__file__).resolve().parents[2]
SHIFT_ALERT = 0.2


def total_variation(a: Counter[str], b: Counter[str]) -> float | None:
    na, nb = sum(a.values()), sum(b.values())
    if not na or not nb:
        return None
    keys = set(a) | set(b)
    return round(0.5 * sum(abs(a[k] / na - b[k] / nb) for k in keys), 3)


async def drift_report(
    sessions: async_sessionmaker[AsyncSession], window_days: int = 7, now: datetime | None = None
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    async with sessions() as session:
        stats = await CardRepository(session).stats(today=now.date())
        niches = await session.scalar(select(func.count()).select_from(NicheRecord)) or 0
        with_gaps = await session.scalar(select(func.count(func.distinct(GapRecord.niche_id)))) or 0
        unassigned = (
            await session.scalar(
                select(func.count()).select_from(CardRecord).where(CardRecord.niche_id.is_(None))
            )
            or 0
        )
        rows = (
            await session.execute(
                select(VerdictRecord.verdict, VerdictRecord.created_at).where(
                    VerdictRecord.created_at >= now - timedelta(days=2 * window_days)
                )
            )
        ).all()
    recent: Counter[str] = Counter()
    before: Counter[str] = Counter()
    for label, created in rows:
        (recent if created >= now - timedelta(days=window_days) else before)[label] += 1
    shift = total_variation(recent, before)
    return {
        "generated_at": now.isoformat(),
        "freshness": {
            "cards": stats.cards,
            "fresh_days": stats.fresh_days,
            "fresh_share": round(stats.fresh_cards / stats.cards, 3) if stats.cards else 0.0,
            "newest_fetch_by_source": {
                s: v.newest_fetched.isoformat() if v.newest_fetched else None
                for s, v in sorted(stats.sources.items())
            },
        },
        "coverage": {
            "niches": niches,
            "niches_with_gaps": with_gaps,
            "cards_without_niche": unassigned,
            "niche_tags": stats.niche_tags,
        },
        "verdict_shift": {
            "window_days": window_days,
            "recent": dict(recent),
            "previous": dict(before),
            "total_variation": shift,
            "alert": shift is not None and shift > SHIFT_ALERT,
        },
    }


async def _cli() -> dict[str, Any]:
    from services.kb.runtime import KbSettings
    from services.storage.database import create_engine, create_session_factory

    engine = create_engine(KbSettings().database_url.get_secret_value())
    try:
        report = await drift_report(create_session_factory(engine))
    finally:
        await engine.dispose()
    out = ROOT / "eval" / "results" / "drift" / f"{datetime.now(UTC):%Y-%m-%d}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(asyncio.run(_cli()), indent=2))
