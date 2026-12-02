"""Per-domain politeness: a minimum interval between requests to the same host,
plus a host-wide pause when a server answers 429 with Retry-After."""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

Clock = Callable[[], float]
Sleep = Callable[[float], Awaitable[None]]


class DomainRateLimiter:
    def __init__(self, clock: Clock = time.monotonic, sleep: Sleep = asyncio.sleep) -> None:
        self._clock = clock
        self._sleep = sleep
        self._next_allowed: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self.waited_seconds: dict[str, float] = {}

    async def acquire(self, host: str, min_interval: float) -> None:
        """Wait until ``host`` may be called again, then reserve the next slot.
        Requests to one host are serialised; different hosts never wait for each other."""
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            now = self._clock()
            ready_at = self._next_allowed.get(host, now)
            if ready_at > now:
                delay = ready_at - now
                self.waited_seconds[host] = self.waited_seconds.get(host, 0.0) + delay
                await self._sleep(delay)
                now = self._clock()
            self._next_allowed[host] = max(now, ready_at) + min_interval

    def pause_remaining(self, host: str) -> float:
        """Seconds until ``host`` may be called again (0 when it is free now)."""
        return max(0.0, self._next_allowed.get(host, 0.0) - self._clock())

    def back_off(self, host: str, seconds: float) -> None:
        """After 429: nobody calls this host again for ``seconds``."""
        until = self._clock() + seconds
        self._next_allowed[host] = max(self._next_allowed.get(host, 0.0), until)


def parse_retry_after(value: str | None, now: datetime | None = None) -> float | None:
    """Retry-After is either delta-seconds or an HTTP date (RFC 9110 §10.2.3)."""
    if not value:
        return None
    value = value.strip()
    if value.isdigit():
        return float(value)
    try:
        when = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=UTC)
    return max(0.0, (when - (now or datetime.now(UTC))).total_seconds())
