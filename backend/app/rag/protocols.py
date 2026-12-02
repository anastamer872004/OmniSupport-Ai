"""Protocols and typed DTOs for Hybrid RAG retrieval and reranking."""

from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from app.core.constants import IntentType


class RetrievalMode(StrEnum):
    """Selectable retrieval strategies for runtime and controlled eval ablations."""

    DENSE_ONLY = "dense_only"
    LEXICAL_ONLY = "lexical_only"
    HYBRID_RRF = "hybrid_rrf"
    HYBRID_RRF_RERANK = "hybrid_rrf_rerank"


@dataclass(frozen=True)
class RetrievedChunk:
    """Ranked knowledge chunk with transparent per-stage retrieval scores."""

    chunk_id: UUID
    document_id: UUID
    document_slug: str
    document_title: str
    category: str
    content: str
    normalized_content: str
    dense_score: float = 0.0
    lexical_score: float = 0.0
    rrf_score: float = 0.0
    rerank_score: float = 0.0


class EmbeddingProvider(Protocol):
    """Protocol for dense text embedding adapters."""

    @property
    def provider_name(self) -> str:
        """Canonical embedding provider name."""
        ...

    @property
    def dimensions(self) -> int:
        """Fixed output vector dimensionality."""
        ...

    async def embed_texts(self, texts: list[str]) -> list[list[float]]:
        """Embed a batch of document chunks into unit-normalized vectors."""
        ...

    async def embed_query(self, query: str) -> list[float]:
        """Embed a single search query into a unit-normalized vector."""
        ...


class Reranker(Protocol):
    """Protocol for second-stage candidate chunk rerankers."""

    def rerank(
        self,
        query: str,
        candidates: list[RetrievedChunk],
        top_k: int,
        intent: IntentType | None = None,
    ) -> list[RetrievedChunk]:
        """Rerank and filter candidate chunks by calibrated relevance."""
        ...
