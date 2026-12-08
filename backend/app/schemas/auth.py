"""Pydantic schemas for JWT authentication, RBAC users, and audit logs."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import UserRole


class LoginRequest(BaseModel):
    """Email/password authentication payload scoped to a tenant."""

    tenant_slug: str = Field(default="nile-dental", min_length=2, max_length=64)
    email: str = Field(min_length=3, max_length=160)
    password: str = Field(min_length=6, max_length=128)


class RegisterUserRequest(BaseModel):
    """Create a new dashboard staff user with an assigned RBAC role."""

    tenant_slug: str = Field(default="nile-dental", min_length=2, max_length=64)
    email: str = Field(min_length=3, max_length=160)
    full_name: str = Field(min_length=2, max_length=128)
    password: str = Field(min_length=6, max_length=128)
    role: UserRole = Field(default=UserRole.RECEPTIONIST)


class UserUpdateRequest(BaseModel):
    """Update user role, name, or active status."""

    full_name: str | None = Field(default=None, min_length=2, max_length=128)
    role: UserRole | None = None
    is_active: bool | None = None


class UserDTO(BaseModel):
    """Public user representation (never exposes password hash)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    tenant_id: UUID
    email: str
    full_name: str
    role: UserRole
    is_active: bool
    last_login_at: datetime | None = None
    created_at: datetime


class AuthTokenResponse(BaseModel):
    """JWT access token response paired with the authenticated user."""

    access_token: str
    token_type: str = "bearer"
    tenant_slug: str
    user: UserDTO


class AuditLogDTO(BaseModel):
    """Security audit log entry returned in Settings."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_email: str
    action: str
    resource_type: str
    resource_id: str | None = None
    details_json: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
