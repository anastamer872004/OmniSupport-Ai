"""Prometheus metrics registry covering API, AI pipeline, RAG, DB pool, Redis, and workers."""

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

HTTP_LATENCY_BUCKETS = (0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0)
AI_LATENCY_BUCKETS = (0.002, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 15.0, 30.0)


class MetricsRegistry:
    """Encapsulates all Prometheus metrics on an isolated CollectorRegistry."""

    def __init__(self) -> None:
        self.registry = CollectorRegistry(auto_describe=True)

        self.http_requests_total = Counter(
            "omniclinic_http_requests_total",
            "Total HTTP requests handled by FastAPI",
            ["method", "route", "status_code"],
            registry=self.registry,
        )
        self.http_request_duration_seconds = Histogram(
            "omniclinic_http_request_duration_seconds",
            "HTTP request latency in seconds",
            ["method", "route"],
            buckets=HTTP_LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.http_requests_in_flight = Gauge(
            "omniclinic_http_requests_in_flight",
            "Currently executing HTTP requests",
            registry=self.registry,
        )
        self.db_pool_connections = Gauge(
            "omniclinic_db_pool_connections",
            "SQLAlchemy async connection pool gauges",
            ["state"],
            registry=self.registry,
        )
        self.redis_healthy = Gauge(
            "omniclinic_redis_healthy",
            "Redis dependency health status (1=up, 0=down)",
            registry=self.registry,
        )
        self.worker_tasks_active = Gauge(
            "omniclinic_worker_tasks_active",
            "Active supervised background worker tasks",
            registry=self.registry,
        )
        self.ai_stage_duration_seconds = Histogram(
            "omniclinic_ai_stage_duration_seconds",
            "Latency per SupportAIPipeline stage in seconds",
            ["stage"],
            buckets=AI_LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.ai_provider_requests_total = Counter(
            "omniclinic_ai_provider_requests_total",
            "Total upstream AI provider calls by outcome",
            ["provider", "model", "outcome"],
            registry=self.registry,
        )
        self.ai_provider_latency_seconds = Histogram(
            "omniclinic_ai_provider_latency_seconds",
            "Upstream AI provider generation latency in seconds",
            ["provider", "model"],
            buckets=AI_LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.ai_provider_retries_total = Counter(
            "omniclinic_ai_provider_retries_total",
            "Upstream AI provider retry attempts",
            ["provider", "reason"],
            registry=self.registry,
        )
        self.ai_tokens_total = Counter(
            "omniclinic_ai_tokens_total",
            "Cumulative prompt and completion tokens consumed",
            ["provider", "model", "token_type"],
            registry=self.registry,
        )
        self.ai_estimated_cost_usd_total = Counter(
            "omniclinic_ai_estimated_cost_usd_total",
            "Cumulative estimated LLM spend in USD",
            ["provider", "model"],
            registry=self.registry,
        )
        self.rag_retrieval_duration_seconds = Histogram(
            "omniclinic_rag_retrieval_duration_seconds",
            "Hybrid RAG retrieval duration in seconds",
            ["mode"],
            buckets=AI_LATENCY_BUCKETS,
            registry=self.registry,
        )
        self.rag_hits_total = Counter(
            "omniclinic_rag_hits_total",
            "RAG retrieval queries bucketed by hit presence",
            ["mode", "has_hits"],
            registry=self.registry,
        )
        self.escalations_total = Counter(
            "omniclinic_escalations_total",
            "Total human handoff escalations triggered",
            ["reason", "intent"],
            registry=self.registry,
        )
        self.circuit_breaker_state = Gauge(
            "omniclinic_circuit_breaker_state",
            "Circuit breaker state (0=closed, 1=half_open, 2=open)",
            ["name"],
            registry=self.registry,
        )
        self.rate_limit_rejections_total = Counter(
            "omniclinic_rate_limit_rejections_total",
            "Total HTTP 429 rate limit rejections",
            ["backend"],
            registry=self.registry,
        )

    def record_http_request(
        self, method: str, route: str, status_code: int, duration_seconds: float
    ) -> None:
        """Record HTTP counter and latency histogram observation."""
        self.http_requests_total.labels(
            method=method, route=route, status_code=str(status_code)
        ).inc()
        self.http_request_duration_seconds.labels(method=method, route=route).observe(
            max(0.0, duration_seconds)
        )

    def record_ai_stage(self, stage: str, duration_ms: float) -> None:
        """Record a single AI pipeline stage duration."""
        self.ai_stage_duration_seconds.labels(stage=stage).observe(max(0.0, duration_ms / 1000.0))

    def record_ai_provider_call(
        self,
        *,
        provider: str,
        model: str,
        outcome: str,
        duration_seconds: float,
        prompt_tokens: int = 0,
        completion_tokens: int = 0,
        cost_usd: float = 0.0,
    ) -> None:
        """Record provider outcome, latency, tokens, and estimated USD cost."""
        self.ai_provider_requests_total.labels(
            provider=provider, model=model, outcome=outcome
        ).inc()
        self.ai_provider_latency_seconds.labels(provider=provider, model=model).observe(
            max(0.0, duration_seconds)
        )
        if prompt_tokens > 0:
            self.ai_tokens_total.labels(provider=provider, model=model, token_type="prompt").inc(
                prompt_tokens
            )
        if completion_tokens > 0:
            self.ai_tokens_total.labels(
                provider=provider, model=model, token_type="completion"
            ).inc(completion_tokens)
        if cost_usd > 0.0:
            self.ai_estimated_cost_usd_total.labels(provider=provider, model=model).inc(cost_usd)

    def record_ai_provider_retry(self, provider: str, reason: str) -> None:
        """Record an upstream retry event."""
        self.ai_provider_retries_total.labels(provider=provider, reason=reason).inc()

    def record_rag_retrieval(self, mode: str, duration_seconds: float, hit_count: int) -> None:
        """Record RAG retrieval duration and whether grounded hits were returned."""
        self.rag_retrieval_duration_seconds.labels(mode=mode).observe(max(0.0, duration_seconds))
        self.rag_hits_total.labels(mode=mode, has_hits=str(hit_count > 0).lower()).inc()

    def record_escalation(self, reason: str, intent: str) -> None:
        """Increment escalation counter."""
        self.escalations_total.labels(reason=reason[:48], intent=intent).inc()

    def set_db_pool_stats(self, checked_in: int, checked_out: int, overflow: int) -> None:
        """Update database pool utilization gauges."""
        self.db_pool_connections.labels(state="checked_in").set(checked_in)
        self.db_pool_connections.labels(state="checked_out").set(checked_out)
        self.db_pool_connections.labels(state="overflow").set(overflow)

    def set_redis_healthy(self, healthy: bool) -> None:
        """Update Redis dependency gauge."""
        self.redis_healthy.set(1 if healthy else 0)

    def set_worker_tasks_active(self, count: int) -> None:
        """Update active background task gauge."""
        self.worker_tasks_active.set(max(0, count))

    def set_circuit_breaker_state(self, name: str, state_code: int) -> None:
        """Update circuit breaker state gauge."""
        self.circuit_breaker_state.labels(name=name).set(state_code)

    def record_rate_limit_rejection(self, backend: str) -> None:
        """Increment rate limit rejection counter."""
        self.rate_limit_rejections_total.labels(backend=backend).inc()

    def render_prometheus(self) -> tuple[bytes, str]:
        """Serialize Prometheus exposition format bytes and content-type."""
        return generate_latest(self.registry), CONTENT_TYPE_LATEST


_DEFAULT_METRICS = MetricsRegistry()


def get_metrics() -> MetricsRegistry:
    """Return process-wide Prometheus MetricsRegistry singleton."""
    return _DEFAULT_METRICS
