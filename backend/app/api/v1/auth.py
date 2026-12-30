"""Authentication, RBAC staff management, and security audit endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    authorize_tenant_access,
    get_app_settings,
    get_current_principal,
    get_db_session,
    get_jwt_service,
    get_optional_principal,
    require_permission,
)
from app.core.config import Settings
from app.core.exceptions import ResourceNotFoundError
from app.core.security import AuthenticatedPrincipal, JWTTokenService
from app.repositories.auth_repository import AuthRepository
from app.schemas.auth import (
    AuditLogDTO,
    AuthTokenResponse,
    LoginRequest,
    RegisterUserRequest,
    UserDTO,
    UserUpdateRequest,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication & RBAC"])


@router.post("/login", response_model=AuthTokenResponse)
async def login(
    payload: LoginRequest,
    session: AsyncSession = Depends(get_db_session),
    jwt_service: JWTTokenService = Depends(get_jwt_service),
) -> AuthTokenResponse:
    """Authenticate a clinic user and issue a signed HS256 JWT."""
    return await AuthService(session, jwt_service).login(payload)


@router.post("/register", response_model=UserDTO, status_code=status.HTTP_201_CREATED)
async def register_user(
    payload: RegisterUserRequest,
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
    jwt_service: JWTTokenService = Depends(get_jwt_service),
) -> UserDTO:
    """Register a new staff user within a tenant workspace (RBAC enforced when auth active)."""
    await authorize_tenant_access(
        session=session,
        tenant_slug=payload.tenant_slug,
        principal=principal,
        settings=settings,
        permission="users:write",
    )
    user = await AuthService(session, jwt_service).register_user(
        payload,
        actor_email=principal.email if principal else "system",
        actor_user_id=principal.user_id if principal else None,
    )
    return UserDTO.model_validate(user)


@router.get("/me", response_model=UserDTO)
async def get_me(
    principal: AuthenticatedPrincipal = Depends(get_current_principal),
    session: AsyncSession = Depends(get_db_session),
) -> UserDTO:
    """Return the currently authenticated user's profile."""
    user = await AuthRepository(session).get_user_by_id(principal.tenant_id, principal.user_id)
    if user is None:
        raise ResourceNotFoundError("Authenticated user no longer exists.")
    return UserDTO.model_validate(user)


@router.get("/users", response_model=list[UserDTO])
async def list_users(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[UserDTO]:
    """List dashboard users and roles for a tenant."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="users:read",
    )
    users = await AuthRepository(session).list_users(tenant_id)
    return [UserDTO.model_validate(u) for u in users]


@router.patch("/users/{user_id}", response_model=UserDTO)
async def update_user(
    user_id: UUID,
    payload: UserUpdateRequest,
    principal: AuthenticatedPrincipal = Depends(require_permission("users:write")),
    session: AsyncSession = Depends(get_db_session),
    jwt_service: JWTTokenService = Depends(get_jwt_service),
) -> UserDTO:
    """Update staff role or status (requires owner/admin permission)."""
    updated = await AuthService(session, jwt_service).update_user(
        tenant_id=principal.tenant_id,
        user_id=user_id,
        payload=payload,
        actor=principal,
    )
    return UserDTO.model_validate(updated)


@router.get("/audit-logs", response_model=list[AuditLogDTO])
async def list_audit_logs(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    limit: int = Query(default=50, ge=1, le=200),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[AuditLogDTO]:
    """Return security and operational audit trail for Settings."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="users:read",
    )
    logs = await AuthRepository(session).list_audit_logs(tenant_id, limit=limit)
    return [AuditLogDTO.model_validate(log) for log in logs]
