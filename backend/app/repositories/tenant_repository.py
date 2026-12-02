"""Repository for Tenant lookup and provisioning."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import DialectCode
from app.models.tenant import Tenant


class TenantRepository:
    """Encapsulates persistence operations for Tenant records."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_slug(self, slug: str) -> Tenant | None:
        """Return an active tenant matching the given slug."""
        stmt = select(Tenant).where(Tenant.slug == slug, Tenant.is_active.is_(True))
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_or_create(
        self,
        slug: str,
        name: str,
        default_dialect: DialectCode = DialectCode.EGYPTIAN_ARABIC,
    ) -> Tenant:
        """Fetch existing tenant by slug or create a new one."""
        existing = await self.get_by_slug(slug)
        if existing is not None:
            return existing
        tenant = Tenant(slug=slug, name=name, default_dialect=default_dialect.value)
        self._session.add(tenant)
        await self._session.flush()
        return tenant
