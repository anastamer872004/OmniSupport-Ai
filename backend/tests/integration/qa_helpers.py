"""Shared two-tenant QA fixture and auth helpers for production readiness integration tests."""

import asyncio
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.redis_client import RedisManager
from app.database.base import Base
from app.database.session import DatabaseSessionManager
from app.main import create_app
from app.services.clinic_seed_service import ClinicSeedService
from tests.fakes import FakeAsyncRedis

REPO_ROOT = Path(__file__).resolve().parents[3]
QA_JWT_SECRET = "qa_verification_secret_key_with_more_than_32_bytes!"


async def build_qa_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[AsyncClient, DatabaseSessionManager, FakeAsyncRedis]]:
    """Spin up an isolated two-tenant app with strict auth, mocked Redis, and signed webhooks."""
    monkeypatch.setenv("SEED_OWNER_PASSWORD", "QaOwnerPass123!")
    monkeypatch.setenv("SEED_RECEPTION_PASSWORD", "QaReceptPass123!")
    monkeypatch.setenv("SEED_DOCTOR_PASSWORD", "QaDoctorPass123!")

    db_manager = DatabaseSessionManager("sqlite+aiosqlite:///:memory:")
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with db_manager.create_session() as session:
        seeder = ClinicSeedService(session)
        await seeder.seed_dental_clinic("nile-dental")
        await seeder.seed_dental_clinic("rival-dental")

    fake_redis = FakeAsyncRedis()
    redis_mgr = RedisManager(redis_url="")
    redis_mgr._client = fake_redis  # type: ignore[assignment]
    await redis_mgr.ping()

    settings = Settings(
        app_env="test",
        enforce_auth=True,
        jwt_secret=QA_JWT_SECRET,
        database_url="sqlite+aiosqlite:///:memory:",
        redis_url="",
        llm_provider="mock",
        request_timeout_seconds=1.2,
        meta_app_secret="meta_qa_secret_123",
        telegram_webhook_secret="tg_qa_secret_123",
        evolution_api_key="wa_qa_secret_123",
        generic_webhook_secret="gen_qa_secret_123",
    )
    app = create_app(
        settings=settings,
        db_manager=db_manager,
        seed_on_startup=False,
        redis_manager=redis_mgr,
    )

    @app.get("/api/v1/_qa_slow")
    async def _slow_route() -> dict[str, bool]:
        await asyncio.sleep(2.0)
        return {"ok": True}

    @app.get("/api/v1/_qa_crash")
    async def _crash_route() -> dict[str, bool]:
        raise RuntimeError("secret_db_password=super_secret_pw boom")

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client, db_manager, fake_redis
    await db_manager.close()


async def qa_auth_headers(client: AsyncClient, tenant_slug: str = "nile-dental") -> dict[str, str]:
    """Authenticate seeded clinic owner and return Bearer authorization headers."""
    resp = await client.post(
        "/api/v1/auth/login",
        json={
            "tenant_slug": tenant_slug,
            "email": "owner@nilesmile.clinic",
            "password": "QaOwnerPass123!",
        },
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}
