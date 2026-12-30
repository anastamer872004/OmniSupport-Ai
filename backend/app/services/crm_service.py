"""Customer CRM, persistent memory notes, automated follow-ups, and reviews service."""

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import FollowUpStatus, FollowUpType, NotificationSeverity
from app.core.exceptions import ResourceNotFoundError
from app.models.crm import CustomerNote, FollowUp, Notification, Review
from app.models.tenant import Customer
from app.repositories.appointment_repository import AppointmentRepository
from app.repositories.business_repository import BusinessRepository
from app.repositories.conversation_repository import ConversationRepository
from app.repositories.crm_repository import CRMRepository
from app.schemas.conversation import ConversationSummaryDTO
from app.schemas.crm import (
    CustomerCreateRequest,
    CustomerDetailDTO,
    CustomerNoteCreateRequest,
    CustomerNoteDTO,
    CustomerSummaryDTO,
    CustomerUpdateRequest,
    FollowUpCreateRequest,
    FollowUpDTO,
    ReviewCreateRequest,
    ReviewDTO,
)
from app.services.appointment_service import AppointmentService


class CRMService:
    """Manages 360-degree customer profiles, notes, follow-ups, reviews, and alerts."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self._crm = CRMRepository(session)
        self._business = BusinessRepository(session)
        self._conversations = ConversationRepository(session)
        self._appointment_repo = AppointmentRepository(session)
        self._appointments = AppointmentService(session)

    async def list_customers(
        self,
        tenant_id: UUID,
        search: str | None = None,
        lifecycle_status: str | None = None,
    ) -> list[CustomerSummaryDTO]:
        """List filtered customer profiles with appointment counts."""
        customers = await self._crm.list_customers(
            tenant_id=tenant_id, search=search, lifecycle_status=lifecycle_status
        )
        all_appts = await self._appointment_repo.list_appointments(tenant_id=tenant_id)
        counts: dict[UUID, int] = {}
        for appt in all_appts:
            counts[appt.customer_id] = counts.get(appt.customer_id, 0) + 1

        return [
            CustomerSummaryDTO(
                **CustomerSummaryDTO.model_validate(c).model_dump(exclude={"appointment_count"}),
                appointment_count=counts.get(c.id, 0),
            )
            for c in customers
        ]

    async def create_customer(self, tenant_id: UUID, payload: CustomerCreateRequest) -> Customer:
        """Create a new CRM customer profile isolated to tenant."""
        ext_id = (
            payload.external_user_id
            or payload.phone
            or f"crm-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
        )
        customer = Customer(
            tenant_id=tenant_id,
            channel=payload.channel.value,
            external_user_id=ext_id,
            display_name=payload.display_name.strip(),
            phone=payload.phone,
            email=payload.email,
            preferred_dialect=payload.preferred_dialect.value,
            lifecycle_status=payload.lifecycle_status.value,
            preferences_json=payload.preferences_json,
            last_contacted_at=datetime.now(UTC),
        )
        self._session.add(customer)
        await self._session.commit()
        await self._session.refresh(customer)
        return customer

    async def get_customer_detail(self, tenant_id: UUID, customer_id: UUID) -> CustomerDetailDTO:
        """Assemble full 360° patient profile with bookings, threads, notes, and follow-ups."""
        customer = await self._crm.get_customer_by_id(tenant_id, customer_id)
        if customer is None:
            raise ResourceNotFoundError(f"Customer '{customer_id}' was not found.")

        appts = await self._appointments.list_enriched(tenant_id=tenant_id, customer_id=customer_id)
        all_convs = await self._conversations.list_by_tenant(tenant_id=tenant_id, limit=200)
        cust_convs = [c for c in all_convs if c.customer_id == customer_id]
        notes = await self._crm.list_notes(tenant_id, customer_id)
        followups = await self._crm.list_followups(tenant_id, customer_id=customer_id)
        reviews = await self._crm.list_reviews(tenant_id, customer_id=customer_id)

        name = customer.display_name or customer.external_user_id
        base = CustomerSummaryDTO.model_validate(customer)
        return CustomerDetailDTO(
            **base.model_dump(exclude={"appointment_count"}),
            appointment_count=len(appts),
            appointments=appts,
            conversations=[ConversationSummaryDTO.model_validate(c) for c in cust_convs],
            notes=[CustomerNoteDTO.model_validate(n) for n in notes],
            followups=[self._followup_to_dto(f, name) for f in followups],
            reviews=[self._review_to_dto(r, name) for r in reviews],
        )

    async def update_customer(
        self, tenant_id: UUID, customer_id: UUID, payload: CustomerUpdateRequest
    ) -> Customer:
        """Update CRM fields, segmentation, preferences, and follow-up opt-out."""
        customer = await self._crm.get_customer_by_id(tenant_id, customer_id)
        if customer is None:
            raise ResourceNotFoundError(f"Customer '{customer_id}' was not found.")

        if payload.display_name is not None:
            customer.display_name = payload.display_name.strip()
        if payload.phone is not None:
            customer.phone = payload.phone
        if payload.email is not None:
            customer.email = payload.email
        if payload.preferred_dialect is not None:
            customer.preferred_dialect = payload.preferred_dialect.value
        if payload.lifecycle_status is not None:
            customer.lifecycle_status = payload.lifecycle_status.value
        if payload.preferences_json is not None:
            customer.preferences_json = {**customer.preferences_json, **payload.preferences_json}
        if payload.opt_out_followups is not None:
            customer.opt_out_followups = payload.opt_out_followups

        await self._session.commit()
        return customer

    async def add_note(
        self, tenant_id: UUID, customer_id: UUID, payload: CustomerNoteCreateRequest
    ) -> CustomerNote:
        """Attach a staff or AI note to a customer profile."""
        customer = await self._crm.get_customer_by_id(tenant_id, customer_id)
        if customer is None:
            raise ResourceNotFoundError(f"Customer '{customer_id}' was not found.")

        note = await self._crm.add_note(
            CustomerNote(
                tenant_id=tenant_id,
                customer_id=customer_id,
                author_name=payload.author_name,
                category=payload.category,
                content=payload.content.strip(),
            )
        )
        await self._session.commit()
        return note

    async def create_followup(self, tenant_id: UUID, payload: FollowUpCreateRequest) -> FollowUpDTO:
        """Schedule a follow-up task while respecting customer opt-out preferences."""
        customer = await self._crm.get_customer_by_id(tenant_id, payload.customer_id)
        if customer is None:
            raise ResourceNotFoundError(f"Customer '{payload.customer_id}' was not found.")

        status_val = (
            FollowUpStatus.CANCELLED.value
            if customer.opt_out_followups
            else FollowUpStatus.SCHEDULED.value
        )
        scheduled_utc = (
            payload.scheduled_at.replace(tzinfo=UTC)
            if payload.scheduled_at.tzinfo is None
            else payload.scheduled_at.astimezone(UTC)
        )
        row = await self._crm.create_followup(
            FollowUp(
                tenant_id=tenant_id,
                customer_id=customer.id,
                appointment_id=payload.appointment_id,
                followup_type=payload.followup_type.value,
                channel=payload.channel.value,
                status=status_val,
                scheduled_at=scheduled_utc,
                message_content=payload.message_content.strip(),
            )
        )
        await self._session.commit()
        return self._followup_to_dto(row, customer.display_name or customer.external_user_id)

    async def list_followups(self, tenant_id: UUID, status: str | None = None) -> list[FollowUpDTO]:
        """List follow-ups enriched with customer display names using batch lookup."""
        rows = await self._crm.list_followups(tenant_id, status=status)
        if not rows:
            return []
        customers = {c.id: c for c in await self._crm.list_customers(tenant_id, limit=500)}
        output: list[FollowUpDTO] = []
        for row in rows:
            cust = customers.get(row.customer_id)
            name = (cust.display_name or cust.external_user_id) if cust else "Unknown"
            output.append(self._followup_to_dto(row, name))
        return output

    async def retry_or_execute_followup(self, tenant_id: UUID, followup_id: UUID) -> FollowUpDTO:
        """Execute or retry a follow-up item and mark completed."""
        row = await self._crm.get_followup_by_id(tenant_id, followup_id)
        if row is None:
            raise ResourceNotFoundError(f"Follow-up '{followup_id}' was not found.")
        customer = await self._crm.get_customer_by_id(tenant_id, row.customer_id)
        row.attempts += 1
        if customer and customer.opt_out_followups:
            row.status = FollowUpStatus.CANCELLED.value
            row.last_error = "Customer opted out of follow-ups."
        else:
            row.status = FollowUpStatus.COMPLETED.value
            row.completed_at = datetime.now(UTC)
            row.last_error = None
        await self._session.commit()
        name = (customer.display_name or customer.external_user_id) if customer else "Unknown"
        return self._followup_to_dto(row, name)

    async def run_due_followups(self, tenant_id: UUID) -> list[FollowUpDTO]:
        """Process all scheduled follow-ups whose timestamp has passed."""
        due = await self._crm.list_due_followups(tenant_id, before=datetime.now(UTC))
        processed: list[FollowUpDTO] = []
        for row in due:
            processed.append(await self.retry_or_execute_followup(tenant_id, row.id))
        return processed

    async def submit_review(self, tenant_id: UUID, payload: ReviewCreateRequest) -> ReviewDTO:
        """Record a review, send Google Review link if >=4 stars, alert staff if <=3 stars."""
        customer = await self._crm.get_customer_by_id(tenant_id, payload.customer_id)
        if customer is None:
            raise ResourceNotFoundError(f"Customer '{payload.customer_id}' was not found.")

        profile = await self._business.get_profile(tenant_id)
        google_url = profile.google_review_url if profile else None
        is_satisfied = payload.rating >= 4
        google_sent = bool(is_satisfied and google_url)
        staff_notified = not is_satisfied

        review = await self._crm.create_review(
            Review(
                tenant_id=tenant_id,
                customer_id=customer.id,
                appointment_id=payload.appointment_id,
                rating=payload.rating,
                comment=payload.comment,
                google_review_sent=google_sent,
                staff_notified=staff_notified,
            )
        )
        if is_satisfied and google_url:
            await self._crm.create_followup(
                FollowUp(
                    tenant_id=tenant_id,
                    customer_id=customer.id,
                    appointment_id=payload.appointment_id,
                    followup_type=FollowUpType.REVIEW_REQUEST.value,
                    channel=customer.channel,
                    status=FollowUpStatus.SENT.value,
                    scheduled_at=datetime.now(UTC),
                    completed_at=datetime.now(UTC),
                    attempts=1,
                    message_content=(
                        f"شكراً لتقييمك {payload.rating}/5! "
                        f"يسعدنا تشارك رأيك على Google: {google_url}"
                    ),
                )
            )
        elif not is_satisfied:
            await self._crm.create_notification(
                Notification(
                    tenant_id=tenant_id,
                    category="negative_feedback",
                    title=f"Low Patient Rating ({payload.rating}/5)",
                    message=(
                        f"Patient {customer.display_name or customer.external_user_id} left a "
                        f"{payload.rating}/5 rating: {payload.comment or 'No comment'}"
                    ),
                    severity=NotificationSeverity.CRITICAL.value,
                    metadata_json={"customer_id": str(customer.id), "rating": payload.rating},
                )
            )

        await self._session.commit()
        return self._review_to_dto(review, customer.display_name or customer.external_user_id)

    async def list_reviews(self, tenant_id: UUID) -> list[ReviewDTO]:
        """List all reviews enriched with patient display names using batch lookup."""
        rows = await self._crm.list_reviews(tenant_id)
        if not rows:
            return []
        customers = {c.id: c for c in await self._crm.list_customers(tenant_id, limit=500)}
        output: list[ReviewDTO] = []
        for row in rows:
            cust = customers.get(row.customer_id)
            name = (cust.display_name or cust.external_user_id) if cust else "Unknown"
            output.append(self._review_to_dto(row, name))
        return output

    @staticmethod
    def _followup_to_dto(row: FollowUp, customer_name: str) -> FollowUpDTO:
        return FollowUpDTO(
            id=row.id,
            customer_id=row.customer_id,
            customer_name=customer_name,
            appointment_id=row.appointment_id,
            followup_type=FollowUpType(row.followup_type),
            channel=row.channel,
            status=FollowUpStatus(row.status),
            scheduled_at=row.scheduled_at,
            completed_at=row.completed_at,
            message_content=row.message_content,
            attempts=row.attempts,
            last_error=row.last_error,
            created_at=row.created_at,
        )

    @staticmethod
    def _review_to_dto(row: Review, customer_name: str) -> ReviewDTO:
        return ReviewDTO(
            id=row.id,
            customer_id=row.customer_id,
            customer_name=customer_name,
            appointment_id=row.appointment_id,
            rating=row.rating,
            comment=row.comment,
            google_review_sent=row.google_review_sent,
            staff_notified=row.staff_notified,
            created_at=row.created_at,
        )
