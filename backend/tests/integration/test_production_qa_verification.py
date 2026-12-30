"""Production QA Verification Suite Part 1: API edge codes, DB reliability, IDOR, and Redis."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.ai.classifier import DialectAndIntentClassifier
from app.ai.guardrails import InputGuardrail
from app.ai.memory import ConversationMemoryManager
from app.ai.pipeline import SupportAIPipeline
from app.ai.providers.mock_provider import MockLLMProvider
from app.core.config import Settings
from app.core.constants import ChannelType
from app.core.exceptions import ConflictError
from app.core.redis_client import RedisManager
from app.database.base import Base
from app.database.session import DatabaseSessionManager
from app.main import create_app
from app.models.tenant import Tenant
from app.schemas.message import NormalizedInboundMessage
from app.services.message_engine import UnifiedMessageEngine
from tests.fakes import FakeAsyncRedis
from tests.integration.qa_helpers import build_qa_environment, qa_auth_headers


@pytest.fixture
async def qa_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[AsyncClient, DatabaseSessionManager, FakeAsyncRedis]]:
    """Yield isolated two-tenant test app, DB manager, and mocked Redis."""
    async for env_tuple in build_qa_environment(monkeypatch):
        yield env_tuple


@pytest.mark.integration
@pytest.mark.asyncio
async def test_api_validation_404_timeout_504_and_safe_500_without_leak(
    qa_env: tuple[AsyncClient, DatabaseSessionManager, FakeAsyncRedis],
) -> None:
    """Verify 422 validation, 404 missing resources, 504 timeout, and sanitized 500 JSON."""
    client, _db, _redis = qa_env
    headers = await qa_auth_headers(client)

    bad_chat = await client.post(
        "/api/v1/chat/messages",
        json={"tenant_slug": "nile-dental", "channel": "web_chat", "external_user_id": "u1"},
    )
    assert bad_chat.status_code == 422
    bad_uuid = await client.get(
        "/api/v1/appointments/not-a-uuid?tenant_slug=nile-dental", headers=headers
    )
    assert bad_uuid.status_code == 422
    bad_rating = await client.post(
        "/api/v1/reviews",
        headers=headers,
        json={"tenant_slug": "nile-dental", "customer_id": str(uuid4()), "rating": 99},
    )
    assert bad_rating.status_code == 422

    missing_id = str(uuid4())
    for path in (
        f"/api/v1/appointments/{missing_id}?tenant_slug=nile-dental",
        f"/api/v1/customers/{missing_id}?tenant_slug=nile-dental",
        f"/api/v1/conversations/{missing_id}?tenant_slug=nile-dental",
    ):
        assert (await client.get(path, headers=headers)).status_code == 404

    timeout_resp = await client.get("/api/v1/_qa_slow")
    assert timeout_resp.status_code == 504
    assert timeout_resp.json()["error"] == "request_timeout"

    crash_resp = await client.get("/api/v1/_qa_crash")
    assert crash_resp.status_code == 500
    assert crash_resp.json() == {
        "error": "internal_server_error",
        "detail": "An unexpected internal error occurred.",
    }
    assert "super_secret_pw" not in crash_resp.text
    assert crash_resp.headers.get("X-Request-ID")
    metrics_after_500 = (await client.get("/metrics")).text
    assert 'status_code="500"' in metrics_after_500


@pytest.mark.integration
@pytest.mark.asyncio
async def test_database_rollback_pool_metrics_and_503_on_db_failure() -> None:
    """Verify transactional rollback on failure, pool metrics, and /ready 503 on DB outage."""
    db_manager = DatabaseSessionManager("sqlite+aiosqlite:///:memory:")
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def _fail_mid_transaction() -> None:
        async for session in db_manager.session():
            session.add(
                Tenant(slug="rollback-clinic", name="Rollback Clinic", default_dialect="en")
            )
            await session.flush()
            raise RuntimeError("simulated mid-transaction failure")

    with pytest.raises(RuntimeError, match="simulated mid-transaction failure"):
        await _fail_mid_transaction()

    async with db_manager.create_session() as verify_session:
        found = (
            await verify_session.execute(select(Tenant).where(Tenant.slug == "rollback-clinic"))
        ).scalar_one_or_none()
        assert found is None

    pool_stats = db_manager.collect_pool_metrics()
    assert {"checked_in", "checked_out", "overflow"} == set(pool_stats.keys())

    settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        redis_url="",
        llm_provider="mock",
    )
    app = create_app(settings=settings, db_manager=db_manager, seed_on_startup=False)

    async def _broken_health() -> bool:
        return False

    db_manager.check_health = _broken_health  # type: ignore[method-assign]
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        ready = await client.get("/api/v1/ready")
        assert ready.status_code == 503
        assert ready.json()["status"] == "unavailable"
    await db_manager.close()


@pytest.mark.security
@pytest.mark.asyncio
async def test_cross_tenant_idor_uuid_guessing_and_appointment_idempotency(
    qa_env: tuple[AsyncClient, DatabaseSessionManager, FakeAsyncRedis],
) -> None:
    """Prove Tenant A cannot read/delete Tenant B rows by UUID even under Tenant A's slug."""
    client, _db, _redis = qa_env
    nile_headers = await qa_auth_headers(client, "nile-dental")
    rival_headers = await qa_auth_headers(client, "rival-dental")

    rival_cust = await client.post(
        "/api/v1/customers",
        headers=rival_headers,
        json={"tenant_slug": "rival-dental", "display_name": "Rival Secret Patient"},
    )
    assert rival_cust.status_code == 201
    rival_cust_id = rival_cust.json()["id"]

    rival_doc = await client.post(
        "/api/v1/knowledge/documents",
        headers=rival_headers,
        json={
            "tenant_slug": "rival-dental",
            "slug": "rival-private-pricing",
            "title": "Rival Private Rates",
            "category": "pricing",
            "content": "Confidential rival clinic VIP protocol 9999 EGP.",
        },
    )
    assert rival_doc.status_code == 201
    rival_doc_id = rival_doc.json()["document"]["id"]

    assert (
        await client.get(
            f"/api/v1/customers/{rival_cust_id}?tenant_slug=nile-dental", headers=nile_headers
        )
    ).status_code == 404
    assert (
        await client.delete(
            f"/api/v1/knowledge/documents/{rival_doc_id}?tenant_slug=nile-dental",
            headers=nile_headers,
        )
    ).status_code == 404

    still_there = await client.get(
        "/api/v1/knowledge/documents?tenant_slug=rival-dental", headers=rival_headers
    )
    assert any(d["id"] == rival_doc_id for d in still_there.json())

    custs = (
        await client.get("/api/v1/customers?tenant_slug=nile-dental", headers=nile_headers)
    ).json()
    staff = (
        await client.get("/api/v1/clinic/staff?tenant_slug=nile-dental", headers=nile_headers)
    ).json()
    svcs = (
        await client.get("/api/v1/clinic/services?tenant_slug=nile-dental", headers=nile_headers)
    ).json()
    days_ahead = (7 - datetime.now(UTC).weekday()) % 7 or 7
    slot_start = (datetime.now(UTC) + timedelta(days=days_ahead)).replace(
        hour=11, minute=0, second=0, microsecond=0
    )
    idem_headers = {**nile_headers, "X-Idempotency-Key": f"qa-appt-{uuid4().hex}"}
    body = {
        "tenant_slug": "nile-dental",
        "customer_id": custs[0]["id"],
        "staff_id": staff[0]["id"],
        "service_id": svcs[0]["id"],
        "start_time": slot_start.isoformat(),
    }
    first = await client.post("/api/v1/appointments", headers=idem_headers, json=body)
    second = await client.post("/api/v1/appointments", headers=idem_headers, json=body)
    assert first.status_code == 201
    assert second.status_code == 201
    assert first.json()["id"] == second.json()["id"]


@pytest.mark.integration
@pytest.mark.asyncio
async def test_redis_outage_recovery_and_concurrent_duplicate_message_lock(
    qa_env: tuple[AsyncClient, DatabaseSessionManager, FakeAsyncRedis],
) -> None:
    """Verify Redis failover -> recovery and distributed lock preventing duplicate LLM work."""
    client, db_manager, fake_redis = qa_env

    assert (await client.get("/api/v1/ready")).json()["status"] == "ready"
    fake_redis.fail = True
    assert (await client.get("/api/v1/ready")).json()["status"] == "degraded"
    fake_redis.fail = False
    assert (await client.get("/api/v1/ready")).json()["status"] == "ready"

    async with db_manager.create_session() as session:
        tenant = (
            await session.execute(select(Tenant).where(Tenant.slug == "nile-dental"))
        ).scalar_one()
        redis_mgr = RedisManager(redis_url="")
        redis_mgr._client = fake_redis  # type: ignore[assignment]
        await redis_mgr.ping()

        ext_msg_id = f"race-{uuid4().hex}"
        lock_key = f"omniclinic:idem:{tenant.id}:whatsapp:{ext_msg_id}"
        held_token = await redis_mgr.acquire_lock(lock_key, ttl_ms=30_000)
        assert held_token is not None

        mock_llm = MockLLMProvider()
        pipeline = SupportAIPipeline(
            settings=Settings(llm_provider="mock", gemini_api_key=""),
            primary_provider=mock_llm,
            fallback_provider=mock_llm,
            guardrail=InputGuardrail(),
            classifier=DialectAndIntentClassifier(),
            memory_manager=ConversationMemoryManager(),
        )
        engine = UnifiedMessageEngine(session=session, pipeline=pipeline, redis_manager=redis_mgr)
        with pytest.raises(ConflictError, match="already being processed"):
            await engine.process_inbound(
                NormalizedInboundMessage(
                    tenant_slug="nile-dental",
                    channel=ChannelType.WHATSAPP,
                    external_user_id="wa-race-user",
                    external_message_id=ext_msg_id,
                    text="Hello",
                )
            )
        await redis_mgr.release_lock(lock_key, held_token)
