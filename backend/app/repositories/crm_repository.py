"""Tenant-scoped CRM repository for Customers, Notes, FollowUps, Reviews, Notifications."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import FollowUpStatus
from app.models.crm import CustomerNote, FollowUp, Notification, Review
from app.models.tenant import Customer


class CRMRepository:
    """Data access layer for patient CRM profiles, notes, follow-ups, and reviews."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_customers(
        self,
        tenant_id: UUID,
        search: str | None = None,
        lifecycle_status: str | None = None,
        limit: int = 100,
    ) -> list[Customer]:
        """List and filter tenant-scoped customers."""
        stmt = select(Customer).where(Customer.tenant_id == tenant_id)
        if lifecycle_status:
            stmt = stmt.where(Customer.lifecycle_status == lifecycle_status)
        if search and search.strip():
            term = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    Customer.display_name.ilike(term),
                    Customer.phone.ilike(term),
                    Customer.email.ilike(term),
                    Customer.external_user_id.ilike(term),
                )
            )
        stmt = stmt.order_by(Customer.created_at.desc()).limit(limit)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_customer_by_id(self, tenant_id: UUID, customer_id: UUID) -> Customer | None:
        """Fetch a customer strictly within tenant scope."""
        stmt = select(Customer).where(Customer.tenant_id == tenant_id, Customer.id == customer_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_customer_by_external_id(
        self, tenant_id: UUID, external_user_id: str
    ) -> Customer | None:
        """Fetch the most recent customer matching an external channel ID."""
        stmt = (
            select(Customer)
            .where(
                Customer.tenant_id == tenant_id,
                Customer.external_user_id == external_user_id,
            )
            .order_by(Customer.created_at.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_notes(self, tenant_id: UUID, customer_id: UUID) -> list[CustomerNote]:
        """List notes for a customer newest first."""
        stmt = (
            select(CustomerNote)
            .where(CustomerNote.tenant_id == tenant_id, CustomerNote.customer_id == customer_id)
            .order_by(CustomerNote.created_at.desc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def add_note(self, note: CustomerNote) -> CustomerNote:
        """Persist a CRM customer note."""
        self._session.add(note)
        await self._session.flush()
        return note

    async def list_followups(
        self,
        tenant_id: UUID,
        status: str | None = None,
        customer_id: UUID | None = None,
        limit: int = 100,
    ) -> list[FollowUp]:
        """List scheduled, sent, or failed follow-ups."""
        stmt = select(FollowUp).where(FollowUp.tenant_id == tenant_id)
        if status:
            stmt = stmt.where(FollowUp.status == status)
        if customer_id is not None:
            stmt = stmt.where(FollowUp.customer_id == customer_id)
        stmt = stmt.order_by(FollowUp.scheduled_at.asc()).limit(limit)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_followup_by_id(self, tenant_id: UUID, followup_id: UUID) -> FollowUp | None:
        """Fetch a single follow-up within tenant scope."""
        stmt = select(FollowUp).where(FollowUp.tenant_id == tenant_id, FollowUp.id == followup_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_due_followups(self, tenant_id: UUID, before: datetime) -> list[FollowUp]:
        """Fetch scheduled follow-ups whose execution time has arrived."""
        stmt = (
            select(FollowUp)
            .where(
                FollowUp.tenant_id == tenant_id,
                FollowUp.status == FollowUpStatus.SCHEDULED.value,
                FollowUp.scheduled_at <= before,
            )
            .order_by(FollowUp.scheduled_at.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def create_followup(self, followup: FollowUp) -> FollowUp:
        """Persist a new scheduled follow-up."""
        self._session.add(followup)
        await self._session.flush()
        return followup

    async def list_reviews(
        self, tenant_id: UUID, customer_id: UUID | None = None, limit: int = 100
    ) -> list[Review]:
        """List customer reviews newest first."""
        stmt = select(Review).where(Review.tenant_id == tenant_id)
        if customer_id is not None:
            stmt = stmt.where(Review.customer_id == customer_id)
        stmt = stmt.order_by(Review.created_at.desc()).limit(limit)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def create_review(self, review: Review) -> Review:
        """Persist a patient review."""
        self._session.add(review)
        await self._session.flush()
        return review

    async def list_notifications(
        self, tenant_id: UUID, unread_only: bool = False, limit: int = 50
    ) -> list[Notification]:
        """List business owner notifications newest first."""
        stmt = select(Notification).where(Notification.tenant_id == tenant_id)
        if unread_only:
            stmt = stmt.where(Notification.is_read.is_(False))
        stmt = stmt.order_by(Notification.created_at.desc()).limit(limit)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_notification_by_id(
        self, tenant_id: UUID, notification_id: UUID
    ) -> Notification | None:
        """Fetch a notification by ID inside tenant scope."""
        stmt = select(Notification).where(
            Notification.tenant_id == tenant_id, Notification.id == notification_id
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def create_notification(self, notification: Notification) -> Notification:
        """Persist an owner/staff notification."""
        self._session.add(notification)
        await self._session.flush()
        return notification
