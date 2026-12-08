"""CRM profile, notes, follow-ups, reviews, escalation, and owner alert AI tools (9-10, 12-16)."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import (
    ChannelType,
    CustomerLifecycleStatus,
    FollowUpStatus,
    FollowUpType,
    NotificationSeverity,
)
from app.models.crm import CustomerNote, FollowUp, Notification
from app.repositories.business_repository import BusinessRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.crm_repository import CRMRepository
from app.services.appointment_service import AppointmentService


class UpdateCustomerProfileArgs(BaseModel):
    """Validated CRM customer profile update arguments."""

    display_name: str | None = Field(default=None, max_length=128)
    phone: str | None = Field(default=None, max_length=32)
    email: str | None = Field(default=None, max_length=160)
    lifecycle_status: CustomerLifecycleStatus | None = None
    preferences: dict[str, Any] | None = None
    opt_out_followups: bool | None = None


class SaveCustomerNoteArgs(BaseModel):
    """Validated CRM note arguments."""

    category: str = Field(default="ai_memory", max_length=48)
    content: str = Field(min_length=2, max_length=1000)


class CreateFollowUpArgs(BaseModel):
    """Validated automated follow-up scheduling arguments."""

    followup_type: FollowUpType = FollowUpType.LEAD_FOLLOWUP
    delay_hours: int = Field(default=24, ge=0, le=720)
    message_content: str = Field(min_length=3, max_length=1000)
    appointment_id: UUID | None = None


class SendReviewRequestArgs(BaseModel):
    """Validated post-visit review request arguments."""

    appointment_id: UUID | None = None
    custom_message: str | None = Field(default=None, max_length=600)


class EscalateToHumanArgs(BaseModel):
    """Validated human handoff escalation arguments."""

    reason: str = Field(min_length=3, max_length=256)
    summary: str = Field(min_length=3, max_length=1000)
    conversation_id: UUID | None = None


class NotifyOwnerArgs(BaseModel):
    """Validated business owner notification arguments."""

    category: str = Field(default="ai_alert", max_length=48)
    title: str = Field(min_length=3, max_length=180)
    message: str = Field(min_length=3, max_length=1000)
    severity: NotificationSeverity = NotificationSeverity.INFO


class GetCustomerProfileTool:
    """Tool 9: Fetch persistent patient CRM profile, preferences, notes, and history."""

    def __init__(self, session: AsyncSession) -> None:
        self._crm = CRMRepository(session)
        self._appointments = AppointmentService(session)

    @property
    def name(self) -> str:
        return "get_customer_profile"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        customer = await self._crm.get_customer_by_external_id(tenant_id, customer_external_id)
        if customer is None:
            return {"found": False, "external_user_id": customer_external_id}

        notes = await self._crm.list_notes(tenant_id, customer.id)
        appts = await self._appointments.list_enriched(tenant_id, customer_id=customer.id)
        return {
            "found": True,
            "customer_id": str(customer.id),
            "display_name": customer.display_name,
            "phone": customer.phone,
            "email": customer.email,
            "channel": customer.channel,
            "preferred_dialect": customer.preferred_dialect,
            "lifecycle_status": customer.lifecycle_status,
            "preferences": customer.preferences_json,
            "opt_out_followups": customer.opt_out_followups,
            "recent_notes": [n.content for n in notes[:5]],
            "appointment_count": len(appts),
            "upcoming_bookings": [
                {
                    "booking_code": a.booking_code,
                    "service": a.service_name,
                    "status": a.status.value,
                }
                for a in appts[:5]
            ],
        }


class UpdateCustomerProfileTool:
    """Tool 10: Update customer name, phone, email, preferences, or lifecycle segment."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._crm = CRMRepository(session)

    @property
    def name(self) -> str:
        return "update_customer_profile"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = UpdateCustomerProfileArgs.model_validate(arguments)
        customer = await self._crm.get_customer_by_external_id(tenant_id, customer_external_id)
        if customer is None:
            return {"updated": False, "error": "customer_not_found"}

        if parsed.display_name is not None:
            customer.display_name = parsed.display_name.strip()
        if parsed.phone is not None:
            customer.phone = parsed.phone.strip()
        if parsed.email is not None:
            customer.email = parsed.email.strip()
        if parsed.lifecycle_status is not None:
            customer.lifecycle_status = parsed.lifecycle_status.value
        if parsed.preferences is not None:
            customer.preferences_json = {**customer.preferences_json, **parsed.preferences}
        if parsed.opt_out_followups is not None:
            customer.opt_out_followups = parsed.opt_out_followups

        await self._session.flush()
        return {
            "updated": True,
            "customer_id": str(customer.id),
            "display_name": customer.display_name,
            "lifecycle_status": customer.lifecycle_status,
        }


class SaveCustomerNoteTool:
    """Tool 12: Persist a structured CRM memory note for future conversations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._crm = CRMRepository(session)

    @property
    def name(self) -> str:
        return "save_customer_note"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = SaveCustomerNoteArgs.model_validate(arguments)
        customer = await self._crm.get_customer_by_external_id(tenant_id, customer_external_id)
        if customer is None:
            return {"saved": False, "error": "customer_not_found"}

        note = await self._crm.add_note(
            CustomerNote(
                tenant_id=tenant_id,
                customer_id=customer.id,
                author_name="AI Clinic Coordinator",
                category=parsed.category,
                content=parsed.content.strip(),
            )
        )
        await self._session.flush()
        return {"saved": True, "note_id": str(note.id), "category": note.category}


class CreateFollowUpTool:
    """Tool 13: Schedule an automated reminder or lead follow-up respecting opt-out."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._crm = CRMRepository(session)

    @property
    def name(self) -> str:
        return "create_followup"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = CreateFollowUpArgs.model_validate(arguments)
        customer = await self._crm.get_customer_by_external_id(tenant_id, customer_external_id)
        if customer is None:
            return {"scheduled": False, "error": "customer_not_found"}
        if customer.opt_out_followups:
            return {"scheduled": False, "reason": "customer_opted_out"}

        run_at = datetime.now(UTC) + timedelta(hours=parsed.delay_hours)
        row = await self._crm.create_followup(
            FollowUp(
                tenant_id=tenant_id,
                customer_id=customer.id,
                appointment_id=parsed.appointment_id,
                followup_type=parsed.followup_type.value,
                channel=ChannelType(customer.channel).value,
                status=FollowUpStatus.SCHEDULED.value,
                scheduled_at=run_at,
                message_content=parsed.message_content.strip(),
            )
        )
        await self._session.flush()
        return {
            "scheduled": True,
            "followup_id": str(row.id),
            "scheduled_at": row.scheduled_at.isoformat(),
            "followup_type": row.followup_type,
        }


class SendReviewRequestTool:
    """Tool 14: Queue a post-visit rating request & Google Review link."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._crm = CRMRepository(session)
        self._business = BusinessRepository(session)

    @property
    def name(self) -> str:
        return "send_review_request"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = SendReviewRequestArgs.model_validate(arguments)
        customer = await self._crm.get_customer_by_external_id(tenant_id, customer_external_id)
        if customer is None:
            return {"queued": False, "error": "customer_not_found"}

        profile = await self._business.get_profile(tenant_id)
        review_url = (profile.google_review_url if profile else None) or "https://g.page/r/review"
        msg = parsed.custom_message or (
            f"شكراً لزيارتك! يسعدنا تشارك تقييمك لتجربتك معنا على Google: {review_url}"
        )
        row = await self._crm.create_followup(
            FollowUp(
                tenant_id=tenant_id,
                customer_id=customer.id,
                appointment_id=parsed.appointment_id,
                followup_type=FollowUpType.REVIEW_REQUEST.value,
                channel=customer.channel,
                status=FollowUpStatus.SCHEDULED.value,
                scheduled_at=datetime.now(UTC),
                message_content=msg,
            )
        )
        await self._session.flush()
        return {"queued": True, "followup_id": str(row.id), "google_review_url": review_url}


class EscalateToHumanTool:
    """Tool 15: Create a human handoff ticket and alert reception/clinical staff."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._conversations = ConversationRepository(session)
        self._crm = CRMRepository(session)

    @property
    def name(self) -> str:
        return "escalate_to_human"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = EscalateToHumanArgs.model_validate(arguments)
        conv_id = parsed.conversation_id
        if conv_id is None:
            customer = await self._crm.get_customer_by_external_id(tenant_id, customer_external_id)
            if customer is not None:
                conv = await self._conversations.get_latest_open(
                    tenant_id, customer.id, ChannelType(customer.channel)
                )
                if conv is not None:
                    conv_id = conv.id

        escalation_id: str | None = None
        if conv_id is not None:
            esc = await self._conversations.create_escalation(
                tenant_id=tenant_id,
                conversation_id=conv_id,
                reason=parsed.reason,
                confidence_score=0.5,
                summary=parsed.summary,
            )
            escalation_id = str(esc.id)

        await self._crm.create_notification(
            Notification(
                tenant_id=tenant_id,
                category="human_escalation",
                title=f"Human Handoff Required — {parsed.reason}",
                message=parsed.summary,
                severity=NotificationSeverity.CRITICAL.value,
                metadata_json={"customer_external_id": customer_external_id},
            )
        )
        await self._session.flush()
        return {"escalated": True, "escalation_id": escalation_id, "reason": parsed.reason}


class NotifyBusinessOwnerTool:
    """Tool 16: Send a structured notification to the clinic/business owner dashboard."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._crm = CRMRepository(session)

    @property
    def name(self) -> str:
        return "notify_business_owner"

    async def execute(
        self, tenant_id: UUID, customer_external_id: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        parsed = NotifyOwnerArgs.model_validate(arguments)
        row = await self._crm.create_notification(
            Notification(
                tenant_id=tenant_id,
                category=parsed.category,
                title=parsed.title,
                message=parsed.message,
                severity=parsed.severity.value,
                metadata_json={"customer_external_id": customer_external_id},
            )
        )
        await self._session.flush()
        return {"notified": True, "notification_id": str(row.id), "severity": row.severity}
