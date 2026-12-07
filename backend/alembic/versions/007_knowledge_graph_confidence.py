"""Persist knowledge graph confidence scores.

Revision ID: 007_knowledge_graph_confidence
Revises: 006_knowledge_graph
"""
from alembic import op
import sqlalchemy as sa


revision = "007_knowledge_graph_confidence"
down_revision = "006_knowledge_graph"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("UPDATE kg_entities SET entity_type = LOWER(entity_type)")
    op.execute("UPDATE kg_relationships SET relationship_type = LOWER(relationship_type)")

    op.add_column(
        "kg_entities",
        sa.Column("confidence", sa.Float(), nullable=False, server_default=sa.text("0.7")),
    )
    op.alter_column("kg_entities", "confidence", server_default=None)

    op.add_column(
        "kg_relationships",
        sa.Column("confidence", sa.Float(), nullable=False, server_default=sa.text("0.6")),
    )
    op.alter_column("kg_relationships", "confidence", server_default=None)


def downgrade() -> None:
    op.drop_column("kg_relationships", "confidence")
    op.drop_column("kg_entities", "confidence")
