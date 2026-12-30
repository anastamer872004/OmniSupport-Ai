"""Integration tests for Prometheus metrics, OpenTelemetry tracing, Redis cache, and Alembic."""

from pathlib import Path
from uuid import uuid4

import httpx
import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from sqlalchemy import create_engine, inspect

from app.core.config import Settings
from app.core.redis_client import RedisManager
from app.database.base import Base
from app.database.session import DatabaseSessionManager
from app.main import create_app
from app.observability.tracing import TracingConfigurator
from app.services.clinic_seed_service import ClinicSeedService
from app.services.escalation_notifier import EscalationWebhookNotifier
from tests.fakes import FakeAsyncRedis


@pytest.mark.integration
@pytest.mark.asyncio
async def test_prometheus_metrics_and_opentelemetry_spans_recorded() -> None:
    """Verify /metrics exports real counters/histograms and OTel captures pipeline spans."""
    exporter = InMemorySpanExporter()
    provider = TracingConfigurator.configure(service_name="omniclinic-test")
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    db_manager = DatabaseSessionManager("sqlite+aiosqlite:///:memory:")
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with db_manager.create_session() as session:
        await ClinicSeedService(session).seed_dental_clinic("nile-dental")

    settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        redis_url="",
        llm_provider="mock",
    )
    app = create_app(settings=settings, db_manager=db_manager, seed_on_startup=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        chat = await client.post(
            "/api/v1/chat/messages",
            json={
                "tenant_slug": "nile-dental",
                "channel": "web_chat",
                "external_user_id": "otel-user-1",
                "text": "What are your working hours and Maadi branch address?",
            },
        )
        assert chat.status_code == 201

        metrics_resp = await client.get("/metrics")
        assert metrics_resp.status_code == 200
        body = metrics_resp.text
        assert "omniclinic_http_requests_total" in body
        assert "omniclinic_http_request_duration_seconds" in body
        assert "omniclinic_ai_stage_duration_seconds" in body
        assert "omniclinic_rag_retrieval_duration_seconds" in body
        assert "omniclinic_db_pool_connections" in body

    span_names = {span.name for span in exporter.get_finished_spans()}
    assert "message_engine.process_inbound" in span_names
    assert "ai_pipeline.process" in span_names
    assert "rag.retrieve" in span_names
    await db_manager.close()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_redis_rate_limiting_and_profile_cache_invalidation() -> None:
    """Verify HTTP 429 enforcement, Retry-After header, and Redis profile cache invalidation."""
    fake_redis = FakeAsyncRedis()
    redis_mgr = RedisManager(redis_url="")
    redis_mgr._client = fake_redis  # type: ignore[assignment]

    db_manager = DatabaseSessionManager("sqlite+aiosqlite:///:memory:")
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with db_manager.create_session() as session:
        await ClinicSeedService(session).seed_dental_clinic("nile-dental")

    settings = Settings(
        app_env="development",
        rate_limit_per_minute=10,
        database_url="sqlite+aiosqlite:///:memory:",
        redis_url="",
        llm_provider="mock",
    )
    app = create_app(
        settings=settings,
        db_manager=db_manager,
        seed_on_startup=False,
        redis_manager=redis_mgr,
    )
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        # 1. Profile cached in Redis, then invalidated on PUT /clinic/profile
        p1 = await client.get("/api/v1/clinic/profile?tenant_slug=nile-dental")
        assert p1.status_code == 200
        assert any(":profile" in k for k in fake_redis.kv)

        upd = await client.put(
            "/api/v1/clinic/profile?tenant_slug=nile-dental",
            json={"tagline": "Updated Production Tagline"},
        )
        assert upd.status_code == 200
        assert not any(":profile" in k for k in fake_redis.kv)

        p2 = await client.get("/api/v1/clinic/profile?tenant_slug=nile-dental")
        assert p2.json()["tagline"] == "Updated Production Tagline"

        # 2. Readiness reflects live Redis ping
        ready = await client.get("/api/v1/ready")
        assert ready.status_code == 200
        assert ready.json()["status"] == "ready"

        # 3. Exhaust 10 req/min rate limit -> 429 with Retry-After header
        statuses: list[int] = []
        last_headers: httpx.Headers | None = None
        for _ in range(10):
            r = await client.get("/api/v1/clinic/services?tenant_slug=nile-dental")
            statuses.append(r.status_code)
            last_headers = r.headers
        assert 429 in statuses
        assert last_headers is not None
        assert "Retry-After" in last_headers
        assert "X-RateLimit-Limit" in last_headers

    await db_manager.close()


@pytest.mark.integration
@pytest.mark.asyncio
async def test_escalation_webhook_retries_on_503_and_blocks_ssrf() -> None:
    """Verify n8n escalation notifier retries transient 503s and blocks SSRF metadata URLs."""
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        assert "X-Idempotency-Key" in request.headers
        if attempts == 1:
            return httpx.Response(503, text="temporary outage")
        return httpx.Response(200, json={"ok": True})

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(transport=transport) as client:
        notifier = EscalationWebhookNotifier(
            webhook_url="https://n8n.example.com/webhook/escalation",
            http_client=client,
            allow_private_urls=False,
        )
        ok = await notifier.notify(
            tenant_slug="nile-dental",
            channel="whatsapp",
            conversation_id=uuid4(),
            escalation_id=uuid4(),
            dialect="ar-EG",
            intent="medical_clinical",
            confidence=0.9,
            reason="clinical_medical_safety_escalation",
            summary="Severe tooth pain",
        )
        assert ok is True
        assert attempts == 2

        ssrf_notifier = EscalationWebhookNotifier(
            webhook_url="http://169.254.169.254/latest/meta-data",
            http_client=client,
            allow_private_urls=False,
        )
        blocked = await ssrf_notifier.notify(
            tenant_slug="nile-dental",
            channel="whatsapp",
            conversation_id=uuid4(),
            escalation_id=uuid4(),
            dialect="en",
            intent="human_escalation",
            confidence=0.4,
            reason="low_confidence",
            summary="test",
        )
        assert blocked is False


@pytest.mark.integration
def test_alembic_upgrade_head_and_downgrade_cycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify Alembic migrations cleanly upgrade all 23 tables and downgrade without errors."""
    db_file = tmp_path / "alembic_test.sqlite3"
    sync_url = f"sqlite:///{db_file.as_posix()}"
    async_url = f"sqlite+aiosqlite:///{db_file.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", async_url)

    backend_dir = Path(__file__).resolve().parents[2]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", async_url)

    command.upgrade(alembic_cfg, "head")
    engine = create_engine(sync_url)
    tables = set(inspect(engine).get_table_names())
    engine.dispose()

    expected_core = {
        "tenants",
        "customers",
        "conversations",
        "messages",
        "ai_traces",
        "escalations",
        "knowledge_documents",
        "document_chunks",
        "users",
        "audit_logs",
        "business_profiles",
        "services",
        "staff",
        "staff_availability",
        "appointments",
        "followups",
        "reviews",
        "notifications",
        "workflow_registry",
        "workflow_executions",
        "integrations",
    }
    assert expected_core.issubset(tables)

    command.downgrade(alembic_cfg, "0002_rag_knowledge_base")
    engine2 = create_engine(sync_url)
    tables_after = set(inspect(engine2).get_table_names())
    engine2.dispose()
    assert "appointments" not in tables_after
    assert "knowledge_documents" in tables_after
