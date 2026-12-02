"""Hybrid RAG retriever fusing dense cosine search and BM25 via Reciprocal Rank Fusion."""

from uuid import UUID

from app.core.constants import IntentType
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.rag.bm25 import OkapiBM25Scorer
from app.rag.protocols import EmbeddingProvider, Reranker, RetrievalMode, RetrievedChunk
from app.rag.reranker import CrossSignalReranker
from app.repositories.knowledge_repository import KnowledgeRepository

RRF_K_CONSTANT = 60
DEFAULT_TOP_K = 4
CANDIDATE_POOL_MULTIPLIER = 3


class HybridRAGRetriever:
    """Executes dense, lexical (BM25), Reciprocal Rank Fusion, and reranked retrieval."""

    def __init__(
        self,
        embedding_provider: EmbeddingProvider,
        reranker: Reranker | None = None,
        bm25_scorer: OkapiBM25Scorer | None = None,
    ) -> None:
        self._embeddings = embedding_provider
        self._reranker = reranker or CrossSignalReranker()
        self._bm25 = bm25_scorer or OkapiBM25Scorer()

    async def retrieve(
        self,
        repo: KnowledgeRepository,
        tenant_id: UUID,
        query: str,
        top_k: int = DEFAULT_TOP_K,
        mode: RetrievalMode = RetrievalMode.HYBRID_RRF_RERANK,
        intent: IntentType | None = None,
        category: str | None = None,
    ) -> list[RetrievedChunk]:
        """Retrieve ranked tenant-scoped chunks using the requested retrieval strategy."""
        rows = await repo.list_active_chunks_with_docs(tenant_id=tenant_id, category=category)
        if not rows:
            return []

        query_vec = await self._embeddings.embed_query(query)
        dense_scores = [self._cosine_similarity(query_vec, chunk.embedding) for chunk, _ in rows]
        lexical_scores = self._bm25.score_documents(
            query, [chunk.normalized_content for chunk, _ in rows]
        )

        if mode == RetrievalMode.DENSE_ONLY:
            return self._select_single_signal(rows, dense_scores, lexical_scores, "dense", top_k)
        if mode == RetrievalMode.LEXICAL_ONLY:
            return self._select_single_signal(rows, dense_scores, lexical_scores, "lexical", top_k)

        fused = self._fuse_rrf(rows, dense_scores, lexical_scores)
        if mode == RetrievalMode.HYBRID_RRF:
            return fused[:top_k]

        pool_size = max(top_k * CANDIDATE_POOL_MULTIPLIER, 8)
        return self._reranker.rerank(
            query=query, candidates=fused[:pool_size], top_k=top_k, intent=intent
        )

    @staticmethod
    def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
        """Compute dot product for unit-normalized embedding vectors."""
        if len(vec_a) != len(vec_b):
            return 0.0
        return round(sum(a * b for a, b in zip(vec_a, vec_b, strict=True)), 6)

    @staticmethod
    def _select_single_signal(
        rows: list[tuple[DocumentChunk, KnowledgeDocument]],
        dense_scores: list[float],
        lexical_scores: list[float],
        signal: str,
        top_k: int,
    ) -> list[RetrievedChunk]:
        """Return top-k chunks ordered purely by dense or lexical score."""
        indexed = list(range(len(rows)))
        primary = dense_scores if signal == "dense" else lexical_scores
        indexed.sort(key=lambda idx: primary[idx], reverse=True)

        results: list[RetrievedChunk] = []
        for idx in indexed[:top_k]:
            if primary[idx] <= 0.0:
                continue
            chunk, doc = rows[idx]
            results.append(
                RetrievedChunk(
                    chunk_id=chunk.id,
                    document_id=doc.id,
                    document_slug=doc.slug,
                    document_title=doc.title,
                    category=doc.category,
                    content=chunk.content,
                    normalized_content=chunk.normalized_content,
                    dense_score=dense_scores[idx],
                    lexical_score=lexical_scores[idx],
                    rrf_score=primary[idx],
                    rerank_score=primary[idx],
                )
            )
        return results

    @staticmethod
    def _fuse_rrf(
        rows: list[tuple[DocumentChunk, KnowledgeDocument]],
        dense_scores: list[float],
        lexical_scores: list[float],
    ) -> list[RetrievedChunk]:
        """Fuse dense and lexical rankings using Reciprocal Rank Fusion (k=60)."""
        count = len(rows)
        dense_order = sorted(range(count), key=lambda i: dense_scores[i], reverse=True)
        lexical_order = sorted(range(count), key=lambda i: lexical_scores[i], reverse=True)

        dense_ranks = {idx: rank + 1 for rank, idx in enumerate(dense_order)}
        lexical_ranks = {idx: rank + 1 for rank, idx in enumerate(lexical_order)}

        fused: list[RetrievedChunk] = []
        for idx, (chunk, doc) in enumerate(rows):
            d_rank = dense_ranks[idx]
            l_rank = lexical_ranks[idx]
            rrf = (1.0 / (RRF_K_CONSTANT + d_rank)) if dense_scores[idx] > 0.0 else 0.0
            if lexical_scores[idx] > 0.0:
                rrf += 1.0 / (RRF_K_CONSTANT + l_rank)

            fused.append(
                RetrievedChunk(
                    chunk_id=chunk.id,
                    document_id=doc.id,
                    document_slug=doc.slug,
                    document_title=doc.title,
                    category=doc.category,
                    content=chunk.content,
                    normalized_content=chunk.normalized_content,
                    dense_score=dense_scores[idx],
                    lexical_score=lexical_scores[idx],
                    rrf_score=round(rrf, 6),
                    rerank_score=round(rrf, 6),
                )
            )

        fused.sort(key=lambda item: item.rrf_score, reverse=True)
        return fused
