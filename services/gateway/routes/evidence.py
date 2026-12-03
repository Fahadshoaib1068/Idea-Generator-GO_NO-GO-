"""Evidence links for the verdict card: a cited ``card_x#cN`` → the card's public
name, source and URL (from M6). The browser never calls M6 directly."""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import APIRouter, Depends, Path, Request

from schemas.common import CARD_ID_PATTERN
from services.common.errors import NotFoundError, ServiceError
from services.gateway.dependencies import current_user_id

router = APIRouter(tags=["evidence"])


class EvidenceUnavailableError(ServiceError):
    status_code = 503
    code = "unavailable"


@router.get("/cards/{card_id}")
async def get_card(
    request: Request,
    card_id: str = Path(pattern=CARD_ID_PATTERN),
    _: str = Depends(current_user_id),
) -> dict[str, Any]:
    settings = request.app.state.settings
    if not settings.kb_enabled:
        raise NotFoundError("The knowledge base is not enabled")
    try:
        async with httpx.AsyncClient(base_url=settings.kb_url, timeout=10.0) as client:
            response = await client.get(f"/cards/{card_id}")
    except httpx.HTTPError as exc:
        raise EvidenceUnavailableError("The knowledge base is unreachable") from exc
    if response.status_code == 404:
        raise NotFoundError("Card not found")
    if response.status_code != 200:
        raise EvidenceUnavailableError("The knowledge base answered an error")
    body = response.json()
    card = body["card"]
    return {
        "card_id": card["id"],
        "name": card["name"],
        "summary": card["summary"],
        "source": card["source"],
        "url": card["url"],
        "platforms": body.get("platforms", []),
    }
