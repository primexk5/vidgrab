"""Per-IP fixed-window rate limiting backed by Redis."""

from __future__ import annotations

import logging
import time

import redis
from fastapi import Depends, Request

from .config import get_settings
from .errors import APIError
from .storage import JobStore

logger = logging.getLogger(__name__)


def get_client_ip(request: Request, trust_proxy_headers: bool) -> str:
    if trust_proxy_headers:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first
        real_ip = request.headers.get("x-real-ip")
        if real_ip and real_ip.strip():
            return real_ip.strip()
    return request.client.host if request.client else "unknown"


class RateLimiter:
    def __init__(self, store: JobStore, window_seconds: int) -> None:
        self.store = store
        self.window_seconds = window_seconds

    def check(self, bucket: str, ip: str, limit: int) -> None:
        now = time.time()
        window_index = int(now // self.window_seconds)
        key = f"ratelimit:{bucket}:{ip}:{window_index}"
        try:
            pipe = self.store.redis.pipeline()
            pipe.incr(key)
            pipe.expire(key, self.window_seconds + 1)
            count, _ = pipe.execute()
        except redis.RedisError:
            # Never block media info lookups just because the limiter is down.
            logger.warning("Rate limiter unavailable, allowing request", exc_info=True)
            return

        if int(count) > limit:
            retry_after = max(1, self.window_seconds - int(now % self.window_seconds))
            raise APIError(
                "rate_limited",
                f"Too many requests. Please try again in {retry_after} seconds.",
                429,
                headers={"Retry-After": str(retry_after)},
            )


def rate_limit_dependency(bucket: str, limit_setting: str):
    """FastAPI dependency factory: limits a route bucket using a Settings attribute."""

    def dependency(request: Request) -> None:
        settings = get_settings()
        limit = int(getattr(settings, limit_setting))
        ip = get_client_ip(request, settings.trust_proxy_headers)
        limiter: RateLimiter = request.app.state.rate_limiter
        limiter.check(bucket, ip, limit)

    return Depends(dependency)
