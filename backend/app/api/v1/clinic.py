"""Business profile, services catalog, doctors/staff, availability, and AI agent config API."""

from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.clinic_tools import TOOL_CATALOG_METADATA, ClinicToolRegistryFactory
from app.api.dependencies import (
    authorize_tenant_access,
    get_app_settings,
    get_db_session,
    get_optional_principal,
    get_rag_retriever,
    get_tenant_cache,
)
from app.core.config import Settings
from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.core.redis_client import TenantCacheService
from app.core.security import AuthenticatedPrincipal
from app.models.business import Service, StaffMember
from app.rag.retriever import HybridRAGRetriever
from app.repositories.business_repository import BusinessRepository
from app.schemas.clinic import (
    AgentConfigUpdateRequest,
    BusinessProfileDTO,
    BusinessProfileUpdateRequest,
    ServiceCreateRequest,
    ServiceDTO,
    ServiceUpdateRequest,
    StaffAvailabilityDTO,
    StaffAvailabilitySlotInput,
    StaffCreateRequest,
    StaffDTO,
    StaffUpdateRequest,
)

router = APIRouter(prefix="/clinic", tags=["Clinic Profile, Staff, Services & AI Config"])


@router.get("/profile", response_model=BusinessProfileDTO)
async def get_clinic_profile(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    cache: TenantCacheService = Depends(get_tenant_cache),
    session: AsyncSession = Depends(get_db_session),
) -> BusinessProfileDTO:
    """Return business profile, working hours, booking rules, and AI configuration."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:read",
    )

    async def _load() -> dict[str, Any]:
        profile = await BusinessRepository(session).get_profile(tenant_id)
        if profile is None:
            raise ResourceNotFoundError(f"Business profile for '{tenant_slug}' was not found.")
        return BusinessProfileDTO.model_validate(profile).model_dump(mode="json")

    cached = await cache.get_or_load(tenant_id, "profile", _load)
    return BusinessProfileDTO.model_validate(cached)


@router.put("/profile", response_model=BusinessProfileDTO)
async def update_clinic_profile(
    payload: BusinessProfileUpdateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    cache: TenantCacheService = Depends(get_tenant_cache),
    session: AsyncSession = Depends(get_db_session),
) -> BusinessProfileDTO:
    """Update business details, working hours, timezone, or notification preferences."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:write",
    )
    profile = await BusinessRepository(session).get_profile(tenant_id)
    if profile is None:
        raise ResourceNotFoundError(f"Business profile for '{tenant_slug}' was not found.")

    updates = payload.model_dump(exclude_none=True)
    for field_name, value in updates.items():
        setattr(profile, field_name, value)
    await session.commit()
    await session.refresh(profile)
    await cache.invalidate(tenant_id, "profile")
    return BusinessProfileDTO.model_validate(profile)


@router.get("/agent-config", response_model=dict[str, Any])
async def get_agent_config(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Return AI employee configuration along with all 16 available tools."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:read",
    )
    profile = await BusinessRepository(session).get_profile(tenant_id)
    if profile is None:
        raise ResourceNotFoundError(f"Business profile for '{tenant_slug}' was not found.")
    return {
        "ai_config": profile.ai_config_json,
        "available_tools": TOOL_CATALOG_METADATA,
    }


@router.put("/agent-config", response_model=dict[str, Any])
async def update_agent_config(
    payload: AgentConfigUpdateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    cache: TenantCacheService = Depends(get_tenant_cache),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Update AI agent name, personality, system prompt, enabled tools, and escalation rules."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:write",
    )
    profile = await BusinessRepository(session).get_profile(tenant_id)
    if profile is None:
        raise ResourceNotFoundError(f"Business profile for '{tenant_slug}' was not found.")

    merged = {**profile.ai_config_json, **payload.model_dump(exclude_none=True)}
    profile.ai_config_json = merged
    await session.commit()
    await cache.invalidate(tenant_id, "profile")
    return {"ai_config": profile.ai_config_json, "available_tools": TOOL_CATALOG_METADATA}


@router.post("/tools/{tool_name}/execute", response_model=dict[str, Any])
async def execute_ai_tool(
    tool_name: str,
    arguments: dict[str, Any],
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    customer_external_id: str = Query(default="wa-201009998801"),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
    retriever: HybridRAGRetriever = Depends(get_rag_retriever),
) -> dict[str, Any]:
    """Directly test or execute any of the 16 validated AI tools (also used by n8n)."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:write",
    )
    registry = ClinicToolRegistryFactory.build(session=session, rag_retriever=retriever)
    record = await registry.run(tool_name, tenant_id, customer_external_id, arguments)
    await session.commit()
    return record.model_dump(mode="json")


@router.get("/services", response_model=list[ServiceDTO])
async def list_services(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    active_only: bool = Query(default=False),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    cache: TenantCacheService = Depends(get_tenant_cache),
    session: AsyncSession = Depends(get_db_session),
) -> list[ServiceDTO]:
    """List clinic services with transparent pricing and duration."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:read",
    )
    namespace = "services:active" if active_only else "services:all"

    async def _load() -> list[dict[str, Any]]:
        rows = await BusinessRepository(session).list_services(tenant_id, active_only=active_only)
        return [ServiceDTO.model_validate(r).model_dump(mode="json") for r in rows]

    cached = await cache.get_or_load(tenant_id, namespace, _load)
    return [ServiceDTO.model_validate(item) for item in cached]


@router.post("/services", response_model=ServiceDTO, status_code=status.HTTP_201_CREATED)
async def create_service(
    payload: ServiceCreateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    cache: TenantCacheService = Depends(get_tenant_cache),
    session: AsyncSession = Depends(get_db_session),
) -> ServiceDTO:
    """Add a new bookable service to the clinic catalog."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:write",
    )
    repo = BusinessRepository(session)
    if await repo.get_service_by_code(tenant_id, payload.code.strip().upper()) is not None:
        raise ConflictError(f"Service code '{payload.code}' already exists.")
    row = Service(
        tenant_id=tenant_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        name_ar=payload.name_ar,
        category=payload.category.strip(),
        description=payload.description.strip(),
        duration_minutes=payload.duration_minutes,
        price_egp=payload.price_egp,
        is_active=payload.is_active,
    )
    session.add(row)
    await session.commit()
    await session.refresh(row)
    await cache.invalidate(tenant_id, "services:active", "services:all")
    return ServiceDTO.model_validate(row)


@router.patch("/services/{service_id}", response_model=ServiceDTO)
async def update_service(
    service_id: UUID,
    payload: ServiceUpdateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    cache: TenantCacheService = Depends(get_tenant_cache),
    session: AsyncSession = Depends(get_db_session),
) -> ServiceDTO:
    """Update service pricing, duration, description, or availability."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:write",
    )
    row = await BusinessRepository(session).get_service_by_id(tenant_id, service_id)
    if row is None:
        raise ResourceNotFoundError(f"Service '{service_id}' was not found.")
    for field_name, value in payload.model_dump(exclude_none=True).items():
        setattr(row, field_name, value)
    await session.commit()
    await session.refresh(row)
    await cache.invalidate(tenant_id, "services:active", "services:all")
    return ServiceDTO.model_validate(row)


@router.get("/staff", response_model=list[StaffDTO])
async def list_staff(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    active_only: bool = Query(default=False),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[StaffDTO]:
    """List doctors/staff enriched with their weekly availability windows."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:read",
    )
    repo = BusinessRepository(session)
    members = await repo.list_staff(tenant_id, active_only=active_only)
    all_avail = await repo.list_staff_availability(tenant_id)
    avail_by_staff: dict[UUID, list[StaffAvailabilityDTO]] = {}
    for slot in all_avail:
        avail_by_staff.setdefault(slot.staff_id, []).append(
            StaffAvailabilityDTO.model_validate(slot)
        )
    return [
        StaffDTO(
            **StaffDTO.model_validate(m).model_dump(exclude={"availability"}),
            availability=avail_by_staff.get(m.id, []),
        )
        for m in members
    ]


@router.post("/staff", response_model=StaffDTO, status_code=status.HTTP_201_CREATED)
async def create_staff(
    payload: StaffCreateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> StaffDTO:
    """Add a new doctor/specialist with default Saturday-Thursday availability."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:write",
    )
    repo = BusinessRepository(session)
    if await repo.get_staff_by_code(tenant_id, payload.code.strip().upper()) is not None:
        raise ConflictError(f"Staff code '{payload.code}' already exists.")
    member = StaffMember(
        tenant_id=tenant_id,
        code=payload.code.strip().upper(),
        name=payload.name.strip(),
        name_ar=payload.name_ar,
        role_title=payload.role_title.strip(),
        specialty=payload.specialty.strip(),
        phone=payload.phone,
        email=payload.email,
        bio=payload.bio,
        is_active=payload.is_active,
    )
    session.add(member)
    await session.flush()
    default_slots: list[dict[str, object]] = [
        {
            "day_of_week": d,
            "start_time": "10:00",
            "end_time": "20:00",
            "slot_duration_minutes": 30,
            "is_active": True,
        }
        for d in (0, 1, 2, 3, 5, 6)
    ]
    avail = await repo.replace_staff_availability(tenant_id, member.id, default_slots)
    await session.commit()
    await session.refresh(member)
    return StaffDTO(
        **StaffDTO.model_validate(member).model_dump(exclude={"availability"}),
        availability=[StaffAvailabilityDTO.model_validate(a) for a in avail],
    )


@router.patch("/staff/{staff_id}", response_model=StaffDTO)
async def update_staff(
    staff_id: UUID,
    payload: StaffUpdateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> StaffDTO:
    """Update doctor/staff profile or active status."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:write",
    )
    repo = BusinessRepository(session)
    member = await repo.get_staff_by_id(tenant_id, staff_id)
    if member is None:
        raise ResourceNotFoundError(f"Staff member '{staff_id}' was not found.")
    for field_name, value in payload.model_dump(exclude_none=True).items():
        setattr(member, field_name, value)
    await session.commit()
    avail = await repo.list_staff_availability(tenant_id, member.id)
    return StaffDTO(
        **StaffDTO.model_validate(member).model_dump(exclude={"availability"}),
        availability=[StaffAvailabilityDTO.model_validate(a) for a in avail],
    )


@router.put("/staff/{staff_id}/availability", response_model=list[StaffAvailabilityDTO])
async def replace_staff_availability(
    staff_id: UUID,
    slots: list[StaffAvailabilitySlotInput],
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[StaffAvailabilityDTO]:
    """Replace a doctor's weekly recurring schedule."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="clinic:write",
    )
    repo = BusinessRepository(session)
    if await repo.get_staff_by_id(tenant_id, staff_id) is None:
        raise ResourceNotFoundError(f"Staff member '{staff_id}' was not found.")
    created = await repo.replace_staff_availability(
        tenant_id, staff_id, [s.model_dump() for s in slots]
    )
    await session.commit()
    return [StaffAvailabilityDTO.model_validate(a) for a in created]
