"""
Knowledge Graph models: Phase 6.

Stores extracted entities and their relationships across documents/workspaces.
"""
import enum
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    String, Text, Float, DateTime, Enum, ForeignKey, Index, Integer
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database import Base, GUID as UUID, JSONType as JSONB


class EntityType(str, enum.Enum):
    PERSON = "person"
    ORGANIZATION = "organization"
    LOCATION = "location"
    PROJECT = "project"
    CONCEPT = "concept"
    TECHNOLOGY = "technology"
    DATE = "date"
    TOPIC = "topic"
    OTHER = "other"


class RelationshipType(str, enum.Enum):
    MENTIONS = "mentions"
    RELATED_TO = "related_to"
    PART_OF = "part_of"
    CREATED_BY = "created_by"
    USED_BY = "used_by"
    LOCATED_IN = "located_in"
    CO_OCCURS = "co_occurs"
    USES = "uses"
    DEPENDS_ON = "depends_on"
    WORKS_AT = "works_at"


class Entity(Base):
    __tablename__ = "kg_entities"
    __table_args__ = (
        Index("ix_kg_entities_workspace_id", "workspace_id"),
        Index("ix_kg_entities_type", "entity_type"),
        Index("ix_kg_entities_name", "name"),
    )

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    entity_type: Mapped[EntityType] = mapped_column(
        Enum(
            EntityType,
            native_enum=False,
            values_callable=lambda enum_type: [member.value for member in enum_type],
        ),
        default=EntityType.OTHER,
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    frequency: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.7, nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    relationships_from: Mapped[list["Relationship"]] = relationship(
        "Relationship", foreign_keys="Relationship.source_entity_id",
        back_populates="source_entity", cascade="all, delete-orphan"
    )
    relationships_to: Mapped[list["Relationship"]] = relationship(
        "Relationship", foreign_keys="Relationship.target_entity_id",
        back_populates="target_entity", cascade="all, delete-orphan"
    )
    document_links: Mapped[list["EntityDocument"]] = relationship(
        "EntityDocument", back_populates="entity", cascade="all, delete-orphan"
    )


class Relationship(Base):
    __tablename__ = "kg_relationships"
    __table_args__ = (
        Index("ix_kg_relationships_workspace_id", "workspace_id"),
        Index("ix_kg_relationships_source", "source_entity_id"),
        Index("ix_kg_relationships_target", "target_entity_id"),
    )

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False
    )
    source_entity_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("kg_entities.id", ondelete="CASCADE"), nullable=False
    )
    target_entity_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("kg_entities.id", ondelete="CASCADE"), nullable=False
    )
    relationship_type: Mapped[RelationshipType] = mapped_column(
        Enum(
            RelationshipType,
            native_enum=False,
            values_callable=lambda enum_type: [member.value for member in enum_type],
        ),
        default=RelationshipType.RELATED_TO,
        nullable=False,
    )
    weight: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    confidence: Mapped[float] = mapped_column(Float, default=0.6, nullable=False)
    metadata_: Mapped[dict] = mapped_column("metadata", JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False
    )

    source_entity: Mapped["Entity"] = relationship(
        "Entity", foreign_keys=[source_entity_id], back_populates="relationships_from"
    )
    target_entity: Mapped["Entity"] = relationship(
        "Entity", foreign_keys=[target_entity_id], back_populates="relationships_to"
    )


class EntityDocument(Base):
    """Links an entity to the documents it appears in."""
    __tablename__ = "kg_entity_documents"
    __table_args__ = (
        Index("ix_kg_entity_documents_entity_id", "entity_id"),
        Index("ix_kg_entity_documents_document_id", "document_id"),
    )

    id: Mapped[UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid4)
    entity_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("kg_entities.id", ondelete="CASCADE"), nullable=False
    )
    document_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    frequency: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    entity: Mapped["Entity"] = relationship("Entity", back_populates="document_links")
