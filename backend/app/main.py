"""FastAPI application factory, lifecycle management, and middleware."""

import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from uuid import uuid4

from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.classifier import DialectAndIntentClassifier
from app.ai.guardrails import InputGuardrail
from app.ai.memory import ConversationMemoryManager
from app.ai.pipeline import SupportAIPipeline
from app.ai.providers.factory import LLMProviderFactory
from app.api.v1.router import api_v1_router
from app.channels.registry import ChannelAdapterRegistry
from app.channels.telegram_poller import TelegramPollingWorker
from app.core.config import Settings, get_settings
from app.core.constants import CORRELATION_ID_HEADER
from app.core.exceptions import (
    AuthenticationError,
    AuthorizationError,
    ConflictError,
    OmniSupportError,
    ResourceNotFoundError,
    TenantIsolationError,
    ValidationError,
)
from app.core.logging import LoggingConfigurator, correlation_id_ctx
from app.core.security import JWTTokenService, SlidingWindowRateLimiter
from app.database.session import DatabaseSessionManager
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
) -> FastAPI:
    """Create and configure a FastAPI instance with full dependency injection."""
    active_settings = settings or get_settings()
    LoggingConfigurator.configure(active_settings.log_level)

    active_db = db_manager or DatabaseSessionManager(active_settings.database_url)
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
    )

    channel_registry = ChannelAdapterRegistry.from_settings(active_settings)
    escalation_notifier = EscalationWebhookNotifier(
        webhook_url=active_settings.n8n_escalation_webhook_url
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
                logger.warning("Startup demo seed skipped: %s", exc)
        if telegram_poller is not None:
            telegram_poller.start()
        yield
        if telegram_poller is not None:
            await telegram_poller.stop()
        if db_manager is None:
            await active_db.close()

    app = FastAPI(
        title=active_settings.app_name,
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.settings = active_settings
    app.state.db_manager = active_db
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
    app.state.rate_limiter = SlidingWindowRateLimiter(
        max_requests=active_settings.rate_limit_per_minute,
        window_seconds=60,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=active_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    _register_middleware(app)
    _register_exception_handlers(app)
    app.include_router(api_v1_router, prefix=active_settings.api_prefix)
    return app


def _register_middleware(app: FastAPI) -> None:
    """Attach correlation ID propagation and sliding-window rate limiting middleware."""

    @app.middleware("http")
    async def correlation_id_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        client_host = request.client.host if request.client else "unknown"
        limiter: SlidingWindowRateLimiter = request.app.state.rate_limiter
        if request.app.state.settings.app_env != "test" and not limiter.allow(client_host):
            return JSONResponse(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                content={"error": "rate_limit_exceeded", "detail": "Too many requests."},
            )
        correlation_id = request.headers.get(CORRELATION_ID_HEADER) or str(uuid4())
        token = correlation_id_ctx.set(correlation_id)
        try:
            response = await call_next(request)
            response.headers[CORRELATION_ID_HEADER] = correlation_id
            return response
        finally:
            correlation_id_ctx.reset(token)


def _register_exception_handlers(app: FastAPI) -> None:
    """Map domain exceptions to clean, structured HTTP error responses."""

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


app = create_app()
