"""M7 niche selection for Discover: which niches fit this student's request?

The student's niche wish (or, without one, their interests and skills) is
searched in the knowledge base (M6). Every hit votes for the niche its card
belongs to, weighted by rank (1 / (rank + 1)). Niches with gaps and a rising
trend get a small bonus, because Discover looks for openings. Without any
search hit, the niches with the strongest gaps are offered instead.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from schemas.api import (
    GapItem,
    NicheChoice,
    NicheSelectRequest,
    NicheSelectResponse,
    NicheSummary,
    NicheTrend,
    SearchRequest,
    SearchResponse,
)
from services.analyst.store import GapView, NicheRepository, NicheView

Search = Callable[[SearchRequest], Awaitable[SearchResponse]]

TREND_BONUS = {"rising": 0.15, "flat": 0.0, "saturated": -0.1}
GAP_BONUS = 0.1


def summary(n: NicheView) -> NicheSummary:
    return NicheSummary(
        niche_id=n.id,
        name=n.name,
        keywords=n.keywords,
        size=n.size,
        products=n.products,
        trend=NicheTrend(n.trend),
        trend_growth=n.trend_slope,
    )


def gap_item(g: GapView) -> GapItem:
    return GapItem(
        gap_id=g.id,
        niche_id=g.niche_id,
        niche=g.niche,
        title=g.title,
        description=g.description,
        evidence_ids=g.evidence_ids,
        demand=g.demand,
        supply=g.supply,
        score=g.score,
    )


def queries_for(request: NicheSelectRequest) -> list[str]:
    if request.niche and request.niche.strip():
        return [request.niche.strip()]
    profile = request.profile
    queries = [i for i in profile.interests if i.strip()][:3]
    if not queries and profile.skills:
        queries = [" ".join(profile.skills[:5])]
    return queries


class NicheSelector:
    def __init__(self, sessions: async_sessionmaker[AsyncSession], search: Search) -> None:
        self.sessions = sessions
        self.search = search

    async def select(self, request: NicheSelectRequest) -> NicheSelectResponse:
        votes: dict[str, float] = {}
        async with self.sessions() as session:
            repo = NicheRepository(session)
            niches = {n.id: n for n in await repo.niches()}
            if not niches:
                return NicheSelectResponse(choices=[])
            for query in queries_for(request):
                response = await self.search(SearchRequest(query=query, top_k=30))
                card_ids = [hit.evidence.card_id for hit in response.hits]
                niche_of = await repo.niche_of_cards(card_ids)
                for rank, card_id in enumerate(card_ids):
                    if card_id in niche_of:
                        votes[niche_of[card_id]] = votes.get(niche_of[card_id], 0.0) + 1.0 / (
                            rank + 1
                        )
            gaps = await repo.gaps(list(niches), limit=500)
        by_niche: dict[str, list[GapView]] = {}
        for g in gaps:
            by_niche.setdefault(g.niche_id, []).append(g)

        if votes:
            top = max(votes.values())
            scored = {
                nid: v / top
                + TREND_BONUS.get(niches[nid].trend, 0.0)
                + (GAP_BONUS if by_niche.get(nid) else 0.0)
                for nid, v in votes.items()
                if nid in niches
            }
        else:
            # Nothing matched the request: offer the niches with the strongest gaps.
            scored = {
                nid: (by_niche[nid][0].score if by_niche.get(nid) else 0.0)
                + TREND_BONUS.get(n.trend, 0.0)
                for nid, n in niches.items()
            }
        ranked = sorted(scored.items(), key=lambda kv: (-kv[1], kv[0]))[: request.limit]
        return NicheSelectResponse(
            choices=[
                NicheChoice(
                    niche=summary(niches[nid]),
                    gaps=[gap_item(g) for g in by_niche.get(nid, [])],
                    match=round(max(score, 0.0), 4),
                )
                for nid, score in ranked
            ]
        )
