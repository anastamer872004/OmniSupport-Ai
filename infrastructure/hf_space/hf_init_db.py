"""Bootstrap database schema for Hugging Face Docker Space (SQLite or PostgreSQL)."""

import asyncio
import os
import subprocess

import app.models  # noqa: F401  # Register all 23 ORM models on Base.metadata
from app.database.base import Base
from app.database.session import DatabaseSessionManager

DEFAULT_SQLITE_URL = "sqlite+aiosqlite:////tmp/omniclinic.db"


async def init_sqlite_schema(database_url: str) -> None:
    """Create all ORM tables idempotently for embedded SQLite deployments."""
    manager = DatabaseSessionManager(database_url)
    try:
        async with manager.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    finally:
        await manager.close()


def main() -> None:
    """Run Alembic migrations for PostgreSQL or create_all for SQLite."""
    database_url = os.environ.get("DATABASE_URL", DEFAULT_SQLITE_URL).strip()
    if database_url.startswith("sqlite"):
        asyncio.run(init_sqlite_schema(database_url))
    else:
        subprocess.run(["alembic", "upgrade", "head"], check=True)


if __name__ == "__main__":
    main()
