"""Per-IP token bucket rate limiting."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field


@dataclass
class _Bucket:
    tokens: float
    updated: float = field(default_factory=time.monotonic)


class TokenBucketLimiter:
    """Thread-safe, in-process token bucket keyed by client IP.

    Each IP starts with `capacity` tokens; tokens refill continuously at
    `refill_per_second` up to capacity. One token is spent per request.
    A background sweep removes idle buckets once the map grows large.
    """

    def __init__(self, capacity: int, refill_per_second: float) -> None:
        self.capacity = float(capacity)
        self.refill_per_second = float(refill_per_second)
        self._buckets: dict[str, _Bucket] = {}
        self._lock = threading.Lock()

    def consume(self, key: str, *, now: float | None = None, cost: float = 1.0) -> tuple[bool, float]:
        """Attempt to consume tokens. Returns (allowed, remaining_tokens)."""
        current = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._buckets.get(key)
            if bucket is None:
                bucket = _Bucket(tokens=self.capacity, updated=current)
                self._buckets[key] = bucket
            elapsed = max(0.0, current - bucket.updated)
            bucket.tokens = min(self.capacity, bucket.tokens + elapsed * self.refill_per_second)
            bucket.updated = current
            if bucket.tokens >= cost:
                bucket.tokens -= cost
                allowed = True
            else:
                allowed = False
            if len(self._buckets) > 10000:
                self._sweep(current)
            return allowed, max(0.0, bucket.tokens)

    def _sweep(self, now: float) -> None:
        idle_cutoff = now - max(300.0, self.capacity / self.refill_per_second * 2)
        stale = [key for key, bucket in self._buckets.items() if bucket.updated < idle_cutoff]
        for key in stale:
            del self._buckets[key]

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()
