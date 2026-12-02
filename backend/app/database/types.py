"""Custom cross-dialect SQLAlchemy column types (PostgreSQL pgvector + SQLite JSON)."""

from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import JSON, Dialect
from sqlalchemy.types import TypeDecorator

EMBEDDING_DIMENSIONS = 256


class EmbeddingVector(TypeDecorator[list[float]]):
    """Stores pgvector(N) on PostgreSQL and JSON float arrays on SQLite for fast tests."""

    impl = JSON
    cache_ok = True

    def __init__(self, dimensions: int = EMBEDDING_DIMENSIONS) -> None:
        super().__init__()
        self.dimensions = dimensions

    def load_dialect_impl(self, dialect: Dialect) -> Any:
        """Select native pgvector type on PostgreSQL and JSON elsewhere."""
        if dialect.name == "postgresql":
            return dialect.type_descriptor(Vector(self.dimensions))
        return dialect.type_descriptor(JSON())

    def process_bind_param(
        self, value: list[float] | None, dialect: Dialect
    ) -> list[float] | None:
        """Validate embedding vector length before persistence."""
        if value is None:
            return None
        if len(value) != self.dimensions:
            raise ValueError(f"Expected {self.dimensions}-dim vector, got {len(value)}")
        return [float(x) for x in value]

    def process_result_value(
        self, value: Any, dialect: Dialect
    ) -> list[float] | None:
        """Normalize pgvector or JSON output into a plain Python float list."""
        if value is None:
            return None
        return [float(x) for x in value]
