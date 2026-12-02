"""Repository for tenant-scoped E-Commerce Orders."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.commerce import Order


class OrderRepository:
    """Provides tenant-isolated order queries for AI support tools."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_order_number(self, tenant_id: UUID, order_number: str) -> Order | None:
        """Fetch an order by normalized order number within a tenant."""
        normalized = order_number.strip().upper()
        stmt = select(Order).where(
            Order.tenant_id == tenant_id,
            Order.order_number == normalized,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_by_customer(self, tenant_id: UUID, external_user_id: str) -> list[Order]:
        """Return all orders belonging to a specific customer within a tenant."""
        stmt = select(Order).where(
            Order.tenant_id == tenant_id,
            Order.customer_external_id == external_user_id,
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())
