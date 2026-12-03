"""Which retrieved evidence counts (shared by M3 and M9).

M6 always returns its top_k hits, even for an idea nobody writes about, so the
evidence gate and the demand score must not count every hit. M6 ranks with a
cross-encoder whose score is a logit: on the real knowledge base, hits that
answer the idea mostly score above -7, and unrelated ones fall below it (measured
on the labelled ideas, see docs/verdict-tuning.md).
Scores from other retrievers (mocks, on-demand scouting) are between 0 and 1, so
they always count.
"""

from __future__ import annotations

from schemas.api import SearchHit, SearchResponse

RELEVANCE_FLOOR = -7.0  # below this a hit is not evidence for the idea
STRONG_MATCH = 1.0  # above this a product answers the same need (a close competitor)


def relevant_hits(response: SearchResponse) -> list[SearchHit]:
    return [hit for hit in response.hits if hit.score > RELEVANCE_FLOOR]
