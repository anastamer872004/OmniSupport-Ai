"""Pooled async Redis manager, distributed rate limiter, idempotency locks, and tenant cache."""

import json
import logging
import secrets
import time
from collections import OrderedDict, deque
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar
from uuid import UUID

from redis.asyncio import Redis

from app.observability.metrics import get_metrics

logger = logging.getLogger(__name__)
T = TypeVar("T")

RATE_LIMIT_LUA = """
local current = redis.call('INCR', KEYS[1])
if current == 1 then
    redis.call('PEXPIRE', KEYS[1], ARGV[1])
end
local ttl = redis.call('PTTL', KEYS[1])
return {current, ttl}
"""

UNLOCK_LUA = """
if redis.call('GET', KEYS[1]) == ARGV[1] then
    return redis.call('DEL', KEYS[1])
end
return 0
"""


@dataclass(frozen=True)
class RateLimitDecision:
    """Result of evaluating a client against a rate limit window."""

    allowed: bool
    limit: int
    remaining: int
    retry_after_seconds: int
    backend: str


class RedisManager:
    """Manages a single pooled async Redis connection with graceful degradation."""

    def __init__(self, redis_url: str, socket_timeout_seconds: float = 1.5) -> None:
        self._redis_url = redis_url.strip()
        self._socket_timeout = socket_timeout_seconds
        self._client: Redis | None = (
            Redis.from_url(
                self._redis_url,
                encoding="utf-8",
                decode_responses=True,
                socket_connect_timeout=socket_timeout_seconds,
                socket_timeout=socket_timeout_seconds,
                retry_on_timeout=False,
            )
            if self._redis_url
            else None
        )
        self._healthy = False

    @property
    def client(self) -> Redis | None:
        """Expose underlying async Redis client for diagnostics or testing."""
        return self._client

    @property
    def is_healthy(self) -> bool:
        """Return last known Redis availability state."""
        return self._healthy

    async def ping(self) -> bool:
        """Check Redis liveness and update Prometheus gauge."""
        if self._client is None:
            self._healthy = False
            get_metrics().set_redis_healthy(False)
            return False
        try:
            pong = await self._client.ping()
            self._healthy = bool(pong)
        except Exception as exc:
            logger.debug("Redis ping failed: %s", exc)
            self._healthy = False
        get_metrics().set_redis_healthy(self._healthy)
        return self._healthy

    async def increment_window(self, key: str, window_seconds: int) -> tuple[int, int] | None:
        """Atomically increment a fixed-window counter and return (count, ttl_ms)."""
        if self._client is None:
            return None
        try:
            result = await self._client.eval(  # type: ignore[misc]
                RATE_LIMIT_LUA, 1, key, str(int(window_seconds * 1000))
            )
            self._healthy = True
            get_metrics().set_redis_healthy(True)
            return int(result[0]), max(0, int(result[1]))
        except Exception as exc:
            logger.debug("Redis rate-limit eval unavailable (%s); using local fallback.", exc)
            self._healthy = False
            get_metrics().set_redis_healthy(False)
            return None

    async def get_json(self, key: str) -> Any | None:
        """Fetch JSON payload from Redis, returning None on miss or outage."""
        if self._client is None:
            return None
        try:
            raw = await self._client.get(key)
            return json.loads(raw) if raw is not None else None
        except Exception as exc:
            logger.debug("Redis cache get skipped (%s)", exc)
            return None

    async def set_json(self, key: str, payload: Any, ttl_seconds: int = 60) -> bool:
        """Persist JSON payload in Redis with explicit TTL."""
        if self._client is None:
            return False
        try:
            encoded = json.dumps(payload, default=str, ensure_ascii=False)
            await self._client.set(key, encoded, ex=max(1, ttl_seconds))
            return True
        except Exception as exc:
            logger.debug("Redis cache set skipped (%s)", exc)
            return False

    async def delete(self, *keys: str) -> None:
        """Delete one or more cache keys without failing on Redis unavailability."""
        if self._client is None or not keys:
            return
        try:
            await self._client.delete(*keys)
        except Exception as exc:
            logger.debug("Redis cache delete skipped (%s)", exc)

    async def acquire_lock(self, key: str, ttl_ms: int = 30_000) -> str | None:
        """Acquire a short-lived distributed lock; returns lock token or None if busy/offline."""
        if self._client is None:
            return None
        token = secrets.token_hex(12)
        try:
            acquired = await self._client.set(key, token, nx=True, px=max(1000, ttl_ms))
            return token if acquired else None
        except Exception as exc:
            logger.debug("Redis lock acquire skipped (%s)", exc)
            return None

    async def release_lock(self, key: str, token: str | None) -> None:
        """Safely release distributed lock only when caller still owns the token."""
        if self._client is None or not token:
            return
        try:
            await self._client.eval(UNLOCK_LUA, 1, key, token)  # type: ignore[misc]
        except Exception as exc:
            logger.debug("Redis lock release skipped (%s)", exc)

    async def close(self) -> None:
        """Close pooled Redis connections cleanly on shutdown."""
        if self._client is not None:
            await self._client.aclose()
            self._client = None
        self._healthy = False


class DistributedRateLimiter:
    """Redis-backed rate limiter with LRU-bounded in-memory fallback."""

    def __init__(
        self,
        max_requests: int = 180,
        window_seconds: int = 60,
        redis_manager: RedisManager | None = None,
        max_memory_keys: int = 10_000,
    ) -> None:
        self._max_requests = max(1, max_requests)
        self._window_seconds = max(1, window_seconds)
        self._redis = redis_manager
        self._max_memory_keys = max(64, max_memory_keys)
        self._buckets: OrderedDict[str, deque[float]] = OrderedDict()

    async def check(self, client_key: str, scope: str = "api") -> RateLimitDecision:
        """Evaluate rate limit using Redis when available, else bounded local sliding window."""
        if self._redis is not None and self._redis.client is not None:
            redis_key = f"omniclinic:rl:{scope}:{client_key}"
            redis_res = await self._redis.increment_window(redis_key, self._window_seconds)
            if redis_res is not None:
                count, ttl_ms = redis_res
                allowed = count <= self._max_requests
                remaining = max(0, self._max_requests - count)
                retry_after = max(1, (ttl_ms + 999) // 1000) if not allowed else 0
                if not allowed:
                    get_metrics().record_rate_limit_rejection("redis")
                return RateLimitDecision(
                    allowed=allowed,
                    limit=self._max_requests,
                    remaining=remaining,
                    retry_after_seconds=retry_after,
                    backend="redis",
                )

        return self._check_memory(f"{scope}:{client_key}")

    def _check_memory(self, composite_key: str) -> RateLimitDecision:
        now = time.monotonic()
        cutoff = now - self._window_seconds
        if composite_key in self._buckets:
            self._buckets.move_to_end(composite_key)
            bucket = self._buckets[composite_key]
        else:
            if len(self._buckets) >= self._max_memory_keys:
                self._buckets.popitem(last=False)
            bucket = deque()
            self._buckets[composite_key] = bucket

        while bucket and bucket[0] < cutoff:
            bucket.popleft()

        if len(bucket) >= self._max_requests:
            retry_after = max(1, int(self._window_seconds - (now - bucket[0])) + 1)
            get_metrics().record_rate_limit_rejection("memory")
            return RateLimitDecision(
                allowed=False,
                limit=self._max_requests,
                remaining=0,
                retry_after_seconds=retry_after,
                backend="memory",
            )

        bucket.append(now)
        return RateLimitDecision(
            allowed=True,
            limit=self._max_requests,
            remaining=max(0, self._max_requests - len(bucket)),
            retry_after_seconds=0,
            backend="memory",
        )


class TenantCacheService:
    """Explicitly invalidated read-through cache for low-volatility tenant metadata."""

    def __init__(self, redis_manager: RedisManager | None, default_ttl_seconds: int = 60) -> None:
        self._redis = redis_manager
        self._ttl = default_ttl_seconds

    @staticmethod
    def build_key(tenant_id: UUID, namespace: str) -> str:
        """Build deterministic tenant-isolated cache key."""
        return f"omniclinic:cache:{tenant_id}:{namespace}"

    async def get_or_load(
        self,
        tenant_id: UUID,
        namespace: str,
        loader: Callable[[], Awaitable[T]],
        *,
        ttl_seconds: int | None = None,
    ) -> T:
        """Return cached JSON value or invoke loader and populate cache."""
        key = self.build_key(tenant_id, namespace)
        if self._redis is not None:
            cached = await self._redis.get_json(key)
            if cached is not None:
                return cached  # type: ignore[no-any-return]
        value = await loader()
        if self._redis is not None and value is not None:
            await self._redis.set_json(key, value, ttl_seconds=ttl_seconds or self._ttl)
        return value

    async def invalidate(self, tenant_id: UUID, *namespaces: str) -> None:
        """Explicitly invalidate one or more tenant-scoped cache namespaces."""
        if self._redis is None or not namespaces:
            return
        keys = [self.build_key(tenant_id, ns) for ns in namespaces]
        await self._redis.delete(*keys)
