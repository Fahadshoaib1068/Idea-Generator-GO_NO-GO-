"""A fake internet for M5/M4 tests. No test opens a real connection or does DNS."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

import httpx

from services.storage.cache import Cache
from services.tools.config import ToolLayerConfig, load_config
from services.tools.fetcher import ToolLayer

Handler = Callable[[httpx.Request], httpx.Response]


class FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.sleeps: list[float] = []

    def __call__(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.sleeps.append(round(seconds, 3))
        self.now += seconds


class FakeWeb:
    def __init__(self) -> None:
        self.routes: dict[str, Handler | list[Handler]] = {}
        self.requests: list[httpx.Request] = []

    def add(self, url: str, handler: Handler | list[Handler]) -> None:
        self.routes[url] = handler

    def json(self, url: str, payload: Any, status: int = 200, **headers: str) -> None:
        body = json.dumps(payload)
        self.add(
            url,
            lambda _: httpx.Response(
                status, content=body, headers={"content-type": "application/json", **headers}
            ),
        )

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        route = self.routes.get(str(request.url))
        if route is None:
            return httpx.Response(404, text="not found")
        if isinstance(route, list):
            handler = route.pop(0) if len(route) > 1 else route[0]
            return handler(request)
        return route(request)

    def calls(self, url: str) -> int:
        return sum(1 for r in self.requests if str(r.url) == url)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)


async def public_resolver(host: str) -> list[str]:
    return ["93.184.216.34"]


def tool_config(**changes: Any) -> ToolLayerConfig:
    config = load_config()
    data = config.model_dump()
    data.update({"retry_backoff_seconds": 0.5, **changes})
    return ToolLayerConfig.model_validate(data)


def make_layer(
    web: FakeWeb,
    clock: FakeClock | None = None,
    config: ToolLayerConfig | None = None,
    cache: Cache | None = None,
    env: dict[str, str] | None = None,
    resolver: Any = public_resolver,
) -> ToolLayer:
    clock = clock or FakeClock()
    return ToolLayer(
        config or tool_config(),
        cache=cache,
        transport=web.transport,
        resolver=resolver,
        clock=clock,
        sleep=clock.sleep,
        env=env if env is not None else {},
    )
