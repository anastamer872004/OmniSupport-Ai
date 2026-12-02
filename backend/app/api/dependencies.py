"""FastAPI dependency providers resolved from application state."""

from collections.abc import AsyncIterator

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.pipeline import SupportAIPipeline
from app.core.config import Settings
from app.database.session import DatabaseSessionManager
from app.services.health_service import HealthService
from app.services.message_engine import UnifiedMessageEngine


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


def get_message_engine(
    session: AsyncSession = Depends(get_db_session),
    pipeline: SupportAIPipeline = Depends(get_ai_pipeline),
) -> UnifiedMessageEngine:
    """Construct request-scoped UnifiedMessageEngine."""
    return UnifiedMessageEngine(session=session, pipeline=pipeline)
