"""M10 scoring: the fine-tuned model first, the hosted model as fallback.

For each request (Guide Section 6.2):

1. No evidence means the score **abstains** (confidence 0); no model is called.
2. Ask the fine-tuned model (``llama.cpp`` / any OpenAI-compatible server inside
   the cluster). Its answer must parse as ``ModelScore`` **and** cite only
   evidence ids from the request. If not, retry once with a correction.
3. Still invalid or unreachable: ask the hosted model (Groq through M5), with
   the same checks, and record the fallback.
4. Everything failed: raise ``ScoringError``; M9 then scores with its rules.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from dataclasses import dataclass

import httpx
from pydantic import BaseModel, ValidationError

from schemas.api import ScoreRequest
from schemas.scoring import DimensionScore
from services.llm.client import LLMClient, LLMError
from services.scorer.prompting import ModelScore, system_prompt, user_prompt
from services.validators.rubrics import Rubric

logger = logging.getLogger(__name__)

FIX_NOTE = (
    "\n\nYour previous answer was invalid ({problem}). Reply with JSON only and cite only "
    "evidence ids shown above."
)


class ScoringError(Exception):
    pass


class LocalModelClient:
    """An OpenAI-compatible chat endpoint inside the cluster (llama.cpp ``llama-server``).

    Internal traffic, not the internet, so it does not go through M5.
    """

    def __init__(
        self,
        base_url: str,
        label: str,
        *,
        timeout: float = 60.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"), timeout=timeout, transport=transport
        )
        self._label = label

    @property
    def model(self) -> str:
        return self._label

    async def generate(
        self, system: str, prompt: str, schema: type[BaseModel]
    ) -> tuple[str, int, int, bool]:
        body = {
            "model": self._label,
            "temperature": 0.0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        try:
            response = await self._client.post("/chat/completions", json=body)
        except httpx.HTTPError as exc:
            raise LLMError(f"{self._label}: unreachable ({type(exc).__name__})") from exc
        if response.status_code != 200:
            raise LLMError(f"{self._label}: http_{response.status_code}")
        try:
            data = response.json()
            text = data["choices"][0]["message"]["content"]
            usage = data.get("usage", {})
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LLMError(f"{self._label}: unexpected response shape") from exc
        return (
            str(text),
            int(usage.get("prompt_tokens", 0)),
            int(usage.get("completion_tokens", 0)),
            False,
        )


@dataclass(frozen=True)
class ScoreOutcome:
    score: DimensionScore
    path: str  # "abstain" | "primary" | "fallback"
    attempts: int
    latency_ms: float
    tokens_in: int = 0
    tokens_out: int = 0
    fallback_reason: str | None = None


def _check(text: str, allowed: set[str]) -> tuple[ModelScore | None, str]:
    try:
        parsed = ModelScore.model_validate_json(text)
    except ValidationError:
        return None, "not valid JSON for the schema"
    cited = [e for e in dict.fromkeys(parsed.evidence_ids) if e in allowed]
    if not cited:
        return None, "no valid evidence id cited"
    return parsed.model_copy(update={"evidence_ids": cited}), ""


class ScoringModel:
    def __init__(self, primary: LLMClient | None, fallback: LLMClient | None) -> None:
        self.primary = primary
        self.fallback = fallback
        self.counts: Counter[str] = Counter()

    async def _try(
        self, llm: LLMClient, system: str, prompt: str, allowed: set[str]
    ) -> tuple[ModelScore | None, int, int, int, str]:
        tokens_in = tokens_out = 0
        problem = ""
        for attempt in (1, 2):
            text_prompt = prompt if attempt == 1 else prompt + FIX_NOTE.format(problem=problem)
            try:
                text, t_in, t_out, _ = await llm.generate(system, text_prompt, ModelScore)
            except LLMError as exc:
                return None, attempt, tokens_in, tokens_out, str(exc)
            tokens_in += t_in
            tokens_out += t_out
            parsed, problem = _check(text, allowed)
            if parsed is not None:
                return parsed, attempt, tokens_in, tokens_out, ""
            logger.warning("scorer output invalid", extra={"model": llm.model, "problem": problem})
        return None, 2, tokens_in, tokens_out, problem

    async def score(self, request: ScoreRequest, rubric: Rubric) -> ScoreOutcome:
        started = time.perf_counter()
        if not request.evidence:
            self.counts["abstain"] += 1
            return ScoreOutcome(
                DimensionScore(
                    dimension=request.dimension,
                    score=0,
                    confidence=0,
                    reason="No evidence was retrieved, so the scorer abstains.",
                    rubric_version=rubric.ref,
                    model="none",
                    abstained=True,
                    features=dict(request.features),
                ),
                "abstain",
                0,
                0.0,
            )
        allowed = {e.evidence_id for e in request.evidence}
        system = system_prompt(rubric)
        prompt = user_prompt(request.idea_text, request.profile, request.evidence, request.features)
        attempts = 0
        reason: str | None = None
        for path, llm in (("primary", self.primary), ("fallback", self.fallback)):
            if llm is None:
                reason = reason or f"no {path} model configured"
                continue
            parsed, tries, t_in, t_out, problem = await self._try(llm, system, prompt, allowed)
            attempts += tries
            if parsed is None:
                reason = f"{llm.model}: {problem}"
                continue
            self.counts[path] += 1
            if path == "fallback":
                logger.warning("scorer used the hosted fallback", extra={"reason": reason})
            return ScoreOutcome(
                DimensionScore(
                    dimension=request.dimension,
                    score=round(parsed.score, 2),
                    confidence=round(parsed.confidence, 2),
                    evidence_ids=parsed.evidence_ids,
                    features=dict(request.features),
                    reason=parsed.reason,
                    rubric_version=rubric.ref,
                    model=llm.model,
                ),
                path,
                attempts,
                round((time.perf_counter() - started) * 1000, 1),
                t_in,
                t_out,
                reason if path == "fallback" else None,
            )
        self.counts["failed"] += 1
        raise ScoringError(reason or "no model available")

    def render_metrics(self, service: str) -> str:
        lines = [
            "# HELP scorer_requests_total M10 scores by path (primary, fallback, abstain, failed).",
            "# TYPE scorer_requests_total counter",
        ]
        for path in ("primary", "fallback", "abstain", "failed"):
            lines.append(
                f'scorer_requests_total{{service="{service}",path="{path}"}} {self.counts[path]}'
            )
        return "\n".join(lines) + "\n"
