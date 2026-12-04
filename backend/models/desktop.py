"""
Desktop Companion models for Phase 5.

Manages local file system monitoring, sync status, and desktop agent communication.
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
    BigInteger,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from core.database import Base


class DesktopClientStatus(str, enum.Enum):
    """Desktop client connection status."""
    ONLINE = "online"
    OFFLINE = "offline"
    SYNCING = "syncing"
    ERROR = "error"


class SyncStatus(str, enum.Enum):
    """File sync status."""
    PENDING = "pending"
    SYNCING = "syncing"
    SYNCED = "synced"
    CONFLICT = "conflict"
    ERROR = "error"
    IGNORED = "ignored"


class WatchEventType(str, enum.Enum):
    """File system watch event types."""
    CREATED = "created"
    MODIFIED = "modified"
    DELETED = "deleted"
    MOVED = "moved"


class DesktopClient(Base):
    """Registered desktop client/agent."""
    
    __tablename__ = "desktop_clients"
    __table_args__ = (
        Index("ix_desktop_clients_user_id", "user_id"),
        Index("ix_desktop_clients_status", "status"),
        Index("ix_desktop_clients_last_seen", "last_seen"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    user_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    platform: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    platform_version: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
    )
    client_version: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    status: Mapped[DesktopClientStatus] = mapped_column(
        Enum(DesktopClientStatus, native_enum=False),
        default=DesktopClientStatus.OFFLINE,
        nullable=False,
    )
    last_seen: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_sync: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    config: Mapped[dict] = mapped_column(
        JSONB,
        default=dict,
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
    user: Mapped["User"] = relationship(
        "User",
        back_populates="desktop_clients",
    )
    watched_folders: Mapped[list["WatchedFolder"]] = relationship(
        "WatchedFolder",
        back_populates="client",
        cascade="all, delete-orphan",
    )
    sync_items: Mapped[list["SyncItem"]] = relationship(
        "SyncItem",
        back_populates="client",
        cascade="all, delete-orphan",
    )


class WatchedFolder(Base):
    """Folder being watched for changes."""
    
    __tablename__ = "watched_folders"
    __table_args__ = (
        Index("ix_watched_folders_client_id", "client_id"),
        Index("ix_watched_folders_workspace_id", "workspace_id"),
        Index("ix_watched_folders_path", "path"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    client_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("desktop_clients.id", ondelete="CASCADE"),
        nullable=False,
    )
    workspace_id: Mapped[UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
    )
    path: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )
    name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    recursive: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    include_patterns: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
    )
    exclude_patterns: Mapped[list[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=False,
    )
    max_file_size: Mapped[int] = mapped_column(
        BigInteger,
        default=100 * 1024 * 1024,  # 100MB
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    last_scan: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    file_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
    )
    total_size: Mapped[int] = mapped_column(
        BigInteger,
        default=0,
        nullable=False,
    )
    config: Mapped[dict] = mapped_column(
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
    client: Mapped["DesktopClient"] = relationship(
        "DesktopClient",
        back_populates="watched_folders",
    )
    workspace: Mapped["Workspace | None"] = relationship(
        "Workspace",
        back_populates="watched_folders",
    )
    sync_items: Mapped[list["SyncItem"]] = relationship(
        "SyncItem",
        back_populates="watched_folder",
        cascade="all, delete-orphan",
    )


class SyncItem(Base):
    """File or folder pending sync."""
    
    __tablename__ = "sync_items"
    __table_args__ = (
        Index("ix_sync_items_client_id", "client_id"),
        Index("ix_sync_items_watched_folder_id", "watched_folder_id"),
        Index("ix_sync_items_status", "status"),
        Index("ix_sync_items_local_path", "local_path"),
        Index("ix_sync_items_remote_path", "remote_path"),
        Index("ix_sync_items_content_hash", "content_hash"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    client_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("desktop_clients.id", ondelete="CASCADE"),
        nullable=False,
    )
    watched_folder_id: Mapped[UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("watched_folders.id", ondelete="SET NULL"),
        nullable=True,
    )
    workspace_id: Mapped[UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("workspaces.id", ondelete="SET NULL"),
        nullable=True,
    )
    local_path: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )
    relative_path: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )
    remote_path: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )
    status: Mapped[SyncStatus] = mapped_column(
        Enum(SyncStatus, native_enum=False),
        default=SyncStatus.PENDING,
        nullable=False,
    )
    content_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
    )
    size: Mapped[int] = mapped_column(
        BigInteger,
        default=0,
        nullable=False,
    )
    mime_type: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
    )
    last_modified_local: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_modified_remote: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    last_sync_attempt: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )
    retry_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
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
    client: Mapped["DesktopClient"] = relationship(
        "DesktopClient",
        back_populates="sync_items",
    )
    watched_folder: Mapped["WatchedFolder | None"] = relationship(
        "WatchedFolder",
        back_populates="sync_items",
    )
    workspace: Mapped["Workspace | None"] = relationship(
        "Workspace",
        back_populates="sync_items",
    )


class WatchEvent(Base):
    """File system watch event log."""
    
    __tablename__ = "watch_events"
    __table_args__ = (
        Index("ix_watch_events_client_id", "client_id"),
        Index("ix_watch_events_watched_folder_id", "watched_folder_id"),
        Index("ix_watch_events_event_type", "event_type"),
        Index("ix_watch_events_created_at", "created_at"),
        Index("ix_watch_events_path", "path"),
    )
    
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )
    client_id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("desktop_clients.id", ondelete="CASCADE"),
        nullable=False,
    )
    watched_folder_id: Mapped[UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("watched_folders.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[WatchEventType] = mapped_column(
        Enum(WatchEventType, native_enum=False),
        nullable=False,
    )
    path: Mapped[str] = mapped_column(
        String(1000),
        nullable=False,
    )
    old_path: Mapped[str | None] = mapped_column(
        String(1000),
        nullable=True,
    )
    is_directory: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
    )
    size: Mapped[int | None] = mapped_column(
        BigInteger,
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
    
    # Relationships
    client: Mapped["DesktopClient"] = relationship(
        "DesktopClient",
    )
    watched_folder: Mapped["WatchedFolder | None"] = relationship(
        "WatchedFolder",
    )