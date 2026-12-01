"""
Fix embedding vector dimension: 1536 → 768 (nomic-embed-text / Ollama).

Revision ID: 003_fix_embedding_dimension
Revises: 002_hnsw_index
Create Date: 2025-11-30
"""
from alembic import op
import sqlalchemy as sa

# revision identifiers
revision = "003_fix_embedding_dimension"
down_revision = "002_hnsw_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Drop the HNSW index first if it exists (can't ALTER column with active index)
    op.execute("""
        DROP INDEX IF EXISTS ix_chunks_embedding_hnsw
    """)

    # Change embedding column from vector(1536) to vector(768)
    # We must cast via text because pgvector does not support direct ALTER COLUMN ... TYPE
    op.execute("""
        ALTER TABLE chunks
        ALTER COLUMN embedding TYPE vector(768)
        USING embedding::text::vector(768)
    """)

    # Recreate HNSW index with correct dimension
    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_chunks_embedding_hnsw
        ON chunks USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_chunks_embedding_hnsw")

    op.execute("""
        ALTER TABLE chunks
        ALTER COLUMN embedding TYPE vector(1536)
        USING embedding::text::vector(1536)
    """)

    op.execute("""
        CREATE INDEX IF NOT EXISTS ix_chunks_embedding_hnsw
        ON chunks USING hnsw (embedding vector_cosine_ops)
        WITH (m = 16, ef_construction = 64)
    """)
