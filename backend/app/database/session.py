"""Async SQLAlchemy engine and session lifecycle manager."""

import logging
from collections.abc import AsyncIterator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

logger = logging.getLogger(__name__)


class DatabaseSessionManager:
    """Manages async database engine creation, session yielding, and cleanup."""

    def __init__(self, database_url: str, echo: bool = False) -> None:
        engine_kwargs: dict[str, object] = {"echo": echo, "pool_pre_ping": True}
        if database_url.startswith("sqlite") and ":memory:" in database_url:
            engine_kwargs["poolclass"] = StaticPool
            engine_kwargs["connect_args"] = {"check_same_thread": False}
        self._engine: AsyncEngine = create_async_engine(database_url, **engine_kwargs)
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self._engine,
            class_=AsyncSession,
            expire_on_commit=False,
            autoflush=False,
        )

    @property
    def engine(self) -> AsyncEngine:
        """Expose underlying async engine for migrations or test setup."""
        return self._engine

    async def session(self) -> AsyncIterator[AsyncSession]:
        """Yield an async database session and guarantee clean rollback on error."""
        async with self._session_factory() as db_session:
            try:
                yield db_session
            except Exception:
                await db_session.rollback()
                raise

    def create_session(self) -> AsyncSession:
        """Create a standalone async session for background or lifespan tasks."""
        return self._session_factory()

    async def check_health(self) -> bool:
        """Verify database connectivity with a lightweight SELECT 1 query."""
        try:
            async with self._engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
            return True
        except Exception as exc:
            logger.warning("Database health check failed: %s", exc)
            return False

    async def close(self) -> None:
        """Dispose engine connection pool cleanly on shutdown."""
        await self._engine.dispose()
