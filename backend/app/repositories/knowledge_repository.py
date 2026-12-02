"""Tenant-isolated repository for KnowledgeDocuments and DocumentChunks."""

from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import DocumentChunk, KnowledgeDocument


class KnowledgeRepository:
    """Manages persistence and retrieval queries for tenant knowledge bases."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_slug(self, tenant_id: UUID, slug: str) -> KnowledgeDocument | None:
        """Fetch a tenant-scoped document by unique slug."""
        stmt = select(KnowledgeDocument).where(
            KnowledgeDocument.tenant_id == tenant_id,
            KnowledgeDocument.slug == slug,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_by_id(self, tenant_id: UUID, document_id: UUID) -> KnowledgeDocument | None:
        """Fetch a tenant-scoped document by UUID."""
        stmt = select(KnowledgeDocument).where(
            KnowledgeDocument.tenant_id == tenant_id,
            KnowledgeDocument.id == document_id,
        )
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def list_documents(
        self, tenant_id: UUID, category: str | None = None
    ) -> list[KnowledgeDocument]:
        """List active documents belonging to a tenant."""
        stmt = select(KnowledgeDocument).where(
            KnowledgeDocument.tenant_id == tenant_id,
            KnowledgeDocument.is_active.is_(True),
        )
        if category:
            stmt = stmt.where(KnowledgeDocument.category == category)
        stmt = stmt.order_by(KnowledgeDocument.slug)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())

    async def replace_chunks(
        self,
        tenant_id: UUID,
        document_id: UUID,
        chunks: list[DocumentChunk],
    ) -> None:
        """Atomically replace all indexed chunks for a document."""
        await self._session.execute(
            delete(DocumentChunk).where(
                DocumentChunk.tenant_id == tenant_id,
                DocumentChunk.document_id == document_id,
            )
        )
        for chunk in chunks:
            self._session.add(chunk)
        await self._session.flush()

    async def delete_document(self, tenant_id: UUID, document_id: UUID) -> bool:
        """Delete a tenant-scoped document and cascade its chunks."""
        doc = await self.get_by_id(tenant_id, document_id)
        if doc is None:
            return False
        await self._session.delete(doc)
        await self._session.flush()
        return True

    async def list_active_chunks_with_docs(
        self,
        tenant_id: UUID,
        category: str | None = None,
    ) -> list[tuple[DocumentChunk, KnowledgeDocument]]:
        """Load active tenant chunks joined with their parent document metadata."""
        stmt = (
            select(DocumentChunk, KnowledgeDocument)
            .join(KnowledgeDocument, DocumentChunk.document_id == KnowledgeDocument.id)
            .where(
                DocumentChunk.tenant_id == tenant_id,
                KnowledgeDocument.tenant_id == tenant_id,
                KnowledgeDocument.is_active.is_(True),
            )
        )
        if category:
            stmt = stmt.where(KnowledgeDocument.category == category)
        result = await self._session.execute(stmt)
        return [(row[0], row[1]) for row in result.all()]
