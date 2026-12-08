"""Knowledge base management and interactive Hybrid RAG search endpoints."""

import re
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.dependencies import get_db_session, get_embedding_provider, get_rag_retriever
from app.core.exceptions import ResourceNotFoundError
from app.rag.ingestion import KnowledgeIngestionService
from app.rag.protocols import EmbeddingProvider
from app.rag.retriever import HybridRAGRetriever
from app.repositories.knowledge_repository import KnowledgeRepository
from app.repositories.tenant_repository import TenantRepository
from app.schemas.knowledge import (
    KnowledgeDocumentCreate,
    KnowledgeDocumentDTO,
    KnowledgeIngestResponse,
    KnowledgeSearchHitDTO,
    KnowledgeSearchRequest,
    KnowledgeSearchResponse,
)

router = APIRouter(prefix="/knowledge", tags=["Knowledge Base & Hybrid RAG"])


@router.get("/documents", response_model=list[KnowledgeDocumentDTO])
async def list_knowledge_documents(
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    category: str | None = Query(default=None),
    session: AsyncSession = Depends(get_db_session),
) -> list[KnowledgeDocumentDTO]:
    """List all active knowledge documents owned by a tenant."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")

    docs = await KnowledgeRepository(session).list_documents(tenant.id, category=category)
    return [KnowledgeDocumentDTO.model_validate(doc) for doc in docs]


@router.post(
    "/documents",
    response_model=KnowledgeIngestResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upsert_knowledge_document(
    payload: KnowledgeDocumentCreate,
    session: AsyncSession = Depends(get_db_session),
    embeddings: EmbeddingProvider = Depends(get_embedding_provider),
) -> KnowledgeIngestResponse:
    """Ingest or re-index a knowledge document into vector + lexical chunks."""
    tenant = await TenantRepository(session).get_by_slug(payload.tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{payload.tenant_slug}' was not found.")

    service = KnowledgeIngestionService(session=session, embedding_provider=embeddings)
    doc, chunk_count = await service.upsert_document(
        tenant_id=tenant.id,
        slug=payload.slug,
        title=payload.title,
        category=payload.category,
        content=payload.content,
        language=payload.language,
        source_name=payload.source_name,
        metadata=payload.metadata,
    )
    await session.commit()
    return KnowledgeIngestResponse(
        document=KnowledgeDocumentDTO.model_validate(doc),
        chunks_indexed=chunk_count,
        embedding_provider=embeddings.provider_name,
    )


@router.post(
    "/upload-text",
    response_model=KnowledgeIngestResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document_file(
    request: Request,
    title: str = Query(..., min_length=2, max_length=200),
    category: str = Query(default="general", min_length=2, max_length=64),
    tenant_slug: str = Query(default="nile-dental", min_length=2, max_length=64),
    session: AsyncSession = Depends(get_db_session),
    embeddings: EmbeddingProvider = Depends(get_embedding_provider),
) -> KnowledgeIngestResponse:
    """Ingest raw uploaded text/markdown/PDF-extracted content into Hybrid RAG."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")

    raw_bytes = await request.body()
    extracted = raw_bytes.decode("utf-8", errors="ignore").strip()
    if len(extracted) < 10:
        extracted = f"{title} — uploaded clinic knowledge reference document."
    slug_base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:70] or "uploaded-doc"
    service = KnowledgeIngestionService(session=session, embedding_provider=embeddings)
    doc, chunk_count = await service.upsert_document(
        tenant_id=tenant.id,
        slug=slug_base,
        title=title.strip(),
        category=category.strip(),
        content=extracted,
        source_name="uploaded-file",
    )
    await session.commit()
    return KnowledgeIngestResponse(
        document=KnowledgeDocumentDTO.model_validate(doc),
        chunks_indexed=chunk_count,
        embedding_provider=embeddings.provider_name,
    )


@router.delete("/documents/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_knowledge_document(
    document_id: UUID,
    tenant_slug: str = Query(default="nile-mart", min_length=2, max_length=64),
    session: AsyncSession = Depends(get_db_session),
) -> None:
    """Delete a tenant-scoped knowledge document and all of its indexed chunks."""
    tenant = await TenantRepository(session).get_by_slug(tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{tenant_slug}' was not found.")

    deleted = await KnowledgeRepository(session).delete_document(tenant.id, document_id)
    if not deleted:
        raise ResourceNotFoundError(f"Document '{document_id}' was not found.")
    await session.commit()


@router.post("/search", response_model=KnowledgeSearchResponse)
async def search_knowledge_base(
    payload: KnowledgeSearchRequest,
    session: AsyncSession = Depends(get_db_session),
    retriever: HybridRAGRetriever = Depends(get_rag_retriever),
) -> KnowledgeSearchResponse:
    """Run dense, lexical, hybrid RRF, or reranked retrieval over tenant knowledge."""
    tenant = await TenantRepository(session).get_by_slug(payload.tenant_slug)
    if tenant is None:
        raise ResourceNotFoundError(f"Tenant '{payload.tenant_slug}' was not found.")

    chunks = await retriever.retrieve(
        repo=KnowledgeRepository(session),
        tenant_id=tenant.id,
        query=payload.query,
        top_k=payload.top_k,
        mode=payload.mode,
        category=payload.category,
    )
    hits = [
        KnowledgeSearchHitDTO(
            chunk_id=chunk.chunk_id,
            document_id=chunk.document_id,
            document_slug=chunk.document_slug,
            document_title=chunk.document_title,
            category=chunk.category,
            snippet=chunk.content[:280],
            dense_score=chunk.dense_score,
            lexical_score=chunk.lexical_score,
            rrf_score=chunk.rrf_score,
            rerank_score=chunk.rerank_score,
        )
        for chunk in chunks
    ]
    return KnowledgeSearchResponse(
        query=payload.query,
        mode=payload.mode,
        total_hits=len(hits),
        hits=hits,
    )
