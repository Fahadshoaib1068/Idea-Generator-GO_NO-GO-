"""M12 Critic and Guardrails.

- ``POST /check``: claims with evidence ids → supported or not, per claim, with
  the reason, plus ``injection_detected``.
- ``POST /rail``: the input rail for the student's own text.

Unknown evidence ids are looked up in M6 (``KB_URL``, ``GET /cards/{id}``).

Run locally: ``uvicorn services.critic.main:app --port 8012``
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import httpx
from fastapi import APIRouter, FastAPI
from pydantic import Field

from schemas.api import CheckRequest, CheckResponse, ErrorResponse
from schemas.common import ContractModel
from services.common.app import create_app
from services.common.config import ServiceSettings
from services.critic.guard import Critic, Lookup, input_rail


class Settings(ServiceSettings):
    service_name: str = "critic"
    kb_url: str | None = "http://kb:8000"


class RailRequest(ContractModel):
    text: str = Field(max_length=10_000)


class RailResponse(ContractModel):
    allowed: bool
    reasons: list[str] = Field(default_factory=list)


def kb_lookup(kb_url: str, transport: httpx.AsyncBaseTransport | None = None) -> Lookup:
    client = httpx.AsyncClient(base_url=kb_url.rstrip("/"), timeout=10.0, transport=transport)

    async def lookup(card_id: str) -> str | None:
        try:
            response = await client.get(f"/cards/{card_id}")
        except httpx.HTTPError:
            return None
        if response.status_code != 200:
            return None
        card = response.json()["card"]
        return f"{card['name']}. {card['summary']} {card.get('text', '')}"

    return lookup


def create_critic_app(settings: Settings | None = None, lookup: Lookup | None = None) -> FastAPI:
    settings = settings or Settings()
    critic = Critic(lookup or (kb_lookup(settings.kb_url) if settings.kb_url else None))
    counts: Counter[str] = Counter()
    app = create_app(settings, title="Critic and Guardrails (M12)")

    def metrics() -> str:
        lines = [
            "# HELP critic_claims_total Claims checked by result.",
            "# TYPE critic_claims_total counter",
        ]
        for key in ("supported", "unsupported", "injection_blocked", "rail_blocked"):
            lines.append(f'critic_claims_total{{service="critic",result="{key}"}} {counts[key]}')
        return "\n".join(lines) + "\n"

    app.state.metrics_extensions.append(metrics)
    router = APIRouter(tags=["internal"])
    errors: dict[int | str, dict[str, Any]] = {422: {"model": ErrorResponse}}

    @router.post("/check", response_model=CheckResponse, responses=errors)
    async def check(body: CheckRequest) -> CheckResponse:
        result = await critic.check(body)
        for r in result.results:
            counts["supported" if r.supported else "unsupported"] += 1
        counts["injection_blocked"] += int(result.injection_detected)
        return result

    @router.post("/rail", response_model=RailResponse, responses=errors)
    async def rail(body: RailRequest) -> RailResponse:
        outcome = input_rail(body.text)
        counts["rail_blocked"] += int(not outcome.allowed)
        return RailResponse(allowed=outcome.allowed, reasons=outcome.reasons)

    app.include_router(router)
    return app


app = create_critic_app()
