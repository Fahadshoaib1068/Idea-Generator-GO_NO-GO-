"""M9 Validation agents: four scorers, each with its own rubric(s), tools and output.

| Scorer | Dimensions | Tools | Profile |
|---|---|---|---|
| demand_pain_scorer | demand_pain | evidence features (sources, platforms, complaints) | no |
| competition_differentiation_scorer | competition, differentiation | M6 product search | no |
| feasibility_scorer | feasibility, learning | effort estimate, skill match | yes |
| risk_scorer | risk | regulated-domain, personal-data and platform terms | no |

For each dimension: compute the features in code, then ask M10 for the model's
judgment under the rubric. The model sees the features and must cite evidence
ids. If M10 cannot score (both models down or invalid), the rubric rules score
from the features instead and say so (``paths``). No evidence means abstain.
M3 runs the four scorers in parallel.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

import httpx

from schemas.api import (
    ScoreRequest,
    ScoreResult,
    ScorerRunRequest,
    ScorerRunResponse,
    SearchFilters,
    SearchRequest,
    SearchResponse,
)
from schemas.cards import EvidenceItem
from schemas.common import Dimension
from schemas.scoring import DimensionScore
from services.validators import features as feat
from services.validators.rubrics import Rubric, load_rubrics
from services.validators.rules import RULES_MODEL, rule_confidence, rule_score

logger = logging.getLogger(__name__)

Search = Callable[[SearchRequest], Awaitable[SearchResponse]]
ScoreFn = Callable[[ScoreRequest], Awaitable[ScoreResult]]


class ModelUnavailableError(Exception):
    pass


@dataclass(frozen=True)
class ScorerSpec:
    name: str
    dimensions: tuple[Dimension, ...]
    uses_profile: bool


SCORERS: dict[str, ScorerSpec] = {
    spec.name: spec
    for spec in (
        ScorerSpec("demand_pain_scorer", (Dimension.DEMAND_PAIN,), False),
        ScorerSpec(
            "competition_differentiation_scorer",
            (Dimension.COMPETITION, Dimension.DIFFERENTIATION),
            False,
        ),
        ScorerSpec("feasibility_scorer", (Dimension.FEASIBILITY, Dimension.LEARNING), True),
        ScorerSpec("risk_scorer", (Dimension.RISK,), False),
    )
}


def http_score(base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> ScoreFn:
    client = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=120.0, transport=transport)

    async def score(request: ScoreRequest) -> ScoreResult:
        try:
            response = await client.post("/score", json=request.model_dump(mode="json"))
        except httpx.HTTPError as exc:
            raise ModelUnavailableError(f"M10 unreachable: {type(exc).__name__}") from exc
        if response.status_code != 200:
            raise ModelUnavailableError(f"M10 answered {response.status_code}")
        return ScoreResult.model_validate_json(response.content)

    return score


def _unique(items: list[EvidenceItem]) -> list[EvidenceItem]:
    seen: dict[str, EvidenceItem] = {}
    for item in items:
        seen.setdefault(item.evidence_id, item)
    return list(seen.values())


class Validator:
    def __init__(
        self,
        search: Search,
        score: ScoreFn | None,
        rubrics: dict[Dimension, Rubric] | None = None,
    ) -> None:
        self.search = search
        self.score_fn = score
        self.rubrics = rubrics or load_rubrics()

    async def _products(self, idea_text: str) -> SearchResponse:
        return await self.search(
            SearchRequest(
                query=idea_text[:900],
                top_k=8,
                filters=SearchFilters(sources=list(feat.PRODUCT_SOURCES)),
            )
        )

    def _rules(
        self, dimension: Dimension, evidence: list[EvidenceItem], features: feat.Features
    ) -> DimensionScore:
        value, reason = rule_score(dimension, features)
        return DimensionScore(
            dimension=dimension,
            score=value,
            confidence=rule_confidence(features),
            evidence_ids=[e.evidence_id for e in evidence[:3]],
            features=features,
            reason=reason,
            rubric_version=self.rubrics[dimension].ref,
            model=RULES_MODEL,
        )

    async def run(self, name: str, request: ScorerRunRequest) -> ScorerRunResponse:
        spec = SCORERS[name]
        products = SearchResponse(hits=[])
        if Dimension.COMPETITION in spec.dimensions:
            products = await self._products(request.idea_text)
        scores: list[DimensionScore] = []
        paths: dict[str, str] = {}
        tokens_in = tokens_out = 0
        for dimension in spec.dimensions:
            features: feat.Features = {
                **request.features,
                **feat.for_dimension(
                    dimension, request.idea_text, request.profile, request.evidence, products
                ),
            }
            evidence = [h.evidence for h in request.evidence.hits]
            if dimension in (Dimension.COMPETITION, Dimension.DIFFERENTIATION):
                evidence = _unique([h.evidence for h in products.hits] + evidence)
            rubric = self.rubrics[dimension]
            if not evidence:
                scores.append(
                    DimensionScore(
                        dimension=dimension,
                        score=0,
                        confidence=0,
                        reason="No evidence was retrieved, so the scorer abstains.",
                        rubric_version=rubric.ref,
                        model="none",
                        abstained=True,
                        features=features,
                    )
                )
                paths[dimension.value] = "abstain"
                continue
            if self.score_fn is not None:
                try:
                    result = await self.score_fn(
                        ScoreRequest(
                            rubric_version=rubric.ref,
                            dimension=dimension,
                            idea_text=request.idea_text,
                            profile=request.profile,
                            evidence=evidence[:8],
                            features=features,
                        )
                    )
                    # Code-computed keys (effort, blockers, duplicates) are kept as computed.
                    merged = {**result.score.features, **features}
                    scores.append(result.score.model_copy(update={"features": merged}))
                    paths[dimension.value] = result.path
                    tokens_in += result.tokens_in
                    tokens_out += result.tokens_out
                    continue
                except ModelUnavailableError as exc:
                    logger.warning(
                        "M10 unavailable, scoring by rules",
                        extra={"dimension": dimension.value, "error": str(exc)},
                    )
            scores.append(self._rules(dimension, evidence, features))
            paths[dimension.value] = "rules"
        return ScorerRunResponse(
            scores=scores, paths=paths, tokens_in=tokens_in, tokens_out=tokens_out
        )
