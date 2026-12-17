"""Small in-process sliding-window rate limiter.

Suitable for a single API process. For multi-instance deployments put a shared limiter
(e.g. Redis or the reverse proxy) in front; see SECURITY_NOTES.md.
"""
from __future__ import annotations

import math
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from app.core.config import settings


class SlidingWindowLimiter:
    def __init__(self) -> None:
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, window_seconds: int = 60) -> bool:
        now = time.monotonic()
        with self._lock:
            bucket = self._hits[key]
            while bucket and bucket[0] <= now - window_seconds:
                bucket.popleft()
            if len(bucket) >= limit:
                return False
            bucket.append(now)
            return True

    def retry_after(self, key: str, window_seconds: int = 60) -> int:
        """Seconds until the oldest request in the window expires (at least 1)."""
        with self._lock:
            bucket = self._hits.get(key)
            if not bucket:
                return 1
            return max(1, math.ceil(window_seconds - (time.monotonic() - bucket[0])))

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


limiter = SlidingWindowLimiter()


def client_ip(request: Request) -> str:
    """Client address as resolved by the ASGI server.

    X-Forwarded-For is not parsed here: a client can put anything in it. Uvicorn applies it only
    for trusted proxies (--proxy-headers / --forwarded-allow-ips), and the bundled nginx overwrites
    the header with the real peer address, so request.client is the address to trust.
    """
    return request.client.host if request.client else "unknown"


def enforce(request: Request, scope: str, limit: int, identity: str | None = None) -> None:
    if not settings.rate_limit_enabled:
        return
    key = f"{scope}:{identity or client_ip(request)}"
    if not limiter.hit(key, limit):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many requests. Please wait a minute and try again.",
            headers={"Retry-After": str(limiter.retry_after(key))},
        )
