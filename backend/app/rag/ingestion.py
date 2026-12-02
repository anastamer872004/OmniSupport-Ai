"""Document ingestion pipeline: chunking, Arabic normalization, and embedding storage."""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.rag.chunker import RecursiveTextChunker
from app.rag.protocols import EmbeddingProvider
from app.repositories.knowledge_repository import KnowledgeRepository


class KnowledgeIngestionService:
    """Ingests and re-indexes knowledge documents into vector + lexical chunks."""

    def __init__(
        self,
        session: AsyncSession,
        embedding_provider: EmbeddingProvider,
        chunker: RecursiveTextChunker | None = None,
    ) -> None:
        self._session = session
        self._repo = KnowledgeRepository(session)
        self._embeddings = embedding_provider
        self._chunker = chunker or RecursiveTextChunker()

    async def upsert_document(
        self,
        tenant_id: UUID,
        slug: str,
        title: str,
        category: str,
        content: str,
        language: str = "multilingual",
        source_name: str = "nilemart-policy",
        metadata: dict[str, object] | None = None,
    ) -> tuple[KnowledgeDocument, int]:
        """Create or update a document and re-index all of its vector chunks."""
        doc = await self._repo.get_by_slug(tenant_id, slug)
        if doc is None:
            doc = KnowledgeDocument(
                tenant_id=tenant_id,
                slug=slug,
                title=title,
                category=category,
                language=language,
                source_name=source_name,
                content=content,
                metadata_json=metadata or {},
                is_active=True,
            )
            self._session.add(doc)
            await self._session.flush()
        else:
            doc.title = title
            doc.category = category
            doc.language = language
            doc.source_name = source_name
            doc.content = content
            doc.metadata_json = metadata or {}
            doc.is_active = True

        text_chunks = self._chunker.chunk(content)
        vectors = await self._embeddings.embed_texts([c.content for c in text_chunks])

        orm_chunks = [
            DocumentChunk(
                tenant_id=tenant_id,
                document_id=doc.id,
                chunk_index=tc.chunk_index,
                content=tc.content,
                normalized_content=tc.normalized_content,
                token_count=tc.token_count,
                embedding=vec,
                metadata_json={"slug": slug, "category": category},
            )
            for tc, vec in zip(text_chunks, vectors, strict=True)
        ]
        await self._repo.replace_chunks(tenant_id, doc.id, orm_chunks)
        return doc, len(orm_chunks)
