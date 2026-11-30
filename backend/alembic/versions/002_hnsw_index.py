"""
Add HNSW index support for vector search.

Revision ID: 002_hnsw_index
Revises: 001_initial_schema
Create Date: 2024-01-15 10:00:00.000000
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# revision identifiers
revision = '002_hnsw_index'
down_revision = '001_initial_schema'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Enable pgvector extension if not already enabled
    op.execute('CREATE EXTENSION IF NOT EXISTS "pgvector"')
    op.execute('CREATE EXTENSION IF NOT EXISTS "pg_trgm"')
    
    # Note: HNSW index creation is done programmatically via vector_search_service
    # because it requires data to be present for optimal performance
    # This migration just ensures the extensions are available


def downgrade() -> None:
    # Extensions are shared, don't drop them
    pass