"""M1 rate limits: requests that change something (POST, PUT) are limited per
client (the bearer token, else the IP address) per minute. Reads and the live
event stream are not limited, so the UI can follow a run. Over the limit the
gateway answers 429 with ``Retry-After``."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from services.common.errors import error_body

LIMITED_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


class RateLimiter:
    def __init__(self, per_minute: int, clock: Callable[[], float] = time.monotonic) -> None:
        self.per_minute = per_minute
        self.clock = clock
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> tuple[bool, int]:
        now = self.clock()
        window = self._hits.setdefault(key, deque())
        while window and now - window[0] >= 60:
            window.popleft()
        if len(window) >= self.per_minute:
            return False, max(1, int(60 - (now - window[0])) + 1)
        window.append(now)
        return True, 0


def install_rate_limit(app: FastAPI, per_minute: int) -> RateLimiter:
    limiter = RateLimiter(per_minute)

    @app.middleware("http")
    async def rate_limit(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method in LIMITED_METHODS:
            auth = request.headers.get("authorization", "")
            client = request.client.host if request.client else "unknown"
            key = auth[-24:] if auth else f"ip:{client}"
            allowed, retry_after = limiter.allow(key)
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    content=error_body("rate_limited", "Too many requests; slow down."),
                    headers={"Retry-After": str(retry_after)},
                )
        return await call_next(request)

    return limiter
