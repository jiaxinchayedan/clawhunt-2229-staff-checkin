# -*- coding: utf-8 -*-
"""Per-employee rate limiting (default 5 requests per second).

Two interchangeable backends implement the same ``RateLimiter`` protocol:

* ``InMemoryTokenBucket`` — default, no dependency, correct for one process.
* ``RedisFixedWindow`` — for multi-process deployments; requires ``redis``.

Tests inject a fresh limiter and a frozen clock through the FastAPI dependency
``app.api.deps.get_rate_limiter`` / ``get_now``, so the window is deterministic.
"""
from __future__ import annotations

import threading
import time
from typing import Protocol

from app.core.config import settings


class RateLimiter(Protocol):
    def allow(self, key: str, now_ts: float) -> bool: ...


class InMemoryTokenBucket:
    """Token bucket: `capacity` tokens, refilled at `capacity` per `per_seconds`."""

    def __init__(self, capacity: int, per_seconds: float = 1.0) -> None:
        self.capacity = float(capacity)
        self.rate = float(capacity) / per_seconds
        self._lock = threading.Lock()
        self._state: dict[str, tuple[float, float]] = {}

    def allow(self, key: str, now_ts: float) -> bool:
        with self._lock:
            tokens, last = self._state.get(key, (self.capacity, now_ts))
            tokens = min(self.capacity, tokens + (now_ts - last) * self.rate)
            if tokens < 1.0:
                self._state[key] = (tokens, now_ts)
                return False
            self._state[key] = (tokens - 1.0, now_ts)
            return True


class RedisFixedWindow:
    """Fixed one-second window keyed by employee id. Requires the redis package."""

    def __init__(self, url: str, limit: int) -> None:
        import redis  # local import keeps the default backend dependency-free

        self._client = redis.Redis.from_url(url, decode_responses=True)
        self.limit = limit

    def allow(self, key: str, now_ts: float) -> bool:
        bucket = f"rl:checkin:{key}:{int(now_ts)}"
        count = self._client.incr(bucket)
        if count == 1:
            self._client.expire(bucket, 2)
        return count <= self.limit


_limiter: RateLimiter | None = None


def build_limiter() -> RateLimiter:
    if settings.rate_limit_backend == "redis":
        return RedisFixedWindow(settings.redis_url, settings.rate_limit_per_second)
    return InMemoryTokenBucket(settings.rate_limit_per_second, per_seconds=1.0)


def get_limiter() -> RateLimiter:
    global _limiter
    if _limiter is None:
        _limiter = build_limiter()
    return _limiter


def reset_limiter() -> None:
    """Test hook: drop the process-wide limiter so the next call rebuilds it."""
    global _limiter
    _limiter = None
