"""Pydantic schemas for Knowledge Base ingestion and Hybrid RAG search."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.rag.protocols import RetrievalMode


class KnowledgeDocumentCreate(BaseModel):
    """Request payload for creating or updating a knowledge document."""

    tenant_slug: str = Field(default="nile-mart", min_length=2, max_length=64)
    slug: str = Field(min_length=2, max_length=96, pattern=r"^[a-z0-9\-_]+$")
    title: str = Field(min_length=2, max_length=200)
    category: str = Field(min_length=2, max_length=64)
    language: str = Field(default="multilingual", max_length=16)
    source_name: str = Field(default="nilemart-policy", max_length=128)
    content: str = Field(min_length=10, max_length=25000)
    metadata: dict[str, Any] = Field(default_factory=dict)


class KnowledgeDocumentDTO(BaseModel):
    """Serialized knowledge document metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    slug: str
    title: str
    category: str
    language: str
    source_name: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class KnowledgeIngestResponse(BaseModel):
    """Response returned after chunking and embedding a document."""

    document: KnowledgeDocumentDTO
    chunks_indexed: int
    embedding_provider: str


class KnowledgeSearchRequest(BaseModel):
    """Interactive Hybrid RAG search request for debugging and X-Ray testing."""

    tenant_slug: str = Field(default="nile-mart", min_length=2, max_length=64)
    query: str = Field(min_length=2, max_length=1000)
    top_k: int = Field(default=4, ge=1, le=10)
    mode: RetrievalMode = Field(default=RetrievalMode.HYBRID_RRF_RERANK)
    category: str | None = None


class KnowledgeSearchHitDTO(BaseModel):
    """Single retrieved chunk with transparent hybrid scoring breakdown."""

    chunk_id: UUID
    document_id: UUID
    document_slug: str
    document_title: str
    category: str
    snippet: str
    dense_score: float
    lexical_score: float
    rrf_score: float
    rerank_score: float


class KnowledgeSearchResponse(BaseModel):
    """Search response exposing retrieval mode and ranked hits."""

    query: str
    mode: RetrievalMode
    total_hits: int
    hits: list[KnowledgeSearchHitDTO]
