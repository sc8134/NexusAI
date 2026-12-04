"""
Knowledge Graph tables for Phase 6.

Revision ID: 006_knowledge_graph
Revises: 005_desktop_companion
Create Date: 2026-12-04
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import UUID, JSONB

# revision identifiers
revision = '006_knowledge_graph'
down_revision = '005_desktop_companion'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Create entity_type enum
    op.execute("""
        CREATE TYPE entity_type_enum AS ENUM (
            'person', 'organization', 'location', 'concept',
            'technology', 'date', 'topic', 'other'
        )
    """)

    # Create relationship_type enum
    op.execute("""
        CREATE TYPE relationship_type_enum AS ENUM (
            'mentions', 'related_to', 'part_of', 'created_by',
            'used_by', 'located_in', 'co_occurs'
        )
    """)

    # Create kg_entities table
    op.create_table(
        "kg_entities",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("name", sa.String(500), nullable=False),
        sa.Column("entity_type", sa.Enum("person", "organization", "location", "concept", "technology", "date", "topic", "other", name="entity_type_enum", native_enum=False), default="other", nullable=False),
        sa.Column("description", sa.Text, nullable=True),
        sa.Column("frequency", sa.Integer, default=1, nullable=False),
        sa.Column("metadata", JSONB, default=dict, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_kg_entities_workspace_id", "kg_entities", ["workspace_id"])
    op.create_index("ix_kg_entities_type", "kg_entities", ["entity_type"])
    op.create_index("ix_kg_entities_name", "kg_entities", ["name"])

    # Create kg_relationships table
    op.create_table(
        "kg_relationships",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("workspace_id", UUID(as_uuid=True), sa.ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
        sa.Column("source_entity_id", UUID(as_uuid=True), sa.ForeignKey("kg_entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target_entity_id", UUID(as_uuid=True), sa.ForeignKey("kg_entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("relationship_type", sa.Enum("mentions", "related_to", "part_of", "created_by", "used_by", "located_in", "co_occurs", name="relationship_type_enum", native_enum=False), default="related_to", nullable=False),
        sa.Column("weight", sa.Float, default=1.0, nullable=False),
        sa.Column("metadata", JSONB, default=dict, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_kg_relationships_workspace_id", "kg_relationships", ["workspace_id"])
    op.create_index("ix_kg_relationships_source", "kg_relationships", ["source_entity_id"])
    op.create_index("ix_kg_relationships_target", "kg_relationships", ["target_entity_id"])

    # Create kg_entity_documents table
    op.create_table(
        "kg_entity_documents",
        sa.Column("id", UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("entity_id", UUID(as_uuid=True), sa.ForeignKey("kg_entities.id", ondelete="CASCADE"), nullable=False),
        sa.Column("document_id", UUID(as_uuid=True), sa.ForeignKey("documents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("frequency", sa.Integer, default=1, nullable=False),
    )
    op.create_index("ix_kg_entity_documents_entity_id", "kg_entity_documents", ["entity_id"])
    op.create_index("ix_kg_entity_documents_document_id", "kg_entity_documents", ["document_id"])


def downgrade() -> None:
    op.drop_index("ix_kg_entity_documents_document_id", table_name="kg_entity_documents")
    op.drop_index("ix_kg_entity_documents_entity_id", table_name="kg_entity_documents")
    op.drop_table("kg_entity_documents")

    op.drop_index("ix_kg_relationships_target", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_source", table_name="kg_relationships")
    op.drop_index("ix_kg_relationships_workspace_id", table_name="kg_relationships")
    op.drop_table("kg_relationships")

    op.drop_index("ix_kg_entities_name", table_name="kg_entities")
    op.drop_index("ix_kg_entities_type", table_name="kg_entities")
    op.drop_index("ix_kg_entities_workspace_id", table_name="kg_entities")
    op.drop_table("kg_entities")

    op.execute("DROP TYPE relationship_type_enum")
    op.execute("DROP TYPE entity_type_enum")