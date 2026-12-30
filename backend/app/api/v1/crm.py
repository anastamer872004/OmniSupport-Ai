"""Customer CRM, persistent notes, automated follow-ups, reviews, and notifications API."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    authorize_tenant_access,
    get_app_settings,
    get_db_session,
    get_optional_principal,
)
from app.core.config import Settings
from app.core.exceptions import ResourceNotFoundError
from app.core.security import AuthenticatedPrincipal
from app.repositories.crm_repository import CRMRepository
from app.schemas.crm import (
    CustomerCreateRequest,
    CustomerDetailDTO,
    CustomerNoteCreateRequest,
    CustomerNoteDTO,
    CustomerSummaryDTO,
    CustomerUpdateRequest,
    FollowUpCreateRequest,
    FollowUpDTO,
    NotificationDTO,
    ReviewCreateRequest,
    ReviewDTO,
)
from app.services.crm_service import CRMService

router = APIRouter(tags=["CRM, Follow-ups, Reviews & Notifications"])


@router.get("/customers", response_model=list[CustomerSummaryDTO])
async def list_customers(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    search: str | None = Query(default=None),
    lifecycle_status: str | None = Query(default=None),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[CustomerSummaryDTO]:
    """Search and filter tenant-scoped CRM patients/customers."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:read",
    )
    return await CRMService(session).list_customers(
        tenant_id=tenant_id, search=search, lifecycle_status=lifecycle_status
    )


@router.post("/customers", response_model=CustomerSummaryDTO, status_code=status.HTTP_201_CREATED)
async def create_customer(
    payload: CustomerCreateRequest,
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> CustomerSummaryDTO:
    """Create a new patient/customer profile in PostgreSQL."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=payload.tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:write",
    )
    customer = await CRMService(session).create_customer(tenant_id, payload)
    return CustomerSummaryDTO.model_validate(customer)


@router.get("/customers/{customer_id}", response_model=CustomerDetailDTO)
async def get_customer_profile(
    customer_id: UUID,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> CustomerDetailDTO:
    """Return full 360-degree CRM profile with appointments, threads, notes, and follow-ups."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:read",
    )
    return await CRMService(session).get_customer_detail(tenant_id, customer_id)


@router.patch("/customers/{customer_id}", response_model=CustomerSummaryDTO)
async def update_customer_profile(
    customer_id: UUID,
    payload: CustomerUpdateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> CustomerSummaryDTO:
    """Update CRM details, segmentation, preferences, or follow-up opt-out."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:write",
    )
    updated = await CRMService(session).update_customer(tenant_id, customer_id, payload)
    return CustomerSummaryDTO.model_validate(updated)


@router.post(
    "/customers/{customer_id}/notes",
    response_model=CustomerNoteDTO,
    status_code=status.HTTP_201_CREATED,
)
async def add_customer_note(
    customer_id: UUID,
    payload: CustomerNoteCreateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> CustomerNoteDTO:
    """Attach a CRM follow-up or preference note to a patient."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:write",
    )
    note = await CRMService(session).add_note(tenant_id, customer_id, payload)
    return CustomerNoteDTO.model_validate(note)


@router.get("/followups", response_model=list[FollowUpDTO])
async def list_followups(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    status_filter: str | None = Query(default=None, alias="status"),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[FollowUpDTO]:
    """List scheduled, sent, completed, and failed follow-ups."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:read",
    )
    return await CRMService(session).list_followups(tenant_id, status=status_filter)


@router.post("/followups", response_model=FollowUpDTO, status_code=status.HTTP_201_CREATED)
async def create_followup(
    payload: FollowUpCreateRequest,
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> FollowUpDTO:
    """Schedule a new automated reminder or follow-up."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=payload.tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:write",
    )
    return await CRMService(session).create_followup(tenant_id, payload)


@router.post("/followups/{followup_id}/retry", response_model=FollowUpDTO)
async def retry_followup(
    followup_id: UUID,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> FollowUpDTO:
    """Retry or execute a scheduled/failed follow-up immediately."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:write",
    )
    return await CRMService(session).retry_or_execute_followup(tenant_id, followup_id)


@router.post("/followups/run-due", response_model=list[FollowUpDTO])
async def run_due_followups(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[FollowUpDTO]:
    """Execute all follow-ups whose scheduled_at timestamp is due (called by n8n cron)."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:write",
    )
    return await CRMService(session).run_due_followups(tenant_id)


@router.get("/reviews", response_model=list[ReviewDTO])
async def list_reviews(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[ReviewDTO]:
    """List post-visit patient reviews and Google Review routing statuses."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:read",
    )
    return await CRMService(session).list_reviews(tenant_id)


@router.post("/reviews", response_model=ReviewDTO, status_code=status.HTTP_201_CREATED)
async def submit_review(
    payload: ReviewCreateRequest,
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> ReviewDTO:
    """Submit a patient rating and automatically trigger Google Review or negative-rating alert."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=payload.tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:write",
    )
    return await CRMService(session).submit_review(tenant_id, payload)


@router.get("/notifications", response_model=list[NotificationDTO])
async def list_notifications(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    unread_only: bool = Query(default=False),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[NotificationDTO]:
    """List business owner notifications newest first."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:read",
    )
    rows = await CRMRepository(session).list_notifications(tenant_id, unread_only=unread_only)
    return [NotificationDTO.model_validate(r) for r in rows]


@router.patch("/notifications/{notification_id}/read", response_model=NotificationDTO)
async def mark_notification_read(
    notification_id: UUID,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> NotificationDTO:
    """Mark an owner notification as read."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="crm:write",
    )
    row = await CRMRepository(session).get_notification_by_id(tenant_id, notification_id)
    if row is None:
        raise ResourceNotFoundError(f"Notification '{notification_id}' was not found.")
    row.is_read = True
    await session.commit()
    return NotificationDTO.model_validate(row)
