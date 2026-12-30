"""Authentication, RBAC user management, and security audit service."""

import asyncio
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import UserRole
from app.core.exceptions import AuthenticationError, ConflictError, ResourceNotFoundError
from app.core.security import AuthenticatedPrincipal, JWTTokenService, PasswordHasher
from app.models.auth import AuditLog, User
from app.repositories.auth_repository import AuthRepository
from app.repositories.tenant_repository import TenantRepository
from app.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    RegisterUserRequest,
    UserDTO,
    UserUpdateRequest,
)


class AuthService:
    """Handles login, JWT issuance, RBAC staff accounts, and audit logging."""

    def __init__(self, session: AsyncSession, jwt_service: JWTTokenService) -> None:
        self._session = session
        self._jwt = jwt_service
        self._tenants = TenantRepository(session)
        self._auth = AuthRepository(session)

    async def login(self, payload: LoginRequest) -> AuthTokenResponse:
        """Authenticate a tenant user by email/password and return a signed JWT."""
        tenant = await self._tenants.get_by_slug(payload.tenant_slug)
        if tenant is None:
            raise AuthenticationError("Invalid tenant or credentials.")

        user = await self._auth.get_user_by_email(tenant.id, payload.email)
        if user is None or not user.is_active:
            raise AuthenticationError("Invalid email or password.")

        verified = await asyncio.to_thread(
            PasswordHasher.verify_password, payload.password, user.password_hash
        )
        if not verified:
            raise AuthenticationError("Invalid email or password.")

        user.last_login_at = datetime.now(UTC)
        await self._auth.create_audit_log(
            tenant_id=tenant.id,
            actor_user_id=user.id,
            actor_email=user.email,
            action="auth.login",
            resource_type="user",
            resource_id=str(user.id),
        )
        await self._session.commit()

        principal = AuthenticatedPrincipal(
            user_id=user.id,
            tenant_id=tenant.id,
            tenant_slug=tenant.slug,
            email=user.email,
            full_name=user.full_name,
            role=UserRole(user.role),
        )
        token = self._jwt.create_token(principal)
        return AuthTokenResponse(
            access_token=token,
            tenant_slug=tenant.slug,
            user=UserDTO.model_validate(user),
        )

    async def register_user(
        self,
        payload: RegisterUserRequest,
        actor_email: str = "system",
        actor_user_id: UUID | None = None,
    ) -> User:
        """Create a new tenant-scoped dashboard user with scrypt-hashed password."""
        tenant = await self._tenants.get_by_slug(payload.tenant_slug)
        if tenant is None:
            raise ResourceNotFoundError(f"Tenant '{payload.tenant_slug}' was not found.")

        existing = await self._auth.get_user_by_email(tenant.id, payload.email)
        if existing is not None:
            raise ConflictError(f"User with email '{payload.email}' already exists.")

        password_hash = await asyncio.to_thread(PasswordHasher.hash_password, payload.password)
        user = await self._auth.create_user(
            tenant_id=tenant.id,
            email=payload.email,
            full_name=payload.full_name,
            password_hash=password_hash,
            role=payload.role.value,
        )
        await self._auth.create_audit_log(
            tenant_id=tenant.id,
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            action="user.created",
            resource_type="user",
            resource_id=str(user.id),
            details={"email": user.email, "role": user.role},
        )
        await self._session.commit()
        return user

    async def update_user(
        self,
        tenant_id: UUID,
        user_id: UUID,
        payload: UserUpdateRequest,
        actor: AuthenticatedPrincipal,
    ) -> User:
        """Update role, full name, or active status of a tenant staff user."""
        user = await self._auth.get_user_by_id(tenant_id, user_id)
        if user is None:
            raise ResourceNotFoundError(f"User '{user_id}' was not found.")

        if payload.full_name is not None:
            user.full_name = payload.full_name.strip()
        if payload.role is not None:
            user.role = payload.role.value
        if payload.is_active is not None:
            user.is_active = payload.is_active

        await self._auth.create_audit_log(
            tenant_id=tenant_id,
            actor_user_id=actor.user_id,
            actor_email=actor.email,
            action="user.updated",
            resource_type="user",
            resource_id=str(user.id),
            details=payload.model_dump(exclude_none=True, mode="json"),
        )
        await self._session.commit()
        return user

    async def record_audit(
        self,
        tenant_id: UUID,
        actor_email: str,
        action: str,
        resource_type: str,
        resource_id: str | None = None,
        actor_user_id: UUID | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        """Record a custom audit trail entry inside the current session."""
        return await self._auth.create_audit_log(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            actor_email=actor_email,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            details=details,
        )
