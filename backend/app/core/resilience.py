"""Reliability primitives: retries with jitter, circuit breaker, SSRF guard, supervisor."""

import asyncio
import contextlib
import ipaddress
import logging
import random
import socket
import time
from collections.abc import Awaitable, Callable
from enum import StrEnum
from typing import TypeVar
from urllib.parse import urlparse

from app.core.exceptions import OmniSupportError
from app.observability.metrics import get_metrics

logger = logging.getLogger(__name__)
T = TypeVar("T")

METADATA_HOSTS = frozenset(
    {
        "169.254.169.254",
        "169.254.170.2",
        "metadata.google.internal",
        "metadata.goog",
        "fd00:ec2::254",
    }
)


class CircuitBreakerState(StrEnum):
    """Finite state machine states for upstream dependency circuit breaking."""

    CLOSED = "closed"
    HALF_OPEN = "half_open"
    OPEN = "open"


class CircuitBreakerOpenError(OmniSupportError):
    """Raised when a circuit breaker short-circuits requests to a failing upstream."""

    def __init__(self, breaker_name: str) -> None:
        super().__init__(
            message=f"Circuit breaker '{breaker_name}' is open; fast-failing upstream call.",
            error_code="circuit_breaker_open",
        )


class CircuitBreaker:
    """Async-safe circuit breaker protecting external APIs from cascading failures."""

    def __init__(
        self,
        name: str,
        failure_threshold: int = 5,
        recovery_timeout_seconds: float = 30.0,
    ) -> None:
        self._name = name
        self._failure_threshold = max(1, failure_threshold)
        self._recovery_timeout = max(1.0, recovery_timeout_seconds)
        self._state = CircuitBreakerState.CLOSED
        self._failure_count = 0
        self._opened_at: float | None = None
        self._sync_metric()

    @property
    def name(self) -> str:
        """Circuit breaker identifier."""
        return self._name

    @property
    def state(self) -> CircuitBreakerState:
        """Current state transitioning OPEN -> HALF_OPEN once recovery window elapses."""
        if (
            self._state == CircuitBreakerState.OPEN
            and self._opened_at is not None
            and (time.monotonic() - self._opened_at) >= self._recovery_timeout
        ):
            self._state = CircuitBreakerState.HALF_OPEN
            self._sync_metric()
        return self._state

    @property
    def failure_count(self) -> int:
        """Consecutive failure counter."""
        return self._failure_count

    def allow_request(self) -> bool:
        """Return True if an upstream request is permitted in the current state."""
        return self.state != CircuitBreakerState.OPEN

    def record_success(self) -> None:
        """Reset failure count and close the circuit."""
        self._failure_count = 0
        self._opened_at = None
        self._state = CircuitBreakerState.CLOSED
        self._sync_metric()

    def record_failure(self) -> None:
        """Increment failure counter and open circuit if threshold is breached."""
        self._failure_count += 1
        if (
            self._state == CircuitBreakerState.HALF_OPEN
            or self._failure_count >= self._failure_threshold
        ):
            self._state = CircuitBreakerState.OPEN
            self._opened_at = time.monotonic()
        self._sync_metric()

    def reset(self) -> None:
        """Reset circuit breaker back to clean CLOSED state."""
        self.record_success()

    def _sync_metric(self) -> None:
        state_val = {
            CircuitBreakerState.CLOSED: 0,
            CircuitBreakerState.HALF_OPEN: 1,
            CircuitBreakerState.OPEN: 2,
        }[self._state]
        get_metrics().set_circuit_breaker_state(self._name, state_val)


class AsyncRetryPolicy:
    """Bounded exponential backoff retry policy with decorrelated jitter."""

    def __init__(
        self,
        max_retries: int = 2,
        base_delay_seconds: float = 0.25,
        max_delay_seconds: float = 4.0,
    ) -> None:
        self._max_retries = max(0, max_retries)
        self._base_delay = max(0.01, base_delay_seconds)
        self._max_delay = max(self._base_delay, max_delay_seconds)

    async def execute(
        self,
        operation: Callable[[], Awaitable[T]],
        *,
        is_retryable: Callable[[Exception], bool],
        on_retry: Callable[[int, Exception, float], None] | None = None,
    ) -> T:
        """Run an idempotent async operation with bounded exponential backoff + jitter."""
        attempt = 0
        while True:
            try:
                return await operation()
            except Exception as exc:
                if attempt >= self._max_retries or not is_retryable(exc):
                    raise
                delay = self._compute_delay(attempt)
                attempt += 1
                if on_retry is not None:
                    on_retry(attempt, exc, delay)
                await asyncio.sleep(delay)

    def _compute_delay(self, attempt: int) -> float:
        """Compute bounded exponential backoff multiplied by [0.5, 1.0] jitter."""
        raw = float(min(self._max_delay, self._base_delay * (2**attempt)))
        return round(raw * random.uniform(0.5, 1.0), 4)  # noqa: S311 - jitter only


class SSRFUrlValidator:
    """Validates outbound webhook URLs against SSRF and cloud metadata targets."""

    @classmethod
    def validate(cls, url: str, *, allow_private: bool = False) -> tuple[bool, str]:
        """Validate scheme, host, and IP safety; returns (is_safe, reason)."""
        cleaned = url.strip()
        if not cleaned:
            return False, "empty_url"
        parsed = urlparse(cleaned)
        if parsed.scheme not in {"http", "https"}:
            return False, f"unsupported_scheme:{parsed.scheme}"
        hostname = (parsed.hostname or "").strip().lower()
        if not hostname:
            return False, "missing_hostname"
        if hostname in METADATA_HOSTS:
            return False, "blocked_cloud_metadata_host"

        if cls._is_blocked_ip(hostname, allow_private=allow_private):
            return False, "blocked_ip_address"

        if not allow_private:
            if hostname in {"localhost", "host.docker.internal"} or hostname.endswith(".local"):
                return False, "blocked_local_hostname"
            if not cls._check_dns_ips(hostname):
                return False, "blocked_private_dns_resolution"
        return True, "ok"

    @staticmethod
    def _is_blocked_ip(host: str, *, allow_private: bool) -> bool:
        try:
            ip = ipaddress.ip_address(host)
        except ValueError:
            return False
        if ip.is_link_local or ip.is_multicast or ip.is_unspecified:
            return True
        return not allow_private and (ip.is_private or ip.is_loopback or ip.is_reserved)

    @staticmethod
    def _check_dns_ips(hostname: str) -> bool:
        try:
            infos = socket.getaddrinfo(hostname, None, proto=socket.IPPROTO_TCP)
        except OSError:
            return True
        for info in infos:
            addr = str(info[4][0])
            if SSRFUrlValidator._is_blocked_ip(addr, allow_private=False):
                return False
        return True


class BackgroundTaskSupervisor:
    """Supervises bounded background tasks with graceful shutdown draining."""

    def __init__(self, max_concurrent: int = 32) -> None:
        self._semaphore = asyncio.Semaphore(max(1, max_concurrent))
        self._tasks: set[asyncio.Task[None]] = set()

    @property
    def active_count(self) -> int:
        """Number of currently tracked background tasks."""
        return len(self._tasks)

    def spawn(self, coro: Awaitable[object], *, name: str) -> asyncio.Task[None]:
        """Schedule a bounded coroutine and track it until completion."""

        async def _runner() -> None:
            async with self._semaphore:
                try:
                    await coro
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.warning(
                        "Supervised background task '%s' failed: %s",
                        name,
                        exc,
                        extra={"operation": name, "error_class": type(exc).__name__},
                    )

        task: asyncio.Task[None] = asyncio.create_task(_runner(), name=name)
        self._tasks.add(task)
        get_metrics().set_worker_tasks_active(len(self._tasks))
        task.add_done_callback(self._on_done)
        return task

    def _on_done(self, task: asyncio.Task[None]) -> None:
        self._tasks.discard(task)
        get_metrics().set_worker_tasks_active(len(self._tasks))

    async def shutdown(self, timeout_seconds: float = 5.0) -> None:
        """Wait briefly for in-flight tasks to finish before cancelling stragglers."""
        if not self._tasks:
            return
        pending = list(self._tasks)
        _, still_running = await asyncio.wait(pending, timeout=timeout_seconds)
        for task in still_running:
            task.cancel()
        for task in still_running:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._tasks.clear()
        get_metrics().set_worker_tasks_active(0)
