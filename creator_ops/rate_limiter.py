"""token bucket rate limiter for the 500 req/min Open Cloud ceiling."""

from __future__ import annotations

import asyncio
import time


class TokenBucket:
    """async-safe token bucket. 500 tokens, refills at 500/60 tokens/sec."""

    def __init__(self, capacity: int = 500, refill_rate: float = 500.0 / 60.0):
        self._capacity = capacity
        self._refill_rate = refill_rate
        self._tokens = float(capacity)
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()
        self._total_wait_seconds = 0.0

    async def acquire(self, tokens: int = 1) -> float:
        """acquire tokens. blocks if insufficient. returns wait time in seconds."""
        async with self._lock:
            self._refill()
            if self._tokens >= tokens:
                self._tokens -= tokens
                return 0.0
            deficit = tokens - self._tokens
            wait_time = deficit / self._refill_rate
            self._total_wait_seconds += wait_time

        await asyncio.sleep(wait_time)

        async with self._lock:
            self._refill()
            self._tokens -= tokens
            return wait_time

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self._last_refill
        self._tokens = min(self._capacity, self._tokens + elapsed * self._refill_rate)
        self._last_refill = now

    @property
    def available(self) -> float:
        return self._tokens

    @property
    def total_wait_seconds(self) -> float:
        return self._total_wait_seconds
