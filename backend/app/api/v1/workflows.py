"""n8n Workflow registry, execution telemetry, and Integrations management API."""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import (
    authorize_tenant_access,
    get_app_settings,
    get_db_session,
    get_optional_principal,
)
from app.core.config import Settings
from app.core.constants import WorkflowExecutionStatus
from app.core.exceptions import ResourceNotFoundError
from app.core.security import AuthenticatedPrincipal
from app.models.automation import WorkflowExecution
from app.repositories.automation_repository import AutomationRepository
from app.schemas.crm import (
    IntegrationConfigDTO,
    IntegrationUpdateRequest,
    WorkflowExecutionCreateRequest,
    WorkflowExecutionDTO,
    WorkflowRegistryDTO,
)

router = APIRouter(tags=["Workflows & Integrations"])


class WorkflowToggleRequest(BaseModel):
    """Toggle n8n workflow active status or update n8n_workflow_id."""

    is_active: bool | None = None
    n8n_workflow_id: str | None = None
    config_json: dict[str, Any] | None = None


@router.get("/workflows", response_model=list[WorkflowRegistryDTO])
async def list_workflows(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    session: AsyncSession = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> list[WorkflowRegistryDTO]:
    """List modular n8n workflows with execution statistics and editor links."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="workflows:read",
    )
    repo = AutomationRepository(session)
    workflows = await repo.list_workflows(tenant_id)
    executions = await repo.list_executions(tenant_id, limit=500)

    by_wf: dict[UUID, list[WorkflowExecution]] = {}
    for ex in executions:
        by_wf.setdefault(ex.workflow_id, []).append(ex)

    base = settings.n8n_base_url.rstrip("/")
    result: list[WorkflowRegistryDTO] = []
    for wf in workflows:
        wf_execs = by_wf.get(wf.id, [])
        failed = sum(1 for e in wf_execs if e.status == WorkflowExecutionStatus.FAILED.value)
        last_dto = (
            WorkflowExecutionDTO(
                **WorkflowExecutionDTO.model_validate(wf_execs[0]).model_dump(
                    exclude={"workflow_name"}
                ),
                workflow_name=wf.name,
            )
            if wf_execs
            else None
        )
        editor_url = (
            f"{base}/workflow/{wf.n8n_workflow_id}"
            if wf.n8n_workflow_id
            else f"{base}/home/workflows"
        )
        result.append(
            WorkflowRegistryDTO(
                id=wf.id,
                workflow_key=wf.workflow_key,
                name=wf.name,
                category=wf.category,
                description=wf.description,
                n8n_workflow_id=wf.n8n_workflow_id,
                webhook_path=wf.webhook_path,
                json_filename=wf.json_filename,
                is_active=wf.is_active,
                config_json=wf.config_json,
                n8n_editor_url=editor_url,
                total_executions=len(wf_execs),
                failed_executions=failed,
                last_execution=last_dto,
            )
        )
    return result


@router.patch("/workflows/{workflow_id}", response_model=dict[str, Any])
async def update_workflow(
    workflow_id: UUID,
    payload: WorkflowToggleRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> dict[str, Any]:
    """Toggle a workflow active/inactive or link its live n8n workflow ID."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="workflows:write",
    )
    wf = await AutomationRepository(session).get_workflow_by_id(tenant_id, workflow_id)
    if wf is None:
        raise ResourceNotFoundError(f"Workflow '{workflow_id}' was not found.")
    if payload.is_active is not None:
        wf.is_active = payload.is_active
    if payload.n8n_workflow_id is not None:
        wf.n8n_workflow_id = payload.n8n_workflow_id
    if payload.config_json is not None:
        wf.config_json = {**wf.config_json, **payload.config_json}
    await session.commit()
    return {"id": str(wf.id), "workflow_key": wf.workflow_key, "is_active": wf.is_active}


@router.get("/workflows/executions", response_model=list[WorkflowExecutionDTO])
async def list_workflow_executions(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    workflow_id: UUID | None = Query(default=None),
    limit: int = Query(default=60, ge=1, le=200),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[WorkflowExecutionDTO]:
    """List recent n8n workflow executions and error traces."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="workflows:read",
    )
    repo = AutomationRepository(session)
    workflows = {w.id: w.name for w in await repo.list_workflows(tenant_id)}
    rows = await repo.list_executions(tenant_id, workflow_id=workflow_id, limit=limit)
    return [
        WorkflowExecutionDTO(
            **WorkflowExecutionDTO.model_validate(row).model_dump(exclude={"workflow_name"}),
            workflow_name=workflows.get(row.workflow_id, "Workflow"),
        )
        for row in rows
    ]


@router.post(
    "/workflows/{workflow_id}/execute",
    response_model=WorkflowExecutionDTO,
    status_code=status.HTTP_201_CREATED,
)
async def record_workflow_execution(
    workflow_id: UUID,
    payload: WorkflowExecutionCreateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> WorkflowExecutionDTO:
    """Record an execution from n8n or trigger a manual test run from Dashboard."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="workflows:write",
    )
    repo = AutomationRepository(session)
    wf = await repo.get_workflow_by_id(tenant_id, workflow_id)
    if wf is None:
        raise ResourceNotFoundError(f"Workflow '{workflow_id}' was not found.")
    now = datetime.now(UTC)
    row = await repo.record_execution(
        WorkflowExecution(
            tenant_id=tenant_id,
            workflow_id=wf.id,
            status=payload.status.value,
            trigger_source=payload.trigger_source,
            duration_ms=payload.duration_ms,
            error_message=payload.error_message,
            payload_json=payload.payload_json,
            started_at=now,
            finished_at=now,
        )
    )
    await session.commit()
    return WorkflowExecutionDTO(
        **WorkflowExecutionDTO.model_validate(row).model_dump(exclude={"workflow_name"}),
        workflow_name=wf.name,
    )


@router.get("/integrations", response_model=list[IntegrationConfigDTO])
async def list_integrations(
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> list[IntegrationConfigDTO]:
    """List communication channels, n8n, email, and AI provider integrations."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="workflows:read",
    )
    rows = await AutomationRepository(session).list_integrations(tenant_id)
    return [IntegrationConfigDTO.model_validate(r) for r in rows]


@router.patch("/integrations/{provider}", response_model=IntegrationConfigDTO)
async def update_integration(
    provider: str,
    payload: IntegrationUpdateRequest,
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    principal: AuthenticatedPrincipal | None = Depends(get_optional_principal),
    settings: Settings = Depends(get_app_settings),
    session: AsyncSession = Depends(get_db_session),
) -> IntegrationConfigDTO:
    """Update non-secret integration toggles and configuration."""
    tenant_id = await authorize_tenant_access(
        session=session,
        tenant_slug=tenant_slug,
        principal=principal,
        settings=settings,
        permission="workflows:write",
    )
    row = await AutomationRepository(session).get_integration_by_provider(tenant_id, provider)
    if row is None:
        raise ResourceNotFoundError(f"Integration '{provider}' was not found.")
    if payload.is_enabled is not None:
        row.is_enabled = payload.is_enabled
    if payload.status is not None:
        row.status = payload.status
    if payload.config_json is not None:
        row.config_json = {**row.config_json, **payload.config_json}
    await session.commit()
    return IntegrationConfigDTO.model_validate(row)
