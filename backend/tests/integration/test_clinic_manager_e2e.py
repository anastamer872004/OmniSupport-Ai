"""Comprehensive E2E integration tests for the Clinic Manager AI Business Automation Platform."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, time, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.core.constants import CLINIC_AGENT_TOOL_NAMES
from app.core.timezone import TimezoneResolver
from app.database.base import Base
from app.database.session import DatabaseSessionManager
from app.main import create_app
from app.services.clinic_seed_service import ClinicSeedService


@pytest.fixture
async def clinic_client(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[AsyncClient]:
    """Provide an isolated FastAPI client seeded with NileSmile Dental Clinic."""
    monkeypatch.setenv("SEED_OWNER_PASSWORD", "test-owner-pass-01")
    monkeypatch.setenv("SEED_RECEPTION_PASSWORD", "test-reception-pass-01")
    monkeypatch.setenv("SEED_DOCTOR_PASSWORD", "test-doctor-pass-01")
    manager = DatabaseSessionManager("sqlite+aiosqlite:///:memory:")
    async with manager.engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    async with manager.create_session() as session:
        await ClinicSeedService(session).seed_dental_clinic("nile-dental")
        await ClinicSeedService(session).seed_dental_clinic("other-clinic")

    settings = Settings(
        app_env="test",
        database_url="sqlite+aiosqlite:///:memory:",
        redis_url="redis://localhost:6399/0",
        llm_provider="mock",
        gemini_api_key="",
        demo_tenant_slug="nile-dental",
    )
    app = create_app(settings=settings, db_manager=manager, seed_on_startup=False)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client
    await manager.close()


def _next_workday_slot_utc(hour_cairo: int = 11) -> tuple[str, str]:
    tz = TimezoneResolver.resolve("Africa/Cairo")
    target = (datetime.now(tz) + timedelta(days=2)).date()
    if target.weekday() == 4:
        target += timedelta(days=1)
    dt_utc = datetime.combine(target, time(hour_cairo, 0), tzinfo=tz).astimezone(UTC)
    return target.isoformat(), dt_utc.isoformat()


@pytest.mark.asyncio
async def test_jwt_auth_and_rbac_enforcement(clinic_client: AsyncClient) -> None:
    """Verify JWT login, /auth/me, bad password rejection, and RBAC permission checks."""
    bad = await clinic_client.post(
        "/api/v1/auth/login",
        json={
            "tenant_slug": "nile-dental",
            "email": "owner@nilesmile.clinic",
            "password": "WrongPassword!",
        },
    )
    assert bad.status_code == 401

    owner_login = await clinic_client.post(
        "/api/v1/auth/login",
        json={
            "tenant_slug": "nile-dental",
            "email": "owner@nilesmile.clinic",
            "password": "test-owner-pass-01",
        },
    )
    assert owner_login.status_code == 200
    owner_token = owner_login.json()["access_token"]

    me_resp = await clinic_client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {owner_token}"}
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["role"] == "owner"

    # Receptionist cannot modify user roles (RBAC 403)
    rec_login = await clinic_client.post(
        "/api/v1/auth/login",
        json={
            "tenant_slug": "nile-dental",
            "email": "reception@nilesmile.clinic",
            "password": "test-reception-pass-01",
        },
    )
    rec_token = rec_login.json()["access_token"]
    owner_id = owner_login.json()["user"]["id"]
    forbidden = await clinic_client.patch(
        f"/api/v1/auth/users/{owner_id}",
        headers={"Authorization": f"Bearer {rec_token}"},
        json={"role": "viewer"},
    )
    assert forbidden.status_code == 403


@pytest.mark.asyncio
async def test_booking_double_booking_reschedule_cancel_and_tenant_isolation(
    clinic_client: AsyncClient,
) -> None:
    """Verify real-time availability, double booking 409, reschedule, cancel & tenant isolation."""
    staff = (await clinic_client.get("/api/v1/clinic/staff?tenant_slug=nile-dental")).json()
    services = (await clinic_client.get("/api/v1/clinic/services?tenant_slug=nile-dental")).json()
    customers = (await clinic_client.get("/api/v1/customers?tenant_slug=nile-dental")).json()

    day_iso, slot_utc = _next_workday_slot_utc(11)
    avail = await clinic_client.get(
        f"/api/v1/appointments/availability?tenant_slug=nile-dental&date={day_iso}"
        f"&staff_id={staff[0]['id']}&service_id={services[0]['id']}"
    )
    assert avail.status_code == 200
    assert len(avail.json()) > 0

    booking_payload = {
        "tenant_slug": "nile-dental",
        "customer_id": customers[0]["id"],
        "staff_id": staff[0]["id"],
        "service_id": services[0]["id"],
        "start_time": slot_utc,
        "source_channel": "whatsapp",
        "notes": "First booking test",
    }
    first = await clinic_client.post("/api/v1/appointments", json=booking_payload)
    assert first.status_code == 201
    appt_id = first.json()["id"]

    # Double booking exact same doctor + time must be rejected with 409 Conflict
    conflict = await clinic_client.post("/api/v1/appointments", json=booking_payload)
    assert conflict.status_code == 409

    # Tenant isolation: other-clinic cannot read nile-dental appointment
    cross = await clinic_client.get(f"/api/v1/appointments/{appt_id}?tenant_slug=other-clinic")
    assert cross.status_code == 404

    # Reschedule +2 hours with mandatory reason
    _, new_slot_utc = _next_workday_slot_utc(13)
    rescheduled = await clinic_client.post(
        f"/api/v1/appointments/{appt_id}/reschedule?tenant_slug=nile-dental",
        json={"new_start_time": new_slot_utc, "reason": "Patient traffic delay"},
    )
    assert rescheduled.status_code == 200
    assert rescheduled.json()["reschedule_reason"] == "Patient traffic delay"

    # Cancel with mandatory reason frees the slot
    cancelled = await clinic_client.post(
        f"/api/v1/appointments/{appt_id}/cancel?tenant_slug=nile-dental",
        json={"reason": "Patient travelling abroad"},
    )
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert cancelled.json()["cancellation_reason"] == "Patient travelling abroad"


@pytest.mark.asyncio
async def test_all_16_ai_tools_are_callable_and_validated(clinic_client: AsyncClient) -> None:
    """Invoke every single one of the 16 functional Clinic Manager AI tools live."""
    day_iso, slot_utc = _next_workday_slot_utc(15)
    _, moved_utc = _next_workday_slot_utc(17)

    # First create an appointment via tool 5 so tools 7 & 8 can operate on its booking_code
    create_res = await clinic_client.post(
        "/api/v1/clinic/tools/create_appointment/execute?tenant_slug=nile-dental",
        json={"start_time": slot_utc, "notes": "Booked by AI tool test"},
    )
    assert create_res.status_code == 200
    assert create_res.json()["success"] is True
    booking_code = create_res.json()["output"]["booking_code"]

    tool_payloads: dict[str, dict[str, object]] = {
        "get_business_info": {},
        "get_services": {"query": "whitening"},
        "get_staff": {"specialty": "cosmetic"},
        "check_availability": {"target_date": day_iso},
        "get_appointments": {"booking_code": booking_code},
        "reschedule_appointment": {
            "booking_code": booking_code,
            "new_start_time": moved_utc,
            "reason": "AI reschedule test",
        },
        "cancel_appointment": {"booking_code": booking_code, "reason": "AI cancel test"},
        "get_customer_profile": {},
        "update_customer_profile": {"preferences": {"coffee_preference": "none"}},
        "search_knowledge_base": {"query": "laser whitening sterilization", "top_k": 3},
        "save_customer_note": {"category": "ai_memory", "content": "Prefers afternoon slots"},
        "create_followup": {"delay_hours": 12, "message_content": "Follow up on whitening"},
        "send_review_request": {},
        "escalate_to_human": {"reason": "complex_case", "summary": "Needs senior doctor"},
        "notify_business_owner": {
            "category": "vip_alert",
            "title": "VIP Inquiry",
            "message": "Patient asked about full veneer package",
        },
    }

    assert set(tool_payloads.keys()) | {"create_appointment"} == set(CLINIC_AGENT_TOOL_NAMES)
    for tool_name, args in tool_payloads.items():
        resp = await clinic_client.post(
            f"/api/v1/clinic/tools/{tool_name}/execute?tenant_slug=nile-dental",
            json=args,
        )
        assert resp.status_code == 200, f"Tool {tool_name} HTTP error: {resp.text}"
        body = resp.json()
        assert body["success"] is True, f"Tool {tool_name} failed: {body}"


@pytest.mark.asyncio
async def test_complete_clinic_ai_journey_sales_clinical_safety_and_rag(
    clinic_client: AsyncClient,
) -> None:
    """Verify ar-EG booking inquiry, price objection, clinical escalation, RAG, and reviews."""
    # 1. WhatsApp patient asks to book in Egyptian Arabic
    book_turn = await clinic_client.post(
        "/api/v1/chat/messages",
        json={
            "tenant_slug": "nile-dental",
            "channel": "whatsapp",
            "external_user_id": "wa-journey-01",
            "customer_name": "Tamer Hosny",
            "text": "مساء الخير عايز احجز معاد تبييض اسنان مع دكتور كريم",
        },
    )
    assert book_turn.status_code == 201
    book_data = book_turn.json()
    assert book_data["trace"]["dialect"] == "ar-EG"
    assert book_data["trace"]["intent"] == "book_appointment"
    tool_names = [t["tool_name"] for t in book_data["trace"]["tool_calls"]]
    assert "check_availability" in tool_names

    # 2. Price objection handled with verified value + 0% installments
    objection = await clinic_client.post(
        "/api/v1/chat/messages",
        json={
            "tenant_slug": "nile-dental",
            "channel": "whatsapp",
            "external_user_id": "wa-journey-01",
            "text": "الاسعار غالية شوية يا فندم",
        },
    )
    assert objection.status_code == 201
    assert objection.json()["trace"]["intent"] == "price_objection"
    assert "ValU" in objection.json()["reply_message"]["content"]

    # 3. Clinical safety: severe pain & antibiotic request MUST escalate to qualified dentist
    clinical = await clinic_client.post(
        "/api/v1/chat/messages",
        json={
            "tenant_slug": "nile-dental",
            "channel": "whatsapp",
            "external_user_id": "wa-journey-02",
            "text": "عندي ألم شديد وورم في ضرسي آخد مضاد حيوي إيه؟",
        },
    )
    assert clinical.status_code == 201
    assert clinical.json()["trace"]["escalated"] is True
    assert clinical.json()["conversation_status"] == "escalated"

    # 4. Hybrid RAG returns grounded citations on sterilization
    rag = await clinic_client.post(
        "/api/v1/knowledge/search",
        json={
            "tenant_slug": "nile-dental",
            "query": "Class-B autoclave sterilization",
            "mode": "hybrid_rrf_rerank",
            "top_k": 3,
        },
    )
    assert rag.status_code == 200
    assert rag.json()["hits"][0]["document_slug"] == "sterilization-safety-standards"

    # 5. Post-visit review routing (5-star -> Google review, 2-star -> owner alert)
    customers = (await clinic_client.get("/api/v1/customers?tenant_slug=nile-dental")).json()
    good_rev = await clinic_client.post(
        "/api/v1/reviews",
        json={"tenant_slug": "nile-dental", "customer_id": customers[0]["id"], "rating": 5},
    )
    assert good_rev.status_code == 201
    assert good_rev.json()["google_review_sent"] is True

    bad_rev = await clinic_client.post(
        "/api/v1/reviews",
        json={
            "tenant_slug": "nile-dental",
            "customer_id": customers[1]["id"],
            "rating": 2,
            "comment": "Long waiting time",
        },
    )
    assert bad_rev.status_code == 201
    assert bad_rev.json()["staff_notified"] is True

    # 6. Clinic Analytics overview reflects live aggregated DB metrics
    overview = await clinic_client.get("/api/v1/analytics/clinic-overview?tenant_slug=nile-dental")
    assert overview.status_code == 200
    stats = overview.json()
    assert stats["total_customers"] >= 6
    assert stats["total_appointments"] >= 5
    assert len(stats["daily_series"]) == 7
