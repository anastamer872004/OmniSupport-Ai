"""Repository for tenant-isolated Customer identity resolution."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ChannelType
from app.models.tenant import Customer


class CustomerRepository:
    """Resolves and persists channel-scoped customer identities per tenant."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_or_create(
        self,
        tenant_id: UUID,
        channel: ChannelType,
        external_user_id: str,
        display_name: str | None = None,
    ) -> Customer:
        """Find or create a customer strictly scoped to tenant and channel."""
        stmt = select(Customer).where(
            Customer.tenant_id == tenant_id,
            Customer.channel == channel.value,
            Customer.external_user_id == external_user_id,
        )
        result = await self._session.execute(stmt)
        customer = result.scalar_one_or_none()
        if customer is not None:
            if display_name and not customer.display_name:
                customer.display_name = display_name
            return customer

        customer = Customer(
            tenant_id=tenant_id,
            channel=channel.value,
            external_user_id=external_user_id,
            display_name=display_name,
        )
        self._session.add(customer)
        await self._session.flush()
        return customer
