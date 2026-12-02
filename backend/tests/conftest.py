"""Shared pytest fixtures for async database and FastAPI ASGI testing."""

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.database.base import Base
from app.database.session import DatabaseSessionManager
from app.main import create_app
from app.services.seed_service import DemoSeedService


@pytest.fixture
async def db_manager() -> AsyncIterator[DatabaseSessionManager]:
    """Provide isolated in-memory async SQLite database with schema created."""
    manager = DatabaseSessionManager("sqlite+aiosqlite:///:memory:")
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with manager.create_session() as session:
        await DemoSeedService(session).seed_demo_data("nile-mart")

    yield manager
    await manager.close()


@pytest.fixture
def test_settings() -> Settings:
    """Provide deterministic test settings using mock LLM provider."""
    return Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        redis_url="redis://localhost:6399/0",
        llm_provider="mock",
        gemini_api_key="",
    )


@pytest.fixture
async def api_client(
    test_settings: Settings,
    db_manager: DatabaseSessionManager,
) -> AsyncIterator[AsyncClient]:
    """Provide an AsyncClient wired directly to the FastAPI ASGI app."""
    app = create_app(
        settings=test_settings,
        db_manager=db_manager,
        seed_on_startup=False,
    )
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
