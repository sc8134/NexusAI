"""
Desktop Companion schemas for API requests and responses.
"""
from datetime import datetime
from typing import Optional
from uuid import UUID
from enum import Enum

from pydantic import BaseModel, Field, HttpUrl
from typing import List, Dict, Any


class DesktopClientStatus(str, Enum):
    ONLINE = "online"
    OFFLINE = "offline"
    SYNCING = "syncing"
    ERROR = "error"


class SyncStatus(str, Enum):
    PENDING = "pending"
    SYNCING = "syncing"
    SYNCED = "synced"
    CONFLICT = "conflict"
    ERROR = "error"
    IGNORED = "ignored"


class WatchEventType(str, Enum):
    CREATED = "created"
    MODIFIED = "modified"
    DELETED = "deleted"
    MOVED = "moved"


# Request schemas
class DesktopClientCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    platform: str = Field(..., min_length=1, max_length=50)
    platform_version: Optional[str] = None
    client_version: str = Field(..., min_length=1, max_length=50)
    config: Optional[Dict[str, Any]] = None


class DesktopClientUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    config: Optional[Dict[str, Any]] = None
    status: Optional[DesktopClientStatus] = None


class WatchedFolderCreate(BaseModel):
    path: str = Field(..., min_length=1, max_length=1000)
    name: Optional[str] = None
    workspace_id: Optional[UUID] = None
    recursive: bool = True
    include_patterns: List[str] = []
    exclude_patterns: List[str] = []
    max_file_size: int = 100 * 1024 * 1024  # 100MB
    config: Optional[Dict[str, Any]] = None


class WatchedFolderUpdate(BaseModel):
    name: Optional[str] = None
    recursive: Optional[bool] = None
    include_patterns: Optional[List[str]] = None
    exclude_patterns: Optional[List[str]] = None
    max_file_size: Optional[int] = None
    is_active: Optional[bool] = None
    config: Optional[Dict[str, Any]] = None


class SyncItemCreate(BaseModel):
    watched_folder_id: Optional[UUID] = None
    workspace_id: Optional[UUID] = None
    local_path: str = Field(..., min_length=1, max_length=1000)
    relative_path: str = Field(..., min_length=1, max_length=1000)
    remote_path: Optional[str] = None
    content_hash: Optional[str] = None
    size: int = 0
    mime_type: Optional[str] = None
    last_modified_local: Optional[datetime] = None


class SyncItemUpdate(BaseModel):
    status: Optional[SyncStatus] = None
    remote_path: Optional[str] = None
    content_hash: Optional[str] = None
    size: Optional[int] = None
    mime_type: Optional[str] = None
    last_modified_local: Optional[datetime] = None
    last_modified_remote: Optional[datetime] = None
    error_message: Optional[str] = None
    retry_count: Optional[int] = None


class WatchEventCreate(BaseModel):
    watched_folder_id: Optional[UUID] = None
    event_type: WatchEventType
    path: str = Field(..., min_length=1, max_length=1000)
    old_path: Optional[str] = None
    is_directory: bool = False
    size: Optional[int] = None
    metadata: Optional[Dict[str, Any]] = None


# Response schemas
from pydantic import ConfigDict

class DesktopClientResponse(BaseModel):
    id: UUID
    user_id: UUID
    name: str
    platform: str
    platform_version: Optional[str]
    client_version: str
    status: DesktopClientStatus
    last_seen: Optional[datetime]
    last_sync: Optional[datetime]
    config: Dict[str, Any]
    metadata: Dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DesktopClientListResponse(BaseModel):
    clients: List[DesktopClientResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class WatchedFolderResponse(BaseModel):
    id: UUID
    client_id: UUID
    workspace_id: Optional[UUID]
    path: str
    name: str
    recursive: bool
    include_patterns: List[str]
    exclude_patterns: List[str]
    max_file_size: int
    is_active: bool
    last_scan: Optional[datetime]
    file_count: int
    total_size: int
    config: Dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WatchedFolderListResponse(BaseModel):
    folders: List[WatchedFolderResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class SyncItemResponse(BaseModel):
    id: UUID
    client_id: UUID
    watched_folder_id: Optional[UUID]
    workspace_id: Optional[UUID]
    local_path: str
    relative_path: str
    remote_path: Optional[str]
    status: SyncStatus
    content_hash: Optional[str]
    size: int
    mime_type: Optional[str]
    last_modified_local: Optional[datetime]
    last_modified_remote: Optional[datetime]
    last_sync_attempt: Optional[datetime]
    error_message: Optional[str]
    retry_count: int
    metadata: Dict[str, Any]
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SyncItemListResponse(BaseModel):
    items: List[SyncItemResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class WatchEventResponse(BaseModel):
    id: UUID
    client_id: UUID
    watched_folder_id: Optional[UUID]
    event_type: WatchEventType
    path: str
    old_path: Optional[str]
    is_directory: bool
    size: Optional[int]
    metadata: Dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class WatchEventListResponse(BaseModel):
    events: List[WatchEventResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class SyncStatsResponse(BaseModel):
    client_id: UUID
    total_items: int
    pending: int
    syncing: int
    synced: int
    conflicts: int
    errors: int
    total_size: int
    last_sync: Optional[datetime]


class DesktopAgentHeartbeat(BaseModel):
    client_id: UUID
    status: DesktopClientStatus
    config_hash: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class SyncProgressResponse(BaseModel):
    sync_item_id: UUID
    progress: float  # 0-100
    bytes_transferred: int
    total_bytes: int
    status: SyncStatus