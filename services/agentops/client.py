"""How runs reach M13: an HTTP sink (``AGENTOPS_URL``) or a local trace directory."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable

import httpx

from schemas.trace import TraceRecord
from services.agentops.store import TraceStore

TraceSink = Callable[[list[TraceRecord]], Awaitable[None]]


def http_trace_sink(base_url: str, transport: httpx.AsyncBaseTransport | None = None) -> TraceSink:
    client = httpx.AsyncClient(base_url=base_url.rstrip("/"), timeout=10.0, transport=transport)

    async def send(records: list[TraceRecord]) -> None:
        body = [r.model_dump(mode="json", by_alias=True) for r in records]
        response = await client.post("/trace", json=body)
        response.raise_for_status()

    return send


def file_trace_sink(directory: str) -> TraceSink:
    store = TraceStore(directory)

    async def write(records: list[TraceRecord]) -> None:
        await asyncio.to_thread(store.append, records)

    return write
