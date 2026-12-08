"""Tenant-scoped repository for n8n workflows, execution logs, and integrations."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.automation import IntegrationConfig, WorkflowExecution, WorkflowRegistry


class AutomationRepository:
    """Data access layer for n8n workflow metadata, executions, and integrations."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_workflows(self, tenant_id: UUID) -> list[WorkflowRegistry]:
        """List registered n8n workflows ordered by workflow_key."""
        stmt = (
            select(WorkflowRegistry)
            .where(WorkflowRegistry.tenant_id == tenant_id)
            .order_by(WorkflowRegistry.workflow_key.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_workflow_by_id(
        self, tenant_id: UUID, workflow_id: UUID
    ) -> WorkflowRegistry | None:
        """Fetch a workflow entry by ID inside tenant scope."""
        stmt = select(WorkflowRegistry).where(
            WorkflowRegistry.tenant_id == tenant_id,
            WorkflowRegistry.id == workflow_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_workflow_by_key(
        self, tenant_id: UUID, workflow_key: str
    ) -> WorkflowRegistry | None:
        """Fetch a workflow entry by unique key inside tenant scope."""
        stmt = select(WorkflowRegistry).where(
            WorkflowRegistry.tenant_id == tenant_id,
            WorkflowRegistry.workflow_key == workflow_key,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_executions(
        self,
        tenant_id: UUID,
        workflow_id: UUID | None = None,
        limit: int = 100,
    ) -> list[WorkflowExecution]:
        """List recent workflow executions newest first."""
        stmt = select(WorkflowExecution).where(WorkflowExecution.tenant_id == tenant_id)
        if workflow_id is not None:
            stmt = stmt.where(WorkflowExecution.workflow_id == workflow_id)
        stmt = stmt.order_by(WorkflowExecution.started_at.desc()).limit(limit)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def record_execution(self, execution: WorkflowExecution) -> WorkflowExecution:
        """Insert a workflow execution log entry."""
        self._session.add(execution)
        await self._session.flush()
        return execution

    async def list_integrations(self, tenant_id: UUID) -> list[IntegrationConfig]:
        """List all integration configurations for a tenant."""
        stmt = (
            select(IntegrationConfig)
            .where(IntegrationConfig.tenant_id == tenant_id)
            .order_by(IntegrationConfig.category.asc(), IntegrationConfig.display_name.asc())
        )
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def get_integration_by_provider(
        self, tenant_id: UUID, provider: str
    ) -> IntegrationConfig | None:
        """Fetch a single integration record by provider key."""
        stmt = select(IntegrationConfig).where(
            IntegrationConfig.tenant_id == tenant_id,
            IntegrationConfig.provider == provider,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()
