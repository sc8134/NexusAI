"""
Chunk model for document segmentation and vector embeddings.
Uses pgvector for semantic search capabilities (PostgreSQL).
Falls back to JSON storage for SQLite (development).
"""
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    String,
    Text,
    Integer,
    DateTime,
    ForeignKey,
    Index,
    LargeBinary,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.config import settings
from core.database import Base


# Use pgvector for PostgreSQL, JSON for SQLite
is_sqlite = settings.DATABASE_URL.startswith("sqlite")

if not is_sqlite:
    try:
        from pgvector.sqlalchemy import Vector
        EMBEDDING_TYPE = Vector(768)  # nomic-embed-text (Ollama) dimension
    except ImportError:
        EMBEDDING_TYPE = LargeBinary
else:
    EMBEDDING_TYPE = Text  # Store as JSON string in SQLite


class Chunk(Base):
    """Document chunk with vector embedding for semantic search."""
    
    __tablename__ = "chunks"
    __table_args__ = (
        Index("ix_chunks_document_id", "document_id"),
        Index("ix_chunks_workspace_id", "workspace_id"),
        # HNSW index for vector similarity search (created via migration, PostgreSQL only)
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    document_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    token_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    embedding: Mapped[list[float] | None] = mapped_column(
        EMBEDDING_TYPE,
        nullable=True,
    )
    metadata_: Mapped[dict] = mapped_column(
        "metadata",
        JSONB if not is_sqlite else Text,
        default=dict,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    
    # Relationships
    document: Mapped["Document"] = relationship(
        "Document",
        back_populates="chunks",
    )
    
    def __repr__(self) -> str:
        return f"<Chunk(id={self.id}, document_id={self.document_id}, index={self.chunk_index})>"