"""End-to-end integration tests for FastAPI vertical slice, idempotency, and tenant isolation."""

import pytest
from httpx import AsyncClient

from app.core.constants import DialectCode
from app.database.session import DatabaseSessionManager
from app.repositories.tenant_repository import TenantRepository


@pytest.mark.asyncio
async def test_health_endpoint_returns_active_provider(api_client: AsyncClient) -> None:
    """Verify liveness probe succeeds and attaches correlation ID header."""
    response = await api_client.get("/api/v1/health")
    assert response.status_code == 200
    assert "X-Correlation-ID" in response.headers
    payload = response.json()
    assert payload["status"] == "ok"
    assert payload["components"][0]["detail"] == "active=mock"


@pytest.mark.asyncio
async def test_egyptian_arabic_order_tracking_and_idempotency(api_client: AsyncClient) -> None:
    """Verify full ar-EG vertical slice, tool trace, and duplicate message protection."""
    request_body = {
        "tenant_slug": "nile-mart",
        "channel": "web_chat",
        "external_user_id": "web-user-101",
        "external_message_id": "msg-ext-001",
        "customer_name": "Karim",
        "text": "لو سمحت فين الأوردر رقم ١٠٠١ دلوقتي؟",
    }

    first = await api_client.post("/api/v1/chat/messages", json=request_body)
    assert first.status_code == 201
    first_data = first.json()
    assert first_data["duplicate"] is False
    assert first_data["trace"]["dialect"] == "ar-EG"
    assert first_data["trace"]["intent"] == "order_status"
    assert first_data["trace"]["tool_calls"][0]["output"]["tracking_number"] == "EGY-EXP-88412"
    assert "EGY-EXP-88412" in first_data["reply_message"]["content"]

    duplicate = await api_client.post("/api/v1/chat/messages", json=request_body)
    assert duplicate.status_code == 201
    dup_data = duplicate.json()
    assert dup_data["duplicate"] is True
    assert dup_data["reply_message"]["id"] == first_data["reply_message"]["id"]

    traces_resp = await api_client.get(
        f"/api/v1/conversations/{first_data['conversation_id']}/traces?tenant_slug=nile-mart"
    )
    assert traces_resp.status_code == 200
    assert len(traces_resp.json()) == 1


@pytest.mark.asyncio
async def test_human_escalation_updates_status_and_creates_ticket(api_client: AsyncClient) -> None:
    """Verify explicit human handoff request creates escalation record."""
    resp = await api_client.post(
        "/api/v1/chat/messages",
        json={
            "tenant_slug": "nile-mart",
            "channel": "whatsapp",
            "external_user_id": "wa-user-99",
            "text": "عايز اكلم موظف خدمة العملاء فوراً",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["conversation_status"] == "escalated"
    assert data["escalation_id"] is not None
    assert data["trace"]["escalated"] is True

    detail = await api_client.get(
        f"/api/v1/conversations/{data['conversation_id']}?tenant_slug=nile-mart"
    )
    assert detail.status_code == 200
    assert len(detail.json()["escalations"]) == 1


@pytest.mark.asyncio
async def test_tenant_isolation_blocks_cross_tenant_conversation_access(
    api_client: AsyncClient,
    db_manager: DatabaseSessionManager,
) -> None:
    """Verify Tenant B cannot read conversations owned by Tenant A."""
    async with db_manager.create_session() as session:
        await TenantRepository(session).get_or_create(
            slug="other-store",
            name="Other Store",
            default_dialect=DialectCode.ENGLISH,
        )
        await session.commit()

    created = await api_client.post(
        "/api/v1/chat/messages",
        json={
            "tenant_slug": "nile-mart",
            "channel": "web_chat",
            "external_user_id": "private-customer",
            "text": "Hello, what are your shipping fees?",
        },
    )
    conv_id = created.json()["conversation_id"]

    cross_tenant = await api_client.get(
        f"/api/v1/conversations/{conv_id}?tenant_slug=other-store"
    )
    assert cross_tenant.status_code == 404
