"""Production QA Verification Suite Part 2: AI edge cases, Security matrix, and Observability."""

import hashlib
import hmac
import json
import logging
import re
import time
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import pytest
import yaml  # type: ignore[import-untyped]
from httpx import AsyncClient
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app.ai.classifier import DialectAndIntentClassifier
from app.ai.clinic_tools import ClinicToolRegistryFactory
from app.ai.guardrails import InputGuardrail
from app.ai.memory import ConversationMemoryManager
from app.ai.pipeline import SupportAIPipeline
from app.ai.providers.gemini_provider import GeminiLLMProvider
from app.ai.providers.mock_provider import MockLLMProvider
from app.core.config import Settings
from app.core.constants import UserRole
from app.core.logging import JsonLogFormatter
from app.core.redis_client import DistributedRateLimiter
from app.core.security import AuthenticatedPrincipal, JWTTokenService
from app.database.base import Base
from app.database.session import DatabaseSessionManager
from app.models.tenant import Tenant
from app.observability.metrics import get_metrics
from app.observability.tracing import TracingConfigurator
from app.rag.embeddings import DeterministicMultilingualEmbeddingProvider
from app.rag.query_rewriter import ContextualQueryRewriter
from app.rag.reranker import CrossSignalReranker
from app.rag.retriever import HybridRAGRetriever
from app.repositories.knowledge_repository import KnowledgeRepository
from tests.fakes import FakeAsyncRedis
from tests.integration.qa_helpers import (
    QA_JWT_SECRET,
    REPO_ROOT,
    build_qa_environment,
    qa_auth_headers,
)


@pytest.fixture
async def qa_env(
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[tuple[AsyncClient, DatabaseSessionManager, FakeAsyncRedis]]:
    """Yield isolated two-tenant test app, DB manager, and mocked Redis."""
    async for env_tuple in build_qa_environment(monkeypatch):
        yield env_tuple


@pytest.mark.ai
@pytest.mark.asyncio
async def test_ai_empty_kb_and_empty_provider_response_fallback() -> None:
    """Verify empty KB retrieval abstains cleanly and empty LLM response falls back safely."""
    db_manager = DatabaseSessionManager("sqlite+aiosqlite:///:memory:")
    async with db_manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    embeddings = DeterministicMultilingualEmbeddingProvider()
    retriever = HybridRAGRetriever(embedding_provider=embeddings, reranker=CrossSignalReranker())

    async with db_manager.create_session() as session:
        empty_tenant = Tenant(slug="empty-clinic", name="Empty Clinic", default_dialect="en")
        session.add(empty_tenant)
        await session.commit()

        hits = await retriever.retrieve(
            repo=KnowledgeRepository(session),
            tenant_id=empty_tenant.id,
            query="What are your whitening prices?",
            top_k=3,
        )
        assert hits == []

        empty_stub = type(
            "Models",
            (),
            {
                "generate_content": lambda self, **kw: type(
                    "Resp", (), {"text": "   ", "usage_metadata": None}
                )()
            },
        )()
        gemini = GeminiLLMProvider(
            api_key="test-key",
            default_model="gemini-3.5-flash-lite",
            fallback_models=[],
            max_retries=0,
        )
        gemini._client = type("Client", (), {"models": empty_stub})()
        pipeline = SupportAIPipeline(
            settings=Settings(llm_provider="mock", gemini_api_key=""),
            primary_provider=gemini,
            fallback_provider=MockLLMProvider(),
            guardrail=InputGuardrail(),
            classifier=DialectAndIntentClassifier(),
            memory_manager=ConversationMemoryManager(),
            query_rewriter=ContextualQueryRewriter(),
            rag_retriever=retriever,
        )
        registry = ClinicToolRegistryFactory.build(session=session, rag_retriever=retriever)
        res = await pipeline.process(
            tenant_id=empty_tenant.id,
            customer_external_id="empty-user",
            user_text="What is your policy for international flights?",
            history_messages=[],
            tool_registry=registry,
            knowledge_repo=KnowledgeRepository(session),
        )
        assert res.trace.provider == "mock"
        assert res.trace.citations == []
        assert res.escalated is True
    await db_manager.close()


@pytest.mark.security
@pytest.mark.asyncio
async def test_security_expired_jwt_webhooks_sqli_and_rate_limit_bypass(
    qa_env: tuple[AsyncClient, DatabaseSessionManager, FakeAsyncRedis],
) -> None:
    """Test expired JWT, webhook spoofing, SQLi inputs, and rate-limit bucket integrity."""
    client, _db, _redis = qa_env
    headers = await qa_auth_headers(client)

    jwt_svc = JWTTokenService(secret=QA_JWT_SECRET, expire_minutes=1)
    principal = AuthenticatedPrincipal(
        user_id=uuid4(),
        tenant_id=uuid4(),
        tenant_slug="nile-dental",
        email="owner@nilesmile.clinic",
        full_name="Owner",
        role=UserRole.OWNER,
    )
    header_b64 = jwt_svc._b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    expired_payload = jwt_svc._b64url_encode(
        json.dumps(
            {
                "sub": str(principal.user_id),
                "tenant_id": str(principal.tenant_id),
                "tenant_slug": "nile-dental",
                "email": principal.email,
                "full_name": principal.full_name,
                "role": UserRole.OWNER.value,
                "iat": int(time.time()) - 7200,
                "exp": int(time.time()) - 3600,
            },
            separators=(",", ":"),
        ).encode()
    )
    sig = hmac.new(
        QA_JWT_SECRET.encode("utf-8"),
        f"{header_b64}.{expired_payload}".encode("ascii"),
        hashlib.sha256,
    ).digest()
    expired_token = f"{header_b64}.{expired_payload}.{jwt_svc._b64url_encode(sig)}"
    exp_resp = await client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {expired_token}"}
    )
    assert exp_resp.status_code == 401
    assert "expired" in exp_resp.json()["detail"].lower()

    raw_body = b'{"external_user_id":"u1","text":"hi"}'
    for ch in ("whatsapp", "telegram", "messenger", "api"):
        bad_wh = await client.post(
            f"/api/v1/webhooks/{ch}?tenant_slug=nile-dental",
            content=raw_body,
            headers={"Content-Type": "application/json"},
        )
        assert bad_wh.status_code == 401, f"Webhook {ch} accepted unsigned request"

    good_sig = "sha256=" + hmac.new(b"gen_qa_secret_123", raw_body, hashlib.sha256).hexdigest()
    good_wh = await client.post(
        "/api/v1/webhooks/api?tenant_slug=nile-dental",
        content=raw_body,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": good_sig},
    )
    assert good_wh.status_code == 200

    sqli_resp = await client.get(
        "/api/v1/customers?tenant_slug=nile-dental&search=' OR '1'='1'; DROP TABLE customers; --",
        headers=headers,
    )
    assert sqli_resp.status_code == 200
    still_customers = await client.get("/api/v1/customers?tenant_slug=nile-dental", headers=headers)
    assert still_customers.status_code == 200
    assert len(still_customers.json()) >= 1

    limiter = DistributedRateLimiter(max_requests=2, window_seconds=60)
    assert (await limiter.check("127.0.0.1")).allowed is True
    assert (await limiter.check("127.0.0.1")).allowed is True
    assert (await limiter.check("127.0.0.1")).allowed is False


@pytest.mark.integration
@pytest.mark.asyncio
async def test_observability_trace_propagation_pii_safety_and_dashboard_parity(
    qa_env: tuple[AsyncClient, DatabaseSessionManager, FakeAsyncRedis],
) -> None:
    """Verify OTel parent-child trace propagation, zero PII leakage, and Prom/Grafana parity."""
    client, _db, _redis = qa_env
    exporter = InMemorySpanExporter()
    provider = TracingConfigurator.configure(service_name="omniclinic-qa")
    provider.add_span_processor(SimpleSpanProcessor(exporter))

    pii_email = "patient.secret.qa@clinic.eg"
    pii_phone = "+201099887766"
    pii_nid = "29901011234567"

    captured_json_logs: list[str] = []

    class _ListHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            captured_json_logs.append(self.format(record))

    handler = _ListHandler()
    handler.setFormatter(JsonLogFormatter())
    root = logging.getLogger()
    root.addHandler(handler)
    try:
        resp = await client.post(
            "/api/v1/chat/messages",
            json={
                "tenant_slug": "nile-dental",
                "channel": "web_chat",
                "external_user_id": "pii-qa-user",
                "text": (
                    f"My email is {pii_email}, phone {pii_phone}, ID {pii_nid}. "
                    "What are your working hours?"
                ),
            },
        )
        assert resp.status_code == 201
        metrics_text = (await client.get("/metrics")).text
    finally:
        root.removeHandler(handler)

    spans = list(exporter.get_finished_spans())
    by_name = {s.name: s for s in spans}
    assert "http.post" in by_name
    assert "message_engine.process_inbound" in by_name
    assert "ai_pipeline.process" in by_name
    assert "rag.retrieve" in by_name

    root_trace_id = by_name["message_engine.process_inbound"].context.trace_id
    assert by_name["ai_pipeline.process"].context.trace_id == root_trace_id
    assert by_name["rag.retrieve"].context.trace_id == root_trace_id
    assert by_name["ai_pipeline.process"].parent is not None
    assert (
        by_name["ai_pipeline.process"].parent.span_id
        == by_name["message_engine.process_inbound"].context.span_id
    )

    joined_logs = "\n".join(captured_json_logs)
    span_dump = json.dumps([dict(s.attributes or {}) for s in spans])
    for secret_val in (pii_email, pii_phone, pii_nid):
        assert secret_val not in joined_logs
        assert secret_val not in span_dump
        assert secret_val not in metrics_text

    prom_bytes, _ = get_metrics().render_prometheus()
    exported_text = prom_bytes.decode("utf-8")
    alerts_path = REPO_ROOT / "infrastructure/observability/prometheus/alerts.yml"
    prom_cfg_path = REPO_ROOT / "infrastructure/observability/prometheus/prometheus.yml"
    dash_path = (
        REPO_ROOT
        / "infrastructure/observability/grafana/provisioning/dashboards/omniclinic_overview.json"
    )
    assert isinstance(yaml.safe_load(prom_cfg_path.read_text(encoding="utf-8")), dict)
    alerts_yaml = yaml.safe_load(alerts_path.read_text(encoding="utf-8"))
    dash_json: dict[str, Any] = json.loads(dash_path.read_text(encoding="utf-8"))

    metric_re = re.compile(r"\bomniclinic_[a-z0-9_]+")
    referenced_metrics: set[str] = set()
    for group in alerts_yaml["groups"]:
        for rule in group["rules"]:
            referenced_metrics.update(metric_re.findall(rule["expr"]))
    for panel in dash_json["panels"]:
        for target in panel["targets"]:
            referenced_metrics.update(metric_re.findall(target["expr"]))

    assert len(referenced_metrics) >= 10
    for metric_name in referenced_metrics:
        base_name = metric_name.removesuffix("_bucket").removesuffix("_total")
        assert base_name in exported_text, f"Dashboard/alert metric '{metric_name}' missing!"
