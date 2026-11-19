"""Small in-process sliding-window rate limiter.

Sufficient for a single API instance (the MVP deployment). When the API is scaled to
several instances, replace the storage with Redis (e.g. Huawei DCS) — the interface stays.
"""

import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_seconds: float = 60.0) -> bool:
        now = time.monotonic()
        with self._lock:
            q = self._hits[key]
            while q and q[0] <= now - window_seconds:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(now)
            return True

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def client_ip(request: Request) -> str:
    # Behind the bundled Nginx proxy uvicorn runs with --proxy-headers, so request.client is
    # already the real client address. We deliberately do not trust X-Forwarded-For here.
    return request.client.host if request.client else "unknown"


def enforce(request: Request, bucket: str, limit: int) -> None:
    if limit <= 0:
        return
    if not limiter.hit(f"{bucket}:{client_ip(request)}", limit):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail={"code": "rate_limited", "message": "Too many requests. Try again shortly."},
            headers={"Retry-After": "60"},
        )
