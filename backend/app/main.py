"""FastAPI application factory, lifecycle management, observability, and exception handlers."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.classifier import DialectAndIntentClassifier
from app.ai.guardrails import InputGuardrail
from app.ai.memory import ConversationMemoryManager
from app.ai.pipeline import SupportAIPipeline
from app.ai.providers.factory import LLMProviderFactory
from app.api.middleware import register_production_middleware
from app.api.v1.router import api_v1_router
from app.channels.registry import ChannelAdapterRegistry
from app.channels.telegram_poller import TelegramPollingWorker
from app.core.config import Settings, get_settings
from app.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    OmniSupportError,
    ResourceNotFoundError,
    TenantIsolationError,
    ValidationError,
)
from app.core.logging import LoggingConfigurator
from app.core.redis_client import DistributedRateLimiter, RedisManager, TenantCacheService
from app.core.resilience import BackgroundTaskSupervisor, CircuitBreaker
from app.core.security import JWTTokenService
from app.database.session import DatabaseSessionManager
from app.observability.metrics import get_metrics
from app.observability.tracing import TracingConfigurator
from app.rag.embeddings import EmbeddingProviderFactory
from app.rag.query_rewriter import ContextualQueryRewriter
from app.rag.reranker import CrossSignalReranker
from app.rag.retriever import HybridRAGRetriever
from app.services.escalation_notifier import EscalationWebhookNotifier
from app.services.health_service import HealthService
from app.services.seed_service import DemoSeedService

logger = logging.getLogger(__name__)


def create_app(
    settings: Settings | None = None,
    db_manager: DatabaseSessionManager | None = None,
    seed_on_startup: bool = True,
    redis_manager: RedisManager | None = None,
) -> FastAPI:
    """Create and configure a FastAPI instance with full dependency injection."""
    active_settings = settings or get_settings()
    LoggingConfigurator.configure(
        level=active_settings.log_level,
        service_name=active_settings.otel_service_name,
    )
    TracingConfigurator.configure(
        service_name=active_settings.otel_service_name,
        otlp_endpoint=active_settings.otel_exporter_otlp_endpoint,
    )

    active_db = db_manager or DatabaseSessionManager(
        active_settings.database_url,
        pool_size=active_settings.db_pool_size,
        max_overflow=active_settings.db_max_overflow,
        pool_timeout=active_settings.db_pool_timeout_seconds,
        pool_recycle=active_settings.db_pool_recycle_seconds,
    )
    active_redis = redis_manager or RedisManager(
        redis_url=active_settings.redis_url,
        socket_timeout_seconds=active_settings.redis_socket_timeout_seconds,
    )
    http_client = httpx.AsyncClient(
        timeout=10.0,
        limits=httpx.Limits(max_connections=100, max_keepalive_connections=20),
    )
    task_supervisor = BackgroundTaskSupervisor(max_concurrent=32)
    tenant_cache = TenantCacheService(
        redis_manager=active_redis,
        default_ttl_seconds=active_settings.redis_cache_ttl_seconds,
    )

    primary_llm = LLMProviderFactory.create_primary(active_settings)
    fallback_llm = LLMProviderFactory.create_fallback()
    embedding_provider = EmbeddingProviderFactory.create(active_settings)
    rag_retriever = HybridRAGRetriever(
        embedding_provider=embedding_provider,
        reranker=CrossSignalReranker(),
    )
    ai_pipeline = SupportAIPipeline(
        settings=active_settings,
        primary_provider=primary_llm,
        fallback_provider=fallback_llm,
        guardrail=InputGuardrail(),
        classifier=DialectAndIntentClassifier(),
        memory_manager=ConversationMemoryManager(),
        query_rewriter=ContextualQueryRewriter(),
        rag_retriever=rag_retriever,
    )
    health_service = HealthService(
        settings=active_settings,
        db_manager=active_db,
        llm_provider=primary_llm,
        redis_manager=active_redis,
        task_supervisor=task_supervisor,
    )

    channel_registry = ChannelAdapterRegistry.from_settings(active_settings)
    escalation_notifier = EscalationWebhookNotifier(
        webhook_url=active_settings.n8n_escalation_webhook_url,
        http_client=http_client,
        task_supervisor=task_supervisor,
        allow_private_urls=active_settings.allow_private_webhook_urls,
        circuit_breaker=CircuitBreaker(
            name="n8n_escalation_webhook",
            failure_threshold=active_settings.circuit_breaker_failure_threshold,
            recovery_timeout_seconds=active_settings.circuit_breaker_recovery_seconds,
        ),
    )
    telegram_poller: TelegramPollingWorker | None = None
    if active_settings.telegram_polling_enabled and active_settings.telegram_bot_token.strip():
        telegram_poller = TelegramPollingWorker(
            bot_token=active_settings.telegram_bot_token,
            tenant_slug=active_settings.demo_tenant_slug,
            adapter=channel_registry.get_telegram(),
            db_manager=active_db,
            pipeline=ai_pipeline,
            escalation_notifier=escalation_notifier,
        )

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if seed_on_startup:
            try:
                async with active_db.create_session() as session:
                    await DemoSeedService(
                        session=session,
                        embedding_provider=embedding_provider,
                    ).seed_demo_data(active_settings.demo_tenant_slug)
            except Exception as exc:
                logger.warning("Startup demo seed skipped: %s", type(exc).__name__)
        if telegram_poller is not None:
            telegram_poller.start()
        yield
        if telegram_poller is not None:
            await telegram_poller.stop()
        await task_supervisor.shutdown(timeout_seconds=5.0)
        await http_client.aclose()
        if redis_manager is None:
            await active_redis.close()
        TracingConfigurator.shutdown()
        if db_manager is None:
            await active_db.close()

    app = FastAPI(
        title=active_settings.app_name,
        version="1.1.0",
        lifespan=lifespan,
    )
    app.state.settings = active_settings
    app.state.db_manager = active_db
    app.state.redis_manager = active_redis
    app.state.tenant_cache = tenant_cache
    app.state.http_client = http_client
    app.state.task_supervisor = task_supervisor
    app.state.ai_pipeline = ai_pipeline
    app.state.embedding_provider = embedding_provider
    app.state.rag_retriever = rag_retriever
    app.state.channel_registry = channel_registry
    app.state.escalation_notifier = escalation_notifier
    app.state.health_service = health_service
    app.state.jwt_service = JWTTokenService(
        secret=active_settings.jwt_secret,
        expire_minutes=active_settings.jwt_expire_minutes,
    )
    app.state.rate_limiter = DistributedRateLimiter(
        max_requests=active_settings.rate_limit_per_minute,
        window_seconds=60,
        redis_manager=active_redis,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "X-Correlation-ID",
            "X-Request-ID",
            "X-Idempotency-Key",
        ],
    )
    register_production_middleware(app)
    _register_exception_handlers(app)
    _register_metrics_endpoint(app, active_settings)
    app.include_router(api_v1_router, prefix=active_settings.api_prefix)
    return app


def _register_metrics_endpoint(app: FastAPI, settings: Settings) -> None:
    """Expose Prometheus scrape endpoint at /metrics when enabled."""
    if not settings.metrics_enabled:
        return

    @app.get("/metrics", include_in_schema=False)
    async def prometheus_metrics(request: Request) -> Response:
        request.app.state.db_manager.collect_pool_metrics()
        payload, content_type = get_metrics().render_prometheus()
        return Response(content=payload, media_type=content_type)


def _register_exception_handlers(app: FastAPI) -> None:
    """Map domain and unexpected exceptions to clean, structured JSON error responses."""

    @app.exception_handler(AuthenticationError)
    async def handle_auth_error(_request: Request, exc: AuthenticationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_401_UNAUTHORIZED,
            content={"error": exc.error_code, "detail": exc.message},
        )

    @app.exception_handler(AuthorizationError)
    async def handle_forbidden(_request: Request, exc: AuthorizationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error": exc.error_code, "detail": exc.message},
        )

    @app.exception_handler(ConflictError)
    async def handle_conflict(_request: Request, exc: ConflictError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_409_CONFLICT,
            content={"error": exc.error_code, "detail": exc.message},
        )

    @app.exception_handler(ValidationError)
    async def handle_validation(_request: Request, exc: ValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content={"error": exc.error_code, "detail": exc.message},
        )

    @app.exception_handler(ResourceNotFoundError)
    async def handle_not_found(_request: Request, exc: ResourceNotFoundError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={"error": exc.error_code, "detail": exc.message},
        )

    @app.exception_handler(TenantIsolationError)
    async def handle_tenant_violation(_request: Request, exc: TenantIsolationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_403_FORBIDDEN,
            content={"error": exc.error_code, "detail": exc.message},
        )

    @app.exception_handler(OmniSupportError)
    async def handle_domain_error(_request: Request, exc: OmniSupportError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={"error": exc.error_code, "detail": exc.message},
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception(
            "Unhandled internal server error: %s",
            type(exc).__name__,
            extra={"error_class": type(exc).__name__, "status_code": 500},
        )
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "internal_server_error",
                "detail": "An unexpected internal error occurred.",
            },
        )


app = create_app()
