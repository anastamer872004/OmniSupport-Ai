"""Tenant-scoped repository for BusinessProfile, Services, Staff, and Availability."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.business import BusinessProfile, Service, StaffAvailability, StaffMember


class BusinessRepository:
    """Manages business settings, service catalogs, doctors, and availability rules."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_profile(self, tenant_id: UUID) -> BusinessProfile | None:
        """Return the BusinessProfile configured for a tenant."""
        stmt = select(BusinessProfile).where(BusinessProfile.tenant_id == tenant_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_services(
        self,
        tenant_id: UUID,
        active_only: bool = False,
        category: str | None = None,
    ) -> list[Service]:
        """List clinic services ordered by category and name."""
        stmt = select(Service).where(Service.tenant_id == tenant_id)
        if active_only:
            stmt = stmt.where(Service.is_active.is_(True))
        if category:
            stmt = stmt.where(Service.category == category)
        stmt = stmt.order_by(Service.category.asc(), Service.name.asc())
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_service_by_id(self, tenant_id: UUID, service_id: UUID) -> Service | None:
        """Fetch a single tenant-owned service by ID."""
        stmt = select(Service).where(Service.tenant_id == tenant_id, Service.id == service_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_service_by_code(self, tenant_id: UUID, code: str) -> Service | None:
        """Fetch a single tenant-owned service by unique code."""
        stmt = select(Service).where(Service.tenant_id == tenant_id, Service.code == code)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_staff(self, tenant_id: UUID, active_only: bool = False) -> list[StaffMember]:
        """List doctors/staff members belonging to a tenant."""
        stmt = select(StaffMember).where(StaffMember.tenant_id == tenant_id)
        if active_only:
            stmt = stmt.where(StaffMember.is_active.is_(True))
        stmt = stmt.order_by(StaffMember.name.asc())
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_staff_by_id(self, tenant_id: UUID, staff_id: UUID) -> StaffMember | None:
        """Fetch a single doctor/staff member within tenant scope."""
        stmt = select(StaffMember).where(
            StaffMember.tenant_id == tenant_id, StaffMember.id == staff_id
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_staff_by_code(self, tenant_id: UUID, code: str) -> StaffMember | None:
        """Fetch a doctor/staff member by unique code."""
        stmt = select(StaffMember).where(
            StaffMember.tenant_id == tenant_id, StaffMember.code == code
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_staff_availability(
        self, tenant_id: UUID, staff_id: UUID | None = None
    ) -> list[StaffAvailability]:
        """List weekly availability rules for one or all staff members."""
        stmt = select(StaffAvailability).where(StaffAvailability.tenant_id == tenant_id)
        if staff_id is not None:
            stmt = stmt.where(StaffAvailability.staff_id == staff_id)
        stmt = stmt.order_by(StaffAvailability.day_of_week.asc())
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def replace_staff_availability(
        self,
        tenant_id: UUID,
        staff_id: UUID,
        slots: list[dict[str, object]],
    ) -> list[StaffAvailability]:
        """Atomically replace a doctor's weekly availability schedule."""
        await self._session.execute(
            delete(StaffAvailability).where(
                StaffAvailability.tenant_id == tenant_id,
                StaffAvailability.staff_id == staff_id,
            )
        )
        created: list[StaffAvailability] = []
        for item in slots:
            row = StaffAvailability(
                tenant_id=tenant_id,
                staff_id=staff_id,
                day_of_week=int(str(item["day_of_week"])),
                start_time=str(item["start_time"]),
                end_time=str(item["end_time"]),
                slot_duration_minutes=int(str(item.get("slot_duration_minutes", 30))),
                is_active=bool(item.get("is_active", True)),
            )
            self._session.add(row)
            created.append(row)
        await self._session.flush()
        return created
