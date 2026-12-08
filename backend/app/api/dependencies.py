"""FastAPI dependency providers resolved from application state."""

from collections.abc import AsyncIterator, Callable

from fastapi import Depends, Header, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.pipeline import SupportAIPipeline
from app.channels.registry import ChannelAdapterRegistry
from app.core.config import Settings
from app.core.exceptions import AuthenticationError
from app.core.security import AuthenticatedPrincipal, JWTTokenService, RBACEnforcer
from app.database.session import DatabaseSessionManager
from app.rag.protocols import EmbeddingProvider
from app.rag.retriever import HybridRAGRetriever
from app.services.escalation_notifier import EscalationWebhookNotifier
from app.services.health_service import HealthService
from app.services.message_engine import UnifiedMessageEngine


def get_jwt_service(request: Request) -> JWTTokenService:
    """Return JWTTokenService singleton stored on FastAPI app state."""
    service: JWTTokenService = request.app.state.jwt_service
    return service


def get_optional_principal(
    authorization: str | None = Header(default=None),
    jwt_service: JWTTokenService = Depends(get_jwt_service),
) -> AuthenticatedPrincipal | None:
    """Extract authenticated principal from Bearer token if supplied."""
    if not authorization or not authorization.lower().startswith("bearer "):
        return None
    token = authorization[7:].strip()
    if not token:
        return None
    return jwt_service.decode_token(token)


def get_current_principal(
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
) -> AuthenticatedPrincipal:
    """Require a valid JWT Bearer token on protected endpoints."""
    if principal is None:
        raise AuthenticationError("Authentication required. Provide a Bearer token.")
    return principal


def require_permission(permission: str) -> Callable[..., AuthenticatedPrincipal]:
    """Dependency factory enforcing RBAC permission on authenticated endpoints."""

    def _checker(
        principal: AuthenticatedPrincipal = Depends(get_current_principal),
    ) -> AuthenticatedPrincipal:
        RBACEnforcer.require_permission(principal, permission)
        return principal

    return _checker


def get_app_settings(request: Request) -> Settings:
    """Return runtime Settings stored on FastAPI app state."""
    settings: Settings = request.app.state.settings
    return settings


def get_db_manager(request: Request) -> DatabaseSessionManager:
    """Return DatabaseSessionManager stored on FastAPI app state."""
    manager: DatabaseSessionManager = request.app.state.db_manager
    return manager


async def get_db_session(
    db_manager: DatabaseSessionManager = Depends(get_db_manager),
) -> AsyncIterator[AsyncSession]:
    """Yield request-scoped async SQLAlchemy session."""
    async for session in db_manager.session():
        yield session


def get_ai_pipeline(request: Request) -> SupportAIPipeline:
    """Return configured SupportAIPipeline singleton from app state."""
    pipeline: SupportAIPipeline = request.app.state.ai_pipeline
    return pipeline


def get_health_service(request: Request) -> HealthService:
    """Return HealthService singleton from app state."""
    service: HealthService = request.app.state.health_service
    return service


def get_embedding_provider(request: Request) -> EmbeddingProvider:
    """Return configured EmbeddingProvider singleton from app state."""
    provider: EmbeddingProvider = request.app.state.embedding_provider
    return provider


def get_rag_retriever(request: Request) -> HybridRAGRetriever:
    """Return configured HybridRAGRetriever singleton from app state."""
    retriever: HybridRAGRetriever = request.app.state.rag_retriever
    return retriever


def get_channel_registry(request: Request) -> ChannelAdapterRegistry:
    """Return ChannelAdapterRegistry singleton from app state."""
    registry: ChannelAdapterRegistry = request.app.state.channel_registry
    return registry


def get_escalation_notifier(request: Request) -> EscalationWebhookNotifier:
    """Return EscalationWebhookNotifier singleton from app state."""
    notifier: EscalationWebhookNotifier = request.app.state.escalation_notifier
    return notifier


def get_message_engine(
    session: AsyncSession = Depends(get_db_session),
    pipeline: SupportAIPipeline = Depends(get_ai_pipeline),
    notifier: EscalationWebhookNotifier = Depends(get_escalation_notifier),
) -> UnifiedMessageEngine:
    """Construct request-scoped UnifiedMessageEngine."""
    return UnifiedMessageEngine(
        session=session,
        pipeline=pipeline,
        escalation_notifier=notifier,
    )
