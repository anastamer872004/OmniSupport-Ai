"""Tenant-scoped User and AuditLog database repository."""

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.auth import AuditLog, User


class AuthRepository:
    """Handles persistence for dashboard users and security audit logs."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_user_by_email(self, tenant_id: UUID, email: str) -> User | None:
        """Fetch a tenant-scoped user by normalized lowercase email."""
        stmt = select(User).where(
            User.tenant_id == tenant_id,
            User.email == email.strip().lower(),
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_user_by_id(self, tenant_id: UUID, user_id: UUID) -> User | None:
        """Fetch a tenant-scoped user by primary key."""
        stmt = select(User).where(User.tenant_id == tenant_id, User.id == user_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_users(self, tenant_id: UUID) -> list[User]:
        """List all staff users belonging to a tenant."""
        stmt = select(User).where(User.tenant_id == tenant_id).order_by(User.created_at.asc())
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def create_user(
        self,
        tenant_id: UUID,
        email: str,
        full_name: str,
        password_hash: str,
        role: str,
    ) -> User:
        """Insert a new user record inside tenant scope."""
        user = User(
            tenant_id=tenant_id,
            email=email.strip().lower(),
            full_name=full_name.strip(),
            password_hash=password_hash,
            role=role,
        )
        self._session.add(user)
        await self._session.flush()
        return user

    async def create_audit_log(
        self,
        tenant_id: UUID,
        actor_email: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        actor_user_id: UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        """Append an immutable audit log entry."""
        entry = AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details_json=details or {},
        )
        self._session.add(entry)
        await self._session.flush()
        return entry

    async def list_audit_logs(self, tenant_id: UUID, limit: int = 100) -> list[AuditLog]:
        """Return most recent security and operational audit logs."""
        stmt = (
            select(AuditLog)
            .where(AuditLog.tenant_id == tenant_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())
