"""In-memory token bucket for write endpoints (prototype; one process, not shared).

``RATE_LIMIT_PER_MINUTE`` (default 120) is both the bucket capacity (burst) and the refill
per minute, per API key (or per client address when auth is disabled). Exceeding it returns
HTTP 429 with ``Retry-After``. A multi-instance deployment would need a shared store
(Redis) or a gateway limit instead.
"""

from __future__ import annotations

import math
import os
import threading
import time
from typing import Dict, Tuple

from fastapi import HTTPException

_lock = threading.Lock()
_buckets: Dict[str, Tuple[float, float]] = {}  # key -> (tokens, last_refill_monotonic)


def limit_per_minute() -> int:
    return max(1, int(os.environ.get("RATE_LIMIT_PER_MINUTE", "120")))


def reset() -> None:
    with _lock:
        _buckets.clear()


def enforce_rate_limit(key: str) -> None:
    capacity = float(limit_per_minute())
    rate = capacity / 60.0
    now = time.monotonic()
    with _lock:
        tokens, last = _buckets.get(key, (capacity, now))
        tokens = min(capacity, tokens + (now - last) * rate)
        if tokens < 1.0:
            _buckets[key] = (tokens, now)
            retry = max(1, math.ceil((1.0 - tokens) / rate))
            raise HTTPException(
                status_code=429, detail="Rate limit exceeded", headers={"Retry-After": str(retry)}
            )
        _buckets[key] = (tokens - 1.0, now)
