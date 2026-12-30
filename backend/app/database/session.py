"""Async SQLAlchemy engine, connection pooling, telemetry, and session lifecycle manager."""

import logging
from collections.abc import AsyncIterator

from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import StaticPool

from app.observability.metrics import get_metrics
from app.observability.tracing import traced_span

logger = logging.getLogger(__name__)


class DatabaseSessionManager:
    """Manages async database engine creation, pool telemetry, session yielding, and cleanup."""

    def __init__(
        self,
        database_url: str,
        echo: bool = False,
        pool_size: int = 10,
        max_overflow: int = 20,
        pool_timeout: float = 30.0,
        pool_recycle: int = 1800,
    ) -> None:
        engine_kwargs: dict[str, object] = {"echo": echo, "pool_pre_ping": True}
        is_sqlite = database_url.startswith("sqlite")
        if is_sqlite and ":memory:" in database_url:
            engine_kwargs["poolclass"] = StaticPool
            engine_kwargs["connect_args"] = {"check_same_thread": False}
        elif is_sqlite:
            engine_kwargs["connect_args"] = {"timeout": 15}
        else:
            engine_kwargs["pool_size"] = pool_size
            engine_kwargs["max_overflow"] = max_overflow
            engine_kwargs["pool_timeout"] = pool_timeout
            engine_kwargs["pool_recycle"] = pool_recycle

        self._engine: AsyncEngine = create_async_engine(database_url, **engine_kwargs)
        if is_sqlite and ":memory:" not in database_url:

            @event.listens_for(self._engine.sync_engine, "connect")
            def _configure_sqlite_wal(dbapi_connection: object, _record: object) -> None:
                cursor = dbapi_connection.cursor()  # type: ignore[attr-defined]
                cursor.execute("PRAGMA journal_mode=WAL")
                cursor.execute("PRAGMA synchronous=NORMAL")
                cursor.execute("PRAGMA busy_timeout=15000")
                cursor.close()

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

    def collect_pool_metrics(self) -> dict[str, int]:
        """Inspect pool utilization and export checked-in/out/overflow gauges."""
        pool = self._engine.sync_engine.pool
        checked_in = int(getattr(pool, "checkedin", lambda: 0)())
        checked_out = int(getattr(pool, "checkedout", lambda: 0)())
        overflow = max(0, int(getattr(pool, "overflow", lambda: 0)()))
        get_metrics().set_db_pool_stats(checked_in, checked_out, overflow)
        return {
            "checked_in": checked_in,
            "checked_out": checked_out,
            "overflow": overflow,
        }

    async def check_health(self) -> bool:
        """Verify database connectivity with a lightweight SELECT 1 query."""
        with traced_span("db.health_check", tracer_name="omniclinic.db") as span:
            try:
                async with self._engine.connect() as connection:
                    await connection.execute(text("SELECT 1"))
                self.collect_pool_metrics()
                span.set_attribute("db.healthy", True)
                return True
            except Exception as exc:
                span.set_attribute("db.healthy", False)
                logger.warning("Database health check failed: %s", exc)
                return False

    async def close(self) -> None:
        """Dispose engine connection pool cleanly on shutdown."""
        await self._engine.dispose()
