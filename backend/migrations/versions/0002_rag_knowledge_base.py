"""Add RAG knowledge base tables (pgvector + tsvector) and trace citations.

Revision ID: 0002_rag_knowledge_base
Revises: 0001_initial_schema
Create Date: 2026-12-02 22:35:00+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision: str = "0002_rag_knowledge_base"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

EMBEDDING_DIMENSIONS = 256


def upgrade() -> None:
    """Create knowledge_documents, document_chunks with pgvector & tsvector, and trace cols."""
    is_postgres = op.get_bind().dialect.name == "postgresql"
    if is_postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")

    op.create_table(
        "knowledge_documents",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("slug", sa.String(length=96), nullable=False),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=64), nullable=False),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("source_name", sa.String(length=128), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("tenant_id", "slug", name="uq_kb_doc_tenant_slug"),
    )
    op.create_index("ix_kb_docs_tenant_id", "knowledge_documents", ["tenant_id"])
    op.create_index("ix_kb_docs_category", "knowledge_documents", ["category"])

    op.create_table(
        "document_chunks",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column(
            "tenant_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("tenants.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "document_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey("knowledge_documents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("normalized_content", sa.Text(), nullable=False),
        sa.Column("token_count", sa.Integer(), nullable=False),
        sa.Column(
            "embedding",
            Vector(EMBEDDING_DIMENSIONS) if is_postgres else sa.JSON(),
            nullable=False,
        ),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_doc_chunks_tenant_id", "document_chunks", ["tenant_id"])
    op.create_index("ix_doc_chunks_document_id", "document_chunks", ["document_id"])
    if is_postgres:
        op.execute(
            "CREATE INDEX ix_doc_chunks_fts ON document_chunks "
            "USING GIN (to_tsvector('simple', normalized_content))"
        )
        op.execute(
            "CREATE INDEX ix_doc_chunks_embedding_hnsw ON document_chunks "
            "USING hnsw (embedding vector_cosine_ops)"
        )

    op.add_column("ai_traces", sa.Column("rewritten_query", sa.String(length=512), nullable=True))
    op.add_column(
        "ai_traces",
        sa.Column("citations_json", sa.JSON(), nullable=False, server_default="[]"),
    )


def downgrade() -> None:
    """Drop trace citation columns and knowledge base tables."""
    op.drop_column("ai_traces", "citations_json")
    op.drop_column("ai_traces", "rewritten_query")
    op.drop_table("document_chunks")
    op.drop_table("knowledge_documents")
