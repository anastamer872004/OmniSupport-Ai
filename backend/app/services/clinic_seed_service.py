"""Idempotent seed service for NileSmile Dental Clinic (flagship Clinic Manager tenant)."""

import logging
import os
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    CLINIC_AGENT_TOOL_NAMES,
    AppointmentStatus,
    BusinessType,
    DialectCode,
    FollowUpStatus,
    FollowUpType,
    NotificationSeverity,
    WorkflowExecutionStatus,
)
from app.core.security import PasswordHasher
from app.core.timezone import TimezoneResolver
from app.models.appointment import Appointment
from app.models.automation import IntegrationConfig, WorkflowExecution, WorkflowRegistry
from app.models.business import BusinessProfile, Service, StaffAvailability, StaffMember
from app.models.crm import CustomerNote, FollowUp, Notification, Review
from app.models.tenant import Customer
from app.rag.clinic_seed_knowledge import ClinicKnowledgeSeedService
from app.rag.embeddings import DeterministicMultilingualEmbeddingProvider
from app.rag.protocols import EmbeddingProvider
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.auth_repository import AuthRepository
from app.repositories.automation_repository import AutomationRepository
from app.repositories.business_repository import BusinessRepository
from app.repositories.crm_repository import CRMRepository
from app.repositories.tenant_repository import TenantRepository
from app.services.clinic_seed_data import (
    SEED_CUSTOMERS,
    SEED_INTEGRATIONS,
    SEED_SERVICES,
    SEED_STAFF,
    SEED_USERS,
    WORKFLOW_SPECS,
)

logger = logging.getLogger(__name__)


class ClinicSeedService:
    """Provisions realistic NileSmile Dental Clinic demo data idempotently."""

    def __init__(
        self,
        session: AsyncSession,
        embedding_provider: EmbeddingProvider | None = None,
    ) -> None:
        self._session = session
        self._tenants = TenantRepository(session)
        self._auth = AuthRepository(session)
        self._business = BusinessRepository(session)
        self._appointments = AppointmentRepository(session)
        self._crm = CRMRepository(session)
        self._automation = AutomationRepository(session)
        self._embeddings = embedding_provider or DeterministicMultilingualEmbeddingProvider()

    async def seed_dental_clinic(self, tenant_slug: str = "nile-dental") -> UUID:
        """Idempotently seed NileSmile Dental Clinic tenant and all operational entities."""
        tenant = await self._tenants.get_or_create(
            slug=tenant_slug,
            name="NileSmile Dental Clinic",
            default_dialect=DialectCode.EGYPTIAN_ARABIC,
        )
        tenant.business_type = BusinessType.DENTAL_CLINIC.value

        await self._seed_users(tenant.id)
        await self._seed_profile(tenant.id)
        services = await self._seed_services(tenant.id)
        staff = await self._seed_staff(tenant.id)
        customers = await self._seed_customers(tenant.id)
        await self._seed_appointments_and_crm(tenant.id, customers, staff, services)
        await self._seed_workflows(tenant.id)
        await self._seed_integrations(tenant.id)
        await ClinicKnowledgeSeedService(self._session, self._embeddings).seed_corpus(tenant.id)
        await self._session.commit()
        logger.info("Seeded NileSmile Dental Clinic demo data for tenant '%s'.", tenant_slug)
        return tenant.id

    async def _seed_users(self, tenant_id: UUID) -> None:
        for email, full_name, password_env_var, role in SEED_USERS:
            pwd = os.environ.get(password_env_var, "").strip()
            if not pwd:
                continue
            if await self._auth.get_user_by_email(tenant_id, email) is None:
                await self._auth.create_user(
                    tenant_id=tenant_id,
                    email=email,
                    full_name=full_name,
                    password_hash=PasswordHasher.hash_password(pwd),
                    role=role.value,
                )

    async def _seed_profile(self, tenant_id: UUID) -> None:
        if await self._business.get_profile(tenant_id) is not None:
            return
        instructions = (
            "You are Noor, the AI Clinic Coordinator for NileSmile Dental Clinic. "
            "Reply naturally in the patient's dialect (Egyptian Arabic, MSA, or English). "
            "Help patients explore services, handle price objections with verified clinical "
            "value and 0% installments, check real-time doctor availability, book/reschedule/"
            "cancel appointments, and cite KB answers as [source:<slug>]. "
            "NEVER diagnose conditions or prescribe medication — escalate clinical questions."
        )
        self._session.add(
            BusinessProfile(
                tenant_id=tenant_id,
                business_type=BusinessType.DENTAL_CLINIC.value,
                display_name="NileSmile Dental Clinic",
                tagline="Modern Digital Dentistry & Cosmetic Care in Cairo",
                phone="+20 100 555 0199",
                email="care@nilesmile.clinic",
                address="18 Road 9, Maadi, Cairo & Medical Park Premier, New Cairo",
                timezone="Africa/Cairo",
                currency="EGP",
                google_review_url="https://g.page/r/nilesmile-dental-cairo/review",
                working_hours_json={
                    day: {"open": "10:00", "close": "21:00", "enabled": day != "friday"}
                    for day in (
                        "saturday",
                        "sunday",
                        "monday",
                        "tuesday",
                        "wednesday",
                        "thursday",
                        "friday",
                    )
                },
                booking_rules_json={
                    "min_notice_hours": 1,
                    "free_cancel_hours": 6,
                    "reminder_hours_before": 24,
                    "allow_same_day_booking": True,
                },
                ai_config_json={
                    "agent_name": "Noor — NileSmile AI Clinic Coordinator",
                    "personality": "Warm, empathetic, medically cautious, value-focused",
                    "supported_languages": ["ar-EG", "ar-MSA", "en"],
                    "system_instructions": instructions,
                    "business_context": (
                        "Premium multi-specialty dental clinic in Maadi & New Cairo."
                    ),
                    "enabled_tools": list(CLINIC_AGENT_TOOL_NAMES),
                    "escalation_confidence_threshold": 0.55,
                    "auto_escalate_clinical": True,
                    "llm_model_preference": "gemini-3.5-flash",
                },
                notification_settings_json={
                    "notify_on_booking": True,
                    "notify_on_cancellation": True,
                    "notify_on_escalation": True,
                    "notify_on_negative_review": True,
                    "daily_summary_hour": 21,
                },
            )
        )
        await self._session.flush()

    async def _seed_services(self, tenant_id: UUID) -> dict[str, Service]:
        result: dict[str, Service] = {}
        for code, name, name_ar, cat, desc, dur, price in SEED_SERVICES:
            existing = await self._business.get_service_by_code(tenant_id, code)
            if existing is None:
                existing = Service(
                    tenant_id=tenant_id,
                    code=code,
                    name=name,
                    name_ar=name_ar,
                    category=cat,
                    description=desc,
                    duration_minutes=dur,
                    price_egp=price,
                )
                self._session.add(existing)
                await self._session.flush()
            result[code] = existing
        return result

    async def _seed_staff(self, tenant_id: UUID) -> dict[str, StaffMember]:
        active_days = (0, 1, 2, 3, 5, 6)
        result: dict[str, StaffMember] = {}
        for code, name, name_ar, title, spec, phone, email, bio in SEED_STAFF:
            member = await self._business.get_staff_by_code(tenant_id, code)
            if member is None:
                member = StaffMember(
                    tenant_id=tenant_id,
                    code=code,
                    name=name,
                    name_ar=name_ar,
                    role_title=title,
                    specialty=spec,
                    phone=phone,
                    email=email,
                    bio=bio,
                )
                self._session.add(member)
                await self._session.flush()
                for day in active_days:
                    self._session.add(
                        StaffAvailability(
                            tenant_id=tenant_id,
                            staff_id=member.id,
                            day_of_week=day,
                            start_time="10:00",
                            end_time="20:00",
                            slot_duration_minutes=30,
                            is_active=True,
                        )
                    )
                await self._session.flush()
            result[code] = member
        return result

    async def _seed_customers(self, tenant_id: UUID) -> dict[str, Customer]:
        result: dict[str, Customer] = {}
        for ext_id, ch, name, phone, email, dialect, status in SEED_CUSTOMERS:
            existing = await self._crm.get_customer_by_external_id(tenant_id, ext_id)
            if existing is None:
                existing = Customer(
                    tenant_id=tenant_id,
                    channel=ch,
                    external_user_id=ext_id,
                    display_name=name,
                    phone=phone,
                    email=email,
                    preferred_dialect=dialect.value,
                    lifecycle_status=status.value,
                    preferences_json={"preferred_branch": "Maadi", "preferred_time": "evening"},
                    last_contacted_at=datetime.now(UTC) - timedelta(hours=3),
                )
                self._session.add(existing)
                await self._session.flush()
            result[ext_id] = existing
        return result

    async def _seed_appointments_and_crm(
        self,
        tenant_id: UUID,
        customers: dict[str, Customer],
        staff: dict[str, StaffMember],
        services: dict[str, Service],
    ) -> None:
        if await self._appointments.get_by_booking_code(tenant_id, "APT-1001") is not None:
            return
        tz = TimezoneResolver.resolve("Africa/Cairo")
        today = datetime.now(tz).date()
        workday = today if today.weekday() != 4 else today + timedelta(days=1)
        next_day = workday + timedelta(
            days=2 if (workday + timedelta(days=1)).weekday() == 4 else 1
        )
        past_day = workday - timedelta(days=3)

        def to_utc(d: date, hh: int) -> datetime:
            return datetime.combine(d, time(hh, 0), tzinfo=tz).astimezone(UTC)

        appts_spec = (
            (
                "APT-1001",
                "wa-201009998801",
                "DR-KARIM",
                "WHITE-ZOOM",
                to_utc(workday, 12),
                AppointmentStatus.CONFIRMED,
                "whatsapp",
                "Zoom whitening before wedding.",
            ),
            (
                "APT-1002",
                "wa-201009998802",
                "DR-NOURHAN",
                "CLEAN-SCALE",
                to_utc(workday, 14),
                AppointmentStatus.PENDING,
                "whatsapp",
                "6-month scaling & polishing.",
            ),
            (
                "APT-1003",
                "tg-884102",
                "DR-TAREK",
                "ENDO-ROOT",
                to_utc(next_day, 11),
                AppointmentStatus.CONFIRMED,
                "telegram",
                "Upper molar check.",
            ),
            (
                "APT-1004",
                "web-sarah-04",
                "DR-SALMA",
                "ORTHO-CONS",
                to_utc(next_day, 16),
                AppointmentStatus.CONFIRMED,
                "web_chat",
                "Clear aligners 3D scan.",
            ),
            (
                "APT-1005",
                "wa-201009998801",
                "DR-KARIM",
                "CONS-XRAY",
                to_utc(past_day, 15),
                AppointmentStatus.COMPLETED,
                "whatsapp",
                "Initial diagnostic exam.",
            ),
        )
        created: dict[str, Appointment] = {}
        for code, cust_k, doc_k, svc_k, start_dt, st, ch, note in appts_spec:
            svc = services[svc_k]
            row = Appointment(
                tenant_id=tenant_id,
                booking_code=code,
                customer_id=customers[cust_k].id,
                staff_id=staff[doc_k].id,
                service_id=svc.id,
                start_time=start_dt,
                end_time=start_dt + timedelta(minutes=svc.duration_minutes),
                status=st.value,
                price_egp=svc.price_egp,
                source_channel=ch,
                notes=note,
            )
            self._session.add(row)
            await self._session.flush()
            created[code] = row

        self._session.add_all(
            [
                CustomerNote(
                    tenant_id=tenant_id,
                    customer_id=customers["wa-201009998801"].id,
                    author_name="Dr. Karim El-Masry",
                    category="preference",
                    content="Prefers Maadi branch evening slots and ValU 0% installments.",
                ),
                CustomerNote(
                    tenant_id=tenant_id,
                    customer_id=customers["ms-991005"].id,
                    author_name="Noor AI Agent",
                    category="sales",
                    content="Asked about E-Max Veneer pricing; interested in 6-month ValU plan.",
                ),
                FollowUp(
                    tenant_id=tenant_id,
                    customer_id=customers["wa-201009998801"].id,
                    appointment_id=created["APT-1001"].id,
                    followup_type=FollowUpType.APPOINTMENT_REMINDER.value,
                    channel="whatsapp",
                    status=FollowUpStatus.SCHEDULED.value,
                    scheduled_at=datetime.now(UTC) + timedelta(hours=4),
                    message_content="تذكير بموعد تبييض الأسنان مع د. كريم المصري في فرع المعادي.",
                ),
                FollowUp(
                    tenant_id=tenant_id,
                    customer_id=customers["ms-991005"].id,
                    followup_type=FollowUpType.LEAD_FOLLOWUP.value,
                    channel="messenger",
                    status=FollowUpStatus.SCHEDULED.value,
                    scheduled_at=datetime.now(UTC) + timedelta(hours=6),
                    message_content="أهلاً رنا! تحبي نحجز استشارة الفينير مع د. كريم؟",
                ),
                FollowUp(
                    tenant_id=tenant_id,
                    customer_id=customers["wa-201009998806"].id,
                    followup_type=FollowUpType.LEAD_FOLLOWUP.value,
                    channel="whatsapp",
                    status=FollowUpStatus.FAILED.value,
                    scheduled_at=datetime.now(UTC) - timedelta(hours=2),
                    message_content="متابعة استفسارك عن زراعة الأسنان الألماني بضمان 10 سنين.",
                    attempts=1,
                    last_error="Outbound WhatsApp delivery disabled in dev mode",
                ),
                Review(
                    tenant_id=tenant_id,
                    customer_id=customers["wa-201009998801"].id,
                    appointment_id=created["APT-1005"].id,
                    rating=5,
                    comment="تعقيم ممتاز ود. كريم شرح كل الخطوات بهدوء وبدون أي ألم!",
                    google_review_sent=True,
                    staff_notified=False,
                ),
                Notification(
                    tenant_id=tenant_id,
                    category="new_booking",
                    title="New Booking APT-1001 — Laser Teeth Whitening",
                    message="Youssef El-Sherif booked Laser Teeth Whitening (4,500 EGP).",
                    severity=NotificationSeverity.INFO.value,
                ),
                Notification(
                    tenant_id=tenant_id,
                    category="lead_hot",
                    title="High-Value Veneer Lead — Rana Khaled",
                    message="Asked about 6-month 0% ValU plan for E-Max Veneers via Messenger.",
                    severity=NotificationSeverity.WARNING.value,
                ),
            ]
        )
        await self._session.flush()

    async def _seed_workflows(self, tenant_id: UUID) -> None:
        now = datetime.now(UTC)
        for idx, (key, name, cat, webhook, filename) in enumerate(WORKFLOW_SPECS):
            if await self._automation.get_workflow_by_key(tenant_id, key) is not None:
                continue
            wf = WorkflowRegistry(
                tenant_id=tenant_id,
                workflow_key=key,
                name=name,
                category=cat,
                description=f"Modular n8n automation for {name.split('—')[-1].strip()}.",
                webhook_path=webhook,
                json_filename=filename,
                is_active=True,
                config_json={"retry_max_tries": 3, "timeout_ms": 20000},
            )
            self._session.add(wf)
            await self._session.flush()
            failed = key == "09_lead_followup"
            self._session.add(
                WorkflowExecution(
                    tenant_id=tenant_id,
                    workflow_id=wf.id,
                    status=(
                        WorkflowExecutionStatus.FAILED.value
                        if failed
                        else WorkflowExecutionStatus.SUCCESS.value
                    ),
                    trigger_source="schedule" if idx in {7, 8, 15} else "webhook",
                    duration_ms=round(85.0 + idx * 14.5, 1),
                    error_message="Outbound delivery disabled in dev mode" if failed else None,
                    payload_json={"workflow_key": key, "tenant_slug": "nile-dental"},
                    started_at=now - timedelta(minutes=(idx + 1) * 18),
                    finished_at=now - timedelta(minutes=(idx + 1) * 18) + timedelta(seconds=1),
                )
            )
        await self._session.flush()

    async def _seed_integrations(self, tenant_id: UUID) -> None:
        for provider, label, cat, enabled, status_val, cfg in SEED_INTEGRATIONS:
            if await self._automation.get_integration_by_provider(tenant_id, provider) is None:
                self._session.add(
                    IntegrationConfig(
                        tenant_id=tenant_id,
                        provider=provider,
                        display_name=label,
                        category=cat,
                        is_enabled=enabled,
                        status=status_val,
                        config_json=cfg,
                    )
                )
        await self._session.flush()
