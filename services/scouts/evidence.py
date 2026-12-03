"""Orchestrator integration: on-demand scouting as the Validate "deep search".

``ScoutEvidenceRetriever`` implements M3's ``EvidenceRetriever`` interface:

- ``search``: still delegated (M6 knowledge base is a later phase, so the
  orchestrator passes its mock retriever here).
- ``deep_search``: runs the M4 scouts on demand through M5 and returns the
  fresh cards as citable ``EvidenceItem``s (``card_x#c0``). The cards are also
  stored in the snapshot, where M6 ingestion will pick them up.
"""

from __future__ import annotations

import logging
import re

from schemas.api import SearchHit, SearchRequest, SearchResponse
from services.orchestrator.agents import AgentReply, EvidenceRetriever, Usage
from services.scouts.connectors import card_evidence
from services.scouts.runner import ScoutRunner, SourceStatus

logger = logging.getLogger(__name__)

_STOP = {
    "a",
    "an",
    "and",
    "app",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "help",
    "helps",
    "in",
    "into",
    "is",
    "it",
    "its",
    "of",
    "on",
    "or",
    "that",
    "the",
    "their",
    "them",
    "they",
    "this",
    "to",
    "tool",
    "using",
    "with",
    "who",
    "can",
    "so",
    "small",
    "before",
    "clarification",
}


def keywords(text: str, limit: int = 5) -> str:
    """Search APIs want a few keywords, not a paragraph."""
    words = [w for w in re.findall(r"[a-zA-Z][a-zA-Z0-9+-]{2,}", text.lower()) if w not in _STOP]
    seen: dict[str, None] = {}
    for word in words:
        seen.setdefault(word, None)
    return " ".join(list(seen)[:limit])


class ScoutEvidenceRetriever:
    def __init__(
        self,
        search_delegate: EvidenceRetriever,
        runner: ScoutRunner,
        *,
        deep_search_cost_usd: float = 0.06,
        per_source: int = 5,
    ) -> None:
        self._search = search_delegate
        self._runner = runner
        self.estimated_cost_usd = search_delegate.estimated_cost_usd
        # Scouting costs requests and time rather than tokens; the budget treats it
        # as an expensive step so the user approves it when the run is over budget.
        self.deep_search_cost_usd = deep_search_cost_usd
        self._per_source = per_source

    async def search(self, request: SearchRequest) -> AgentReply[SearchResponse]:
        return await self._search.search(request)

    async def deep_search(self, request: SearchRequest) -> AgentReply[SearchResponse]:
        query = keywords(request.query) or request.query[:100]
        report = await self._runner.run(query=query, limit=self._per_source)
        hits = [
            SearchHit(evidence=card_evidence(card), score=1.0 - i * 0.01)
            for i, card in enumerate(report.cards[: request.top_k * 3])
        ]
        if not any(s.status is SourceStatus.OK for s in report.sources):
            # Every source failed: no new evidence. The run goes on and M11 decides
            # with what it has (thin evidence means INSUFFICIENT_EVIDENCE).
            failures = "; ".join(f"{s.source}: {s.error}" for s in report.sources)
            logger.warning("deep search found no source", extra={"failures": failures})
        pages = sum(s.attempts for s in report.sources)
        return AgentReply(SearchResponse(hits=hits), Usage(cost_usd=0.0, model=None, pages=pages))
