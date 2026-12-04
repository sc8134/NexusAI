"""
Repository models for code intelligence.
"""
import enum
from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    String,
    Text,
    Integer,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Boolean,
    JSON,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database import Base


class RepositoryStatus(str, enum.Enum):
    """Repository processing status."""
    PENDING = "pending"
    CLONING = "cloning"
    PARSING = "parsing"
    ANALYZING = "analyzing"
    INDEXED = "indexed"
    FAILED = "failed"


class RepositoryType(str, enum.Enum):
    """Repository source type."""
    LOCAL = "local"
    GITHUB = "github"
    GITLAB = "gitlab"
    BITBUCKET = "bitbucket"


class Language(str, enum.Enum):
    """Supported programming languages."""
    PYTHON = "python"
    JAVASCRIPT = "javascript"
    TYPESCRIPT = "typescript"
    GO = "go"
    RUST = "rust"
    JAVA = "java"
    CPP = "cpp"
    CSHARP = "csharp"
    RUBY = "ruby"
    PHP = "php"
    SWIFT = "swift"
    KOTLIN = "kotlin"
    SCALA = "scala"
    OTHER = "other"


class Repository(Base):
    """Repository model representing a code repository."""
    
    __tablename__ = "repositories"
    __table_args__ = (
        Index("ix_repositories_workspace_id", "workspace_id"),
        Index("ix_repositories_status", "status"),
        Index("ix_repositories_created_at", "created_at"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    workspace_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    repository_type: Mapped[RepositoryType] = mapped_column(
        Enum(RepositoryType, native_enum=False),
        default=RepositoryType.LOCAL,
        nullable=False,
    )
    source_url: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )
    local_path: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )
    default_branch: Mapped[str] = mapped_column(
        String(100),
        default="main",
        nullable=False,
    )
    commit_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    status: Mapped[RepositoryStatus] = mapped_column(
        Enum(RepositoryStatus, native_enum=False),
        default=RepositoryStatus.PENDING,
        nullable=False,
    )
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    metadata_: Mapped[dict] = mapped_column(
        "metadata",
        JSONB,
        default=dict,
        nullable=False,
    )
    language_stats: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
        nullable=False,
    )
    file_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    total_lines: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    indexed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    
    # Relationships
    workspace: Mapped["Workspace"] = relationship(
        "Workspace",
        back_populates="repositories",
    )
    files: Mapped[list["RepositoryFile"]] = relationship(
        "RepositoryFile",
        back_populates="repository",
        cascade="all, delete-orphan",
    )
    symbols: Mapped[list["CodeSymbol"]] = relationship(
        "CodeSymbol",
        back_populates="repository",
        cascade="all, delete-orphan",
    )
    docs: Mapped[list["RepositoryDocumentation"]] = relationship(
        "RepositoryDocumentation",
        back_populates="repository",
        cascade="all, delete-orphan",
    )


class RepositoryFile(Base):
    """Individual file within a repository."""
    
    __tablename__ = "repository_files"
    __table_args__ = (
        Index("ix_repository_files_repository_id", "repository_id"),
        Index("ix_repository_files_path", "path"),
        Index("ix_repository_files_language", "language"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    repository_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    path: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )
    relative_path: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )
    language: Mapped[Language] = mapped_column(
        Enum(Language, native_enum=False),
        default=Language.OTHER,
        nullable=False,
    )
    size_bytes: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    line_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )
    is_binary: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    is_generated: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    metadata_: Mapped[dict] = mapped_column(
        "metadata",
        JSONB,
        default=dict,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    
    # Relationships
    repository: Mapped["Repository"] = relationship(
        "Repository",
        back_populates="files",
    )
    symbols: Mapped[list["CodeSymbol"]] = relationship(
        "CodeSymbol",
        back_populates="file",
        cascade="all, delete-orphan",
    )


class SymbolKind(str, enum.Enum):
    """Kind of code symbol."""
    MODULE = "module"
    CLASS = "class"
    INTERFACE = "interface"
    FUNCTION = "function"
    METHOD = "method"
    PROPERTY = "property"
    VARIABLE = "variable"
    CONSTANT = "constant"
    ENUM = "enum"
    STRUCT = "struct"
    TRAIT = "trait"
    TYPE_ALIAS = "type_alias"
    NAMESPACE = "namespace"
    IMPORT = "import"
    EXPORT = "export"


class CodeSymbol(Base):
    """Extracted code symbol (class, function, variable, etc.)."""
    
    __tablename__ = "code_symbols"
    __table_args__ = (
        Index("ix_code_symbols_repository_id", "repository_id"),
        Index("ix_code_symbols_file_id", "file_id"),
        Index("ix_code_symbols_name", "name"),
        Index("ix_code_symbols_kind", "kind"),
        Index("ix_code_symbols_parent_id", "parent_id"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    repository_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    file_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repository_files.id", ondelete="CASCADE"),
        nullable=False,
    )
    parent_id: Mapped[UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("code_symbols.id", ondelete="CASCADE"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    qualified_name: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )
    kind: Mapped[SymbolKind] = mapped_column(
        Enum(SymbolKind, native_enum=False),
        nullable=False,
    )
    signature: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    docstring: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    start_line: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    end_line: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    start_column: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    end_column: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    visibility: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    is_async: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    is_static: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    is_abstract: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    decorators: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
    )
    type_annotation: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
    )
    metadata_: Mapped[dict] = mapped_column(
        "metadata",
        JSONB,
        default=dict,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    
    # Relationships
    repository: Mapped["Repository"] = relationship(
        "Repository",
        back_populates="symbols",
    )
    file: Mapped["RepositoryFile"] = relationship(
        "RepositoryFile",
        back_populates="symbols",
    )
    parent: Mapped["CodeSymbol | None"] = relationship(
        "CodeSymbol",
        back_populates="children",
        remote_side="CodeSymbol.id",
    )
    children: Mapped[list["CodeSymbol"]] = relationship(
        "CodeSymbol",
        back_populates="parent",
        cascade="all, delete-orphan",
    )
    # Outgoing references (source_symbol_id -> this symbol)
    references: Mapped[list["SymbolReference"]] = relationship(
        "SymbolReference",
        back_populates="source_symbol",
        foreign_keys="SymbolReference.source_symbol_id",
        cascade="all, delete-orphan",
    )
    # Incoming references (target_symbol_id -> this symbol)
    referenced_by: Mapped[list["SymbolReference"]] = relationship(
        "SymbolReference",
        back_populates="target_symbol",
        foreign_keys="SymbolReference.target_symbol_id",
        cascade="all, delete-orphan",
    )


class ReferenceKind(str, enum.Enum):
    """Kind of symbol reference."""
    CALL = "call"
    INSTANTIATION = "instantiation"
    INHERITANCE = "inheritance"
    IMPLEMENTATION = "implementation"
    IMPORT = "import"
    TYPE_REFERENCE = "type_reference"
    DECORATOR = "decorator"
    ASSIGNMENT = "assignment"
    ACCESS = "access"


class SymbolReference(Base):
    """Reference from one symbol to another."""
    
    __tablename__ = "symbol_references"
    __table_args__ = (
        Index("ix_symbol_references_source_id", "source_symbol_id"),
        Index("ix_symbol_references_target_id", "target_symbol_id"),
        Index("ix_symbol_references_kind", "kind"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    source_symbol_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("code_symbols.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_symbol_id: Mapped[UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("code_symbols.id", ondelete="SET NULL"),
        nullable=True,
    )
    target_name: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    target_qualified_name: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )
    kind: Mapped[ReferenceKind] = mapped_column(
        Enum(ReferenceKind, native_enum=False),
        nullable=False,
    )
    file_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repository_files.id", ondelete="CASCADE"),
        nullable=False,
    )
    line: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )
    column: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    context: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    
    # Relationships
    source_symbol: Mapped["CodeSymbol"] = relationship(
        "CodeSymbol",
        back_populates="references",
        foreign_keys=[source_symbol_id],
    )
    target_symbol: Mapped["CodeSymbol | None"] = relationship(
        "CodeSymbol",
        back_populates="referenced_by",
        foreign_keys=[target_symbol_id],
    )
    file: Mapped["RepositoryFile"] = relationship(
        "RepositoryFile",
    )


class DocumentationType(str, enum.Enum):
    """Type of generated documentation."""
    OVERVIEW = "overview"
    ARCHITECTURE = "architecture"
    API_REFERENCE = "api_reference"
    MODULE_GUIDE = "module_guide"
    CLASS_GUIDE = "class_guide"
    FUNCTION_GUIDE = "function_guide"
    DEPENDENCY_GRAPH = "dependency_graph"
    USAGE_EXAMPLE = "usage_example"


class RepositoryDocumentation(Base):
    """Auto-generated documentation for repository."""
    
    __tablename__ = "repository_documentation"
    __table_args__ = (
        Index("ix_repository_documentation_repository_id", "repository_id"),
        Index("ix_repository_documentation_type", "doc_type"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    repository_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    doc_type: Mapped[DocumentationType] = mapped_column(
        Enum(DocumentationType, native_enum=False),
        nullable=False,
    )
    title: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    format: Mapped[str] = mapped_column(
        String(50),
        default="markdown",
        nullable=False,
    )
    target_symbols: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
    )
    metadata_: Mapped[dict] = mapped_column(
        "metadata",
        JSONB,
        default=dict,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    
    # Relationships
    repository: Mapped["Repository"] = relationship(
        "Repository",
        back_populates="docs",
    )


class ArchitectureNode(Base):
    """Node in the architecture graph (module, component, service)."""
    
    __tablename__ = "architecture_nodes"
    __table_args__ = (
        Index("ix_architecture_nodes_repository_id", "repository_id"),
        Index("ix_architecture_nodes_kind", "kind"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    repository_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
    )
    qualified_name: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    file_ids: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
    )
    symbol_ids: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
    )
    metadata_: Mapped[dict] = mapped_column(
        "metadata",
        JSONB,
        default=dict,
        nullable=False,
    )
    x: Mapped[float | None] = mapped_column(
        nullable=True,
    )
    y: Mapped[float | None] = mapped_column(
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class ArchitectureEdge(Base):
    """Edge in the architecture graph (dependency, call, data flow)."""
    
    __tablename__ = "architecture_edges"
    __table_args__ = (
        Index("ix_architecture_edges_repository_id", "repository_id"),
        Index("ix_architecture_edges_source", "source_id"),
        Index("ix_architecture_edges_target", "target_id"),
        Index("ix_architecture_edges_kind", "kind"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    repository_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("repositories.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("architecture_nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    target_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("architecture_nodes.id", ondelete="CASCADE"),
        nullable=False,
    )
    kind: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    weight: Mapped[float] = mapped_column(
        default=1.0,
        nullable=False,
    )
    metadata_: Mapped[dict] = mapped_column(
        "metadata",
        JSONB,
        default=dict,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )