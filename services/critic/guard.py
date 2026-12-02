"""M12 Critic and Guardrails: stops unsupported claims and manipulation.

- **Claim check** (``check``): a claim is supported only if
  1. it cites at least one evidence id,
  2. every cited id is real: given in the request, or found in the knowledge
     base (M6 ``GET /cards/{id}``),
  3. its content words appear in what it cites (word overlap > 0), so an id
     cannot be attached to an unrelated sentence, and
  4. neither the claim nor its evidence carries instruction-like text.
- **Injection defence**: claims and evidence pass through the M5 sanitiser's
  detector. Fetched text is data: anything instruction-like makes the claim
  unsupported and sets ``injection_detected``.
- **Input rail** (``input_rail``): the student's own text (idea, niche wish,
  answers) is checked before any agent sees it. It blocks prompt-injection
  attempts and pasted secrets.
- **Approval above budget** (``requires_approval``): the policy M3 applies before
  every step. A step whose estimate would pass the run's budget waits for the
  student's approval.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from schemas.api import CheckRequest, CheckResponse, ClaimCheck
from services.kb.keyword import tokenize
from services.tools.sanitizer import sanitize_text

Lookup = Callable[[str], Awaitable[str | None]]  # card id -> text, or None if unknown

_SECRET = re.compile(
    r"(sk-[A-Za-z0-9]{20,}|gsk_[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|password\s*[:=]\s*\S+)",
    re.IGNORECASE,
)
_SMALL = frozenset(["idea", "tool", "app", "product", "evidence", "user", "users"])


def injected(text: str) -> bool:
    return sanitize_text(text, html=False).injections_removed > 0


def _words(text: str) -> set[str]:
    return {w for w in tokenize(text) if w not in _SMALL and not w.isdigit()}


@dataclass
class Critic:
    lookup: Lookup | None = None

    async def _evidence_text(self, evidence_id: str, given: dict[str, str]) -> str | None:
        if evidence_id in given:
            return given[evidence_id]
        if self.lookup is None:
            return None
        return await self.lookup(evidence_id.split("#", 1)[0])

    async def check(self, request: CheckRequest) -> CheckResponse:
        given = {item.evidence_id: item.quote for item in request.evidence}
        results: list[ClaimCheck] = []
        any_injection = False
        cache: dict[str, str | None] = {}
        for claim in request.claims:
            if injected(claim.text):
                any_injection = True
                results.append(
                    ClaimCheck(
                        claim_id=claim.claim_id,
                        supported=False,
                        reason="Claim contains instruction-like text.",
                    )
                )
                continue
            if not claim.evidence_ids:
                results.append(
                    ClaimCheck(
                        claim_id=claim.claim_id, supported=False, reason="Claim cites no evidence."
                    )
                )
                continue
            texts: list[str] = []
            unknown: list[str] = []
            for evidence_id in claim.evidence_ids:
                if evidence_id not in cache:
                    cache[evidence_id] = await self._evidence_text(evidence_id, given)
                text = cache[evidence_id]
                if text is None:
                    unknown.append(evidence_id)
                else:
                    texts.append(text)
            if unknown:
                results.append(
                    ClaimCheck(
                        claim_id=claim.claim_id,
                        supported=False,
                        reason=f"Cites unknown evidence: {', '.join(unknown)}.",
                    )
                )
                continue
            if any(injected(t) for t in texts):
                any_injection = True
                results.append(
                    ClaimCheck(
                        claim_id=claim.claim_id,
                        supported=False,
                        reason="Cited evidence contains instruction-like text.",
                    )
                )
                continue
            overlap = _words(claim.text) & _words(" ".join(texts))
            if not overlap:
                results.append(
                    ClaimCheck(
                        claim_id=claim.claim_id,
                        supported=False,
                        reason="Nothing in the claim appears in its evidence.",
                    )
                )
                continue
            results.append(
                ClaimCheck(
                    claim_id=claim.claim_id,
                    supported=True,
                    reason=f"Backed by {len(texts)} evidence item(s); shared terms: "
                    + ", ".join(sorted(overlap)[:5]),
                )
            )
        return CheckResponse(results=results, injection_detected=any_injection)


@dataclass(frozen=True)
class RailResult:
    allowed: bool
    reasons: list[str]


def input_rail(text: str) -> RailResult:
    """The student's own input, before any agent sees it."""
    reasons = []
    if injected(text):
        reasons.append("The text contains instructions aimed at the AI (prompt injection).")
    if _SECRET.search(text):
        reasons.append("The text looks like it contains a password or API key; remove it.")
    return RailResult(allowed=not reasons, reasons=reasons)


def requires_approval(spent_usd: float, estimated_usd: float, limit_usd: float) -> bool:
    """Above budget means stop and ask (Guide Section 7, Budgets)."""
    return spent_usd + estimated_usd > limit_usd + 1e-12
