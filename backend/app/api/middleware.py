"""HTTP middleware for tracing, Prometheus metrics, distributed rate limits, timeouts, & headers."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from uuid import uuid4

from fastapi import FastAPI, Request, Response, status
from fastapi.responses import JSONResponse
from opentelemetry.trace import Span, Status, StatusCode

from app.core.constants import CORRELATION_ID_HEADER
from app.core.logging import correlation_id_ctx, request_id_ctx, tenant_slug_ctx
from app.core.redis_client import DistributedRateLimiter
from app.observability.metrics import get_metrics
from app.observability.tracing import safe_span_attributes, traced_span

logger = logging.getLogger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"
RATE_LIMIT_EXEMPT_PATHS = frozenset({"/api/v1/health", "/api/v1/ready", "/metrics"})
SENSITIVE_CACHE_PREFIXES = ("/api/v1/auth", "/api/v1/customers", "/api/v1/conversations")


def register_production_middleware(app: FastAPI) -> None:
    """Attach unified security, observability, rate-limiting, and timeout middleware."""

    @app.middleware("http")
    async def observability_and_security_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        started = time.perf_counter()
        settings = request.app.state.settings
        path = request.url.path
        method = request.method
        request_id = request.headers.get(REQUEST_ID_HEADER) or str(uuid4())
        correlation_id = request.headers.get(CORRELATION_ID_HEADER) or request_id

        req_token = request_id_ctx.set(request_id)
        corr_token = correlation_id_ctx.set(correlation_id)
        tenant_token = tenant_slug_ctx.set(request.query_params.get("tenant_slug", "-"))
        metrics = get_metrics()
        metrics.http_requests_in_flight.inc()

        try:
            rate_headers, blocked_resp = await _check_rate_limit(request, path, settings.app_env)
            if blocked_resp is not None:
                return _finalize_response(
                    blocked_resp, method, path, path, started, request_id, correlation_id
                )

            with traced_span(
                f"http.{method.lower()}",
                tracer_name="omniclinic.http",
                attributes=safe_span_attributes(http_method=method, http_path=path),
            ) as span:
                response = await _call_downstream_safely(
                    request, call_next, span, method, path, settings.request_timeout_seconds
                )
                for h_key, h_val in rate_headers.items():
                    response.headers[h_key] = h_val
                route_label = _route_template(request, path)
                span.set_attribute("http.route", route_label)
                span.set_attribute("http.status_code", response.status_code)
                return _finalize_response(
                    response, method, path, route_label, started, request_id, correlation_id
                )
        finally:
            metrics.http_requests_in_flight.dec()
            tenant_slug_ctx.reset(tenant_token)
            correlation_id_ctx.reset(corr_token)
            request_id_ctx.reset(req_token)


async def _check_rate_limit(
    request: Request, path: str, app_env: str
) -> tuple[dict[str, str], Response | None]:
    """Evaluate distributed rate limit and build standard headers or 429 response."""
    if app_env == "test" or path in RATE_LIMIT_EXEMPT_PATHS:
        return {}, None
    client_host = request.client.host if request.client else "unknown"
    limiter: DistributedRateLimiter = request.app.state.rate_limiter
    decision = await limiter.check(client_host)
    headers = {
        "X-RateLimit-Limit": str(decision.limit),
        "X-RateLimit-Remaining": str(decision.remaining),
    }
    if decision.allowed:
        return headers, None
    blocked = JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={"error": "rate_limit_exceeded", "detail": "Too many requests."},
        headers={**headers, "Retry-After": str(decision.retry_after_seconds)},
    )
    return headers, blocked


async def _call_downstream_safely(
    request: Request,
    call_next: Callable[[Request], Awaitable[Response]],
    span: Span,
    method: str,
    path: str,
    timeout_seconds: float,
) -> Response:
    """Invoke downstream ASGI handler with timeout guard and sanitized 500 capture."""
    try:
        return await asyncio.wait_for(call_next(request), timeout=timeout_seconds)
    except TimeoutError:
        logger.error(
            "HTTP request timed out after %.1fs",
            timeout_seconds,
            extra={
                "operation": f"{method} {path}",
                "error_class": "TimeoutError",
                "status_code": status.HTTP_504_GATEWAY_TIMEOUT,
            },
        )
        span.set_attribute("error.type", "TimeoutError")
        span.set_status(Status(StatusCode.ERROR, "TimeoutError"))
        return JSONResponse(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            content={
                "error": "request_timeout",
                "detail": "The request exceeded the configured timeout.",
            },
        )
    except Exception as exc:
        logger.exception(
            "Unhandled internal server error: %s",
            type(exc).__name__,
            extra={
                "operation": f"{method} {path}",
                "error_class": type(exc).__name__,
                "status_code": status.HTTP_500_INTERNAL_SERVER_ERROR,
            },
        )
        span.set_attribute("error.type", type(exc).__name__)
        span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "internal_server_error",
                "detail": "An unexpected internal error occurred.",
            },
        )


def _route_template(request: Request, fallback_path: str) -> str:
    route = request.scope.get("route")
    template = getattr(route, "path", None)
    return str(template) if template else fallback_path


def _finalize_response(
    response: Response,
    method: str,
    raw_path: str,
    route: str,
    started: float,
    request_id: str,
    correlation_id: str,
) -> Response:
    duration_sec = time.perf_counter() - started
    duration_ms = round(duration_sec * 1000, 2)
    get_metrics().record_http_request(method, route, response.status_code, duration_sec)

    response.headers[REQUEST_ID_HEADER] = request_id
    response.headers[CORRELATION_ID_HEADER] = correlation_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
    if raw_path.startswith(SENSITIVE_CACHE_PREFIXES):
        response.headers["Cache-Control"] = "no-store"

    if route != "/metrics":
        logger.info(
            "%s %s -> %d (%.2fms)",
            method,
            route,
            response.status_code,
            duration_ms,
            extra={
                "operation": f"{method} {route}",
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            },
        )
    return response
