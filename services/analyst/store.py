"""Postgres access for M7: write an analysis run, read niches, series and gaps."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from services.analyst.analysis import NicheResult
from services.storage.models import CardRecord, GapRecord, NicheRecord, NicheStatRecord


@dataclass(frozen=True)
class GapView:
    id: str
    niche_id: str
    niche: str
    title: str
    description: str
    evidence_ids: list[str]
    demand: int
    supply: int
    score: float


@dataclass(frozen=True)
class NicheView:
    id: str
    name: str
    keywords: list[str]
    size: int
    products: int
    trend: str
    trend_slope: float


class NicheRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def replace_all(self, results: list[NicheResult], run_id: str) -> None:
        """One analysis run replaces the previous one (niches are recomputed, not edited)."""
        await self.session.execute(update(CardRecord).values(niche_id=None))
        await self.session.execute(delete(GapRecord))
        await self.session.execute(delete(NicheStatRecord))
        await self.session.execute(delete(NicheRecord))
        await self.session.flush()
        for r in results:
            self.session.add(
                NicheRecord(
                    id=r.id,
                    name=r.name,
                    size=r.size,
                    trend_slope=r.slope,
                    trend=r.trend,
                    keywords=r.keywords,
                    products=r.products,
                    analysis_run=run_id,
                )
            )
        await self.session.flush()
        for r in results:
            for month, stat in r.series.items():
                self.session.add(
                    NicheStatRecord(
                        niche_id=r.id, month=month, launches=stat.launches, mentions=stat.mentions
                    )
                )
            for gap in r.gaps:
                self.session.add(
                    GapRecord(
                        id=gap.id,
                        niche_id=r.id,
                        title=gap.title,
                        description=gap.description,
                        evidence_ids=gap.evidence_ids,
                        demand=gap.demand,
                        supply=gap.supply,
                        score=gap.score,
                    )
                )
            for start in range(0, len(r.card_ids), 500):
                await self.session.execute(
                    update(CardRecord)
                    .where(CardRecord.id.in_(r.card_ids[start : start + 500]))
                    .values(niche_id=r.id)
                )
        await self.session.flush()

    async def niches(self, trend: str | None = None) -> list[NicheView]:
        query = select(NicheRecord).order_by(NicheRecord.size.desc(), NicheRecord.id)
        if trend:
            query = query.where(NicheRecord.trend == trend)
        return [
            NicheView(
                id=n.id,
                name=n.name,
                keywords=list(n.keywords or []),
                size=n.size,
                products=n.products,
                trend=n.trend,
                trend_slope=n.trend_slope or 0.0,
            )
            for n in (await self.session.execute(query)).scalars()
        ]

    async def series(self, niche_id: str) -> list[tuple[str, int, int]]:
        rows = await self.session.execute(
            select(NicheStatRecord.month, NicheStatRecord.launches, NicheStatRecord.mentions)
            .where(NicheStatRecord.niche_id == niche_id)
            .order_by(NicheStatRecord.month)
        )
        return [(m, launches, mentions) for m, launches, mentions in rows.all()]

    async def gaps(self, niche_ids: list[str] | None = None, limit: int = 50) -> list[GapView]:
        query = (
            select(GapRecord, NicheRecord.name)
            .join(NicheRecord, NicheRecord.id == GapRecord.niche_id)
            .order_by(GapRecord.score.desc(), GapRecord.id)
            .limit(limit)
        )
        if niche_ids is not None:
            query = query.where(GapRecord.niche_id.in_(niche_ids))
        return [
            GapView(
                id=g.id,
                niche_id=g.niche_id,
                niche=name,
                title=g.title,
                description=g.description,
                evidence_ids=list(g.evidence_ids or []),
                demand=g.demand,
                supply=g.supply,
                score=g.score,
            )
            for g, name in (await self.session.execute(query)).all()
        ]

    async def niche_of_cards(self, card_ids: list[str]) -> dict[str, str]:
        if not card_ids:
            return {}
        rows = await self.session.execute(
            select(CardRecord.id, CardRecord.niche_id).where(CardRecord.id.in_(card_ids))
        )
        return {cid: nid for cid, nid in rows.all() if nid}
