"""
Desktop Companion API routes for Phase 5.
"""
import asyncio
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status
from pydantic import BaseModel

from api.dependencies import get_current_user_id
from core.database import get_db_context
from core.logging import get_logger
from models.desktop import (
    DesktopClient,
    WatchedFolder,
    SyncItem,
    WatchEvent,
    DesktopClientStatus,
    SyncStatus,
    WatchEventType,
)
from schemas.desktop import (
    DesktopClientCreate,
    DesktopClientUpdate,
    WatchedFolderCreate,
    WatchedFolderUpdate,
    SyncItemCreate,
    SyncItemUpdate,
    WatchEventCreate,
    DesktopClientResponse,
    DesktopClientListResponse,
    WatchedFolderResponse,
    WatchedFolderListResponse,
    SyncItemResponse,
    SyncItemListResponse,
    WatchEventResponse,
    WatchEventListResponse,
    SyncStatsResponse,
    DesktopAgentHeartbeat,
    SyncProgressResponse,
    DesktopClientStatus,
    SyncStatus,
    WatchEventType,
)
from services.desktop_sync import get_desktop_sync_service

router = APIRouter(prefix="/desktop", tags=["Desktop"])
logger = get_logger(__name__)

# Progress tracking for sync operations
_sync_progress: dict = {}


def _to_client_response(client: DesktopClient) -> DesktopClientResponse:
    return DesktopClientResponse(
        id=client.id,
        user_id=client.user_id,
        name=client.name,
        platform=client.platform,
        platform_version=client.platform_version,
        client_version=client.client_version,
        status=client.status,
        last_seen=client.last_seen,
        last_sync=client.last_sync,
        config=client.config,
        metadata=client.metadata_,
        created_at=client.created_at,
        updated_at=client.updated_at,
    )


def _to_folder_response(folder: WatchedFolder) -> WatchedFolderResponse:
    return WatchedFolderResponse(
        id=folder.id,
        client_id=folder.client_id,
        workspace_id=folder.workspace_id,
        path=folder.path,
        name=folder.name,
        recursive=folder.recursive,
        include_patterns=folder.include_patterns,
        exclude_patterns=folder.exclude_patterns,
        max_file_size=folder.max_file_size,
        is_active=folder.is_active,
        last_scan=folder.last_scan,
        file_count=folder.file_count,
        total_size=folder.total_size,
        config=folder.config,
        created_at=folder.created_at,
        updated_at=folder.updated_at,
    )


def _to_sync_item_response(item: SyncItem) -> SyncItemResponse:
    return SyncItemResponse(
        id=item.id,
        client_id=item.client_id,
        watched_folder_id=item.watched_folder_id,
        workspace_id=item.workspace_id,
        local_path=item.local_path,
        relative_path=item.relative_path,
        remote_path=item.remote_path,
        status=item.status,
        content_hash=item.content_hash,
        size=item.size,
        mime_type=item.mime_type,
        last_modified_local=item.last_modified_local,
        last_modified_remote=item.last_modified_remote,
        last_sync_attempt=item.last_sync_attempt,
        error_message=item.error_message,
        retry_count=item.retry_count,
        metadata=item.metadata_,
        created_at=item.created_at,
        updated_at=item.updated_at,
    )


def _to_event_response(event: WatchEvent) -> WatchEventResponse:
    return WatchEventResponse(
        id=event.id,
        client_id=event.client_id,
        watched_folder_id=event.watched_folder_id,
        event_type=event.event_type,
        path=event.path,
        old_path=event.old_path,
        is_directory=event.is_directory,
        size=event.size,
        metadata=event.metadata_,
        created_at=event.created_at,
    )


# Client Management
@router.post("/clients", response_model=DesktopClientResponse, status_code=status.HTTP_201_CREATED)
async def register_client(
    data: DesktopClientCreate,
    user_id: UUID = Depends(get_current_user_id),
):
    """Register a new desktop client."""
    sync_service = get_desktop_sync_service()
    client = await sync_service.register_client(
        user_id=user_id,
        name=data.name,
        platform=data.platform,
        client_version=data.client_version,
        platform_version=data.platform_version,
        config=data.config,
    )
    return _to_client_response(client)


@router.post("/clients/heartbeat")
async def client_heartbeat(
    data: DesktopAgentHeartbeat,
    user_id: UUID = Depends(get_current_user_id),
):
    """Receive heartbeat from desktop agent."""
    sync_service = get_desktop_sync_service()
    client = await sync_service.heartbeat(
        client_id=data.client_id,
        status=data.status,
        config_hash=data.config_hash,
        metadata=data.metadata,
    )
    return {"status": "ok", "client": _to_client_response(client)}


@router.get("/clients", response_model=DesktopClientListResponse)
async def list_clients(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    user_id: UUID = Depends(get_current_user_id),
):
    """List desktop clients for current user."""
    async with get_db_context() as session:
        from sqlalchemy import select, func
        
        # Count total
        count_result = await session.execute(
            select(func.count(DesktopClient.id)).where(DesktopClient.user_id == user_id)
        )
        total = count_result.scalar()
        
        # Get paginated results
        offset = (page - 1) * page_size
        result = await session.execute(
            select(DesktopClient)
            .where(DesktopClient.user_id == user_id)
            .order_by(DesktopClient.updated_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        clients = result.scalars().all()
        
        return DesktopClientListResponse(
            clients=[_to_client_response(c) for c in clients],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=(total + page_size - 1) // page_size,
        )


@router.get("/clients/{client_id}", response_model=DesktopClientResponse)
async def get_client(
    client_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Get desktop client details."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(DesktopClient).where(
                DesktopClient.id == client_id,
                DesktopClient.user_id == user_id,
            )
        )
        client = result.scalar_one_or_none()
        if not client:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Desktop client not found"},
            )
        return _to_client_response(client)


@router.patch("/clients/{client_id}", response_model=DesktopClientResponse)
async def update_client(
    client_id: UUID,
    data: DesktopClientUpdate,
    user_id: UUID = Depends(get_current_user_id),
):
    """Update desktop client."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(DesktopClient).where(
                DesktopClient.id == client_id,
                DesktopClient.user_id == user_id,
            )
        )
        client = result.scalar_one_or_none()
        if not client:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Desktop client not found"},
            )
        
        if data.name is not None:
            client.name = data.name
        if data.config is not None:
            client.config = data.config
        if data.status is not None:
            client.status = data.status
        
        await session.commit()
        await session.refresh(client)
        return _to_client_response(client)


@router.delete("/clients/{client_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_client(
    client_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Delete a desktop client."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(DesktopClient).where(
                DesktopClient.id == client_id,
                DesktopClient.user_id == user_id,
            )
        )
        client = result.scalar_one_or_none()
        if not client:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Desktop client not found"},
            )
        await session.delete(client)
        await session.commit()


# Watched Folders
@router.post("/clients/{client_id}/folders", response_model=WatchedFolderResponse, status_code=status.HTTP_201_CREATED)
async def add_watched_folder(
    client_id: UUID,
    data: WatchedFolderCreate,
    user_id: UUID = Depends(get_current_user_id),
):
    """Add a folder to watch."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(DesktopClient).where(
                DesktopClient.id == client_id,
                DesktopClient.user_id == user_id,
            )
        )
        client = result.scalar_one_or_none()
        if not client:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Desktop client not found"},
            )
    
    sync_service = get_desktop_sync_service()
    folder = await sync_service.add_watched_folder(
        client_id=client_id,
        path=data.path,
        name=data.name,
        workspace_id=data.workspace_id,
        recursive=data.recursive,
        include_patterns=data.include_patterns,
        exclude_patterns=data.exclude_patterns,
        max_file_size=data.max_file_size,
        config=data.config,
    )
    return _to_folder_response(folder)


@router.get("/clients/{client_id}/folders", response_model=WatchedFolderListResponse)
async def list_watched_folders(
    client_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    user_id: UUID = Depends(get_current_user_id),
):
    """List watched folders for a client."""
    async with get_db_context() as session:
        from sqlalchemy import select, func
        # Verify client ownership
        result = await session.execute(
            select(DesktopClient).where(
                DesktopClient.id == client_id,
                DesktopClient.user_id == user_id,
            )
        )
        client = result.scalar_one_or_none()
        if not client:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Desktop client not found"},
            )
        
        # Count total
        count_result = await session.execute(
            select(func.count(WatchedFolder.id)).where(WatchedFolder.client_id == client_id)
        )
        total = count_result.scalar()
        
        # Get paginated results
        offset = (page - 1) * page_size
        result = await session.execute(
            select(WatchedFolder)
            .where(WatchedFolder.client_id == client_id)
            .order_by(WatchedFolder.updated_at.desc())
            .offset(offset)
            .limit(page_size)
        )
        folders = result.scalars().all()
        
        return WatchedFolderListResponse(
            folders=[_to_folder_response(f) for f in folders],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=(total + page_size - 1) // page_size,
        )


@router.get("/clients/{client_id}/folders/{folder_id}", response_model=WatchedFolderResponse)
async def get_watched_folder(
    client_id: UUID,
    folder_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Get watched folder details."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(WatchedFolder).where(
                WatchedFolder.id == folder_id,
                WatchedFolder.client_id == client_id,
            )
        )
        folder = result.scalar_one_or_none()
        if not folder:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Watched folder not found"},
            )
        return _to_folder_response(folder)


@router.patch("/clients/{client_id}/folders/{folder_id}", response_model=WatchedFolderResponse)
async def update_watched_folder(
    client_id: UUID,
    folder_id: UUID,
    data: WatchedFolderUpdate,
    user_id: UUID = Depends(get_current_user_id),
):
    """Update watched folder settings."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(WatchedFolder).where(
                WatchedFolder.id == folder_id,
                WatchedFolder.client_id == client_id,
            )
        )
        folder = result.scalar_one_or_none()
        if not folder:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Watched folder not found"},
            )
        
        if data.name is not None:
            folder.name = data.name
        if data.recursive is not None:
            folder.recursive = data.recursive
        if data.include_patterns is not None:
            folder.include_patterns = data.include_patterns
        if data.exclude_patterns is not None:
            folder.exclude_patterns = data.exclude_patterns
        if data.max_file_size is not None:
            folder.max_file_size = data.max_file_size
        if data.is_active is not None:
            folder.is_active = data.is_active
        if data.config is not None:
            folder.config = data.config
        
        await session.commit()
        await session.refresh(folder)
        return _to_folder_response(folder)


@router.delete("/clients/{client_id}/folders/{folder_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_watched_folder(
    client_id: UUID,
    folder_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Delete a watched folder."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(WatchedFolder).where(
                WatchedFolder.id == folder_id,
                WatchedFolder.client_id == client_id,
            )
        )
        folder = result.scalar_one_or_none()
        if not folder:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Watched folder not found"},
            )
        await session.delete(folder)
        await session.commit()


@router.post("/clients/{client_id}/folders/{folder_id}/scan")
async def scan_folder(
    client_id: UUID,
    folder_id: UUID,
    background_tasks: BackgroundTasks,
    user_id: UUID = Depends(get_current_user_id),
):
    """Scan a watched folder for changes."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(WatchedFolder).where(
                WatchedFolder.id == folder_id,
                WatchedFolder.client_id == client_id,
            )
        )
        folder = result.scalar_one_or_none()
        if not folder:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Watched folder not found"},
            )
    
    sync_service = get_desktop_sync_service()
    result = await sync_service.scan_watched_folder(folder_id)
    return {"status": "completed", "result": result}


# Sync Items
@router.get("/clients/{client_id}/sync-items", response_model=SyncItemListResponse)
async def list_sync_items(
    client_id: UUID,
    status: Optional[SyncStatus] = Query(None),
    watched_folder_id: Optional[UUID] = Query(None),
    workspace_id: Optional[UUID] = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    user_id: UUID = Depends(get_current_user_id),
):
    """List sync items for a client."""
    async with get_db_context() as session:
        from sqlalchemy import select, func
        # Verify client ownership
        result = await session.execute(
            select(DesktopClient).where(
                DesktopClient.id == client_id,
                DesktopClient.user_id == user_id,
            )
        )
        client = result.scalar_one_or_none()
        if not client:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Desktop client not found"},
            )
        
        query = select(SyncItem).where(SyncItem.client_id == client_id)
        if status:
            query = query.where(SyncItem.status == status)
        if watched_folder_id:
            query = query.where(SyncItem.watched_folder_id == watched_folder_id)
        if workspace_id:
            query = query.where(SyncItem.workspace_id == workspace_id)
        
        # Count total
        count_result = await session.execute(
            select(func.count(SyncItem.id)).where(SyncItem.client_id == client_id)
        )
        total = count_result.scalar()
        
        # Get paginated results
        offset = (page - 1) * page_size
        query = query.order_by(SyncItem.updated_at.desc()).offset(offset).limit(page_size)
        result = await session.execute(query)
        items = result.scalars().all()
        
        return SyncItemListResponse(
            items=[_to_sync_item_response(item) for item in items],
            total=total,
            page=page,
            page_size=page_size,
            total_pages=(total + page_size - 1) // page_size,
        )


@router.get("/clients/{client_id}/sync-items/{item_id}", response_model=SyncItemResponse)
async def get_sync_item(
    client_id: UUID,
    item_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Get sync item details."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(SyncItem).where(
                SyncItem.id == item_id,
                SyncItem.client_id == client_id,
            )
        )
        item = result.scalar_one_or_none()
        if not item:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Sync item not found"},
            )
        return _to_sync_item_response(item)


@router.patch("/clients/{client_id}/sync-items/{item_id}", response_model=SyncItemResponse)
async def update_sync_item(
    client_id: UUID,
    item_id: UUID,
    data: SyncItemUpdate,
    user_id: UUID = Depends(get_current_user_id),
):
    """Update sync item."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(SyncItem).where(
                SyncItem.id == item_id,
                SyncItem.client_id == client_id,
            )
        )
        item = result.scalar_one_or_none()
        if not item:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Sync item not found"},
            )
        
        if data.status is not None:
            item.status = data.status
        if data.remote_path is not None:
            item.remote_path = data.remote_path
        if data.content_hash is not None:
            item.content_hash = data.content_hash
        if data.size is not None:
            item.size = data.size
        if data.mime_type is not None:
            item.mime_type = data.mime_type
        if data.last_modified_local is not None:
            item.last_modified_local = data.last_modified_local
        if data.last_modified_remote is not None:
            item.last_modified_remote = data.last_modified_remote
        if data.error_message is not None:
            item.error_message = data.error_message
        if data.retry_count is not None:
            item.retry_count = data.retry_count
        
        await session.commit()
        await session.refresh(item)
        return _to_sync_item_response(item)


@router.delete("/clients/{client_id}/sync-items/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_sync_item(
    client_id: UUID,
    item_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Delete a sync item."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(SyncItem).where(
                SyncItem.id == item_id,
                SyncItem.client_id == client_id,
            )
        )
        item = result.scalar_one_or_none()
        if not item:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Sync item not found"},
            )
        await session.delete(item)
        await session.commit()


# Sync Operations
@router.post("/clients/{client_id}/sync")
async def sync_to_remote(
    client_id: UUID,
    background_tasks: BackgroundTasks,
    workspace_id: Optional[UUID] = Query(None),
    user_id: UUID = Depends(get_current_user_id),
):
    """Trigger sync to remote."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(DesktopClient).where(
                DesktopClient.id == client_id,
                DesktopClient.user_id == user_id,
            )
        )
        client = result.scalar_one_or_none()
        if not client:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Desktop client not found"},
            )
    
    sync_service = get_desktop_sync_service()
    task_id = f"sync_{client_id}_{int(asyncio.get_event_loop().time())}"
    
    async def run_sync():
        _sync_progress[task_id] = {"progress": 0, "total": 0, "synced": 0, "failed": 0}
        
        def progress_callback(done: int, total: int):
            _sync_progress[task_id] = {
                "progress": (done / total * 100) if total > 0 else 0,
                "total": total,
                "synced": 0,
                "failed": 0,
            }
        
        result = await get_desktop_sync_service().sync_to_remote(
            client_id=client_id,
            workspace_id=workspace_id,
            progress_callback=progress_callback,
        )
        _sync_progress[task_id].update(result)
        _sync_progress[task_id]["progress"] = 100
    
    background_tasks.add_task(run_sync)
    return {"task_id": task_id, "status": "started"}


@router.get("/clients/{client_id}/sync/progress/{task_id}")
async def get_sync_progress(
    client_id: UUID,
    task_id: str,
    user_id: UUID = Depends(get_current_user_id),
):
    """Get sync progress."""
    if task_id not in _sync_progress:
        raise HTTPException(
            status_code=404,
            detail={"code": "NOT_FOUND", "message": "Sync task not found"},
        )
    return _sync_progress[task_id]


@router.get("/clients/{client_id}/stats", response_model=SyncStatsResponse)
async def get_sync_stats(
    client_id: UUID,
    user_id: UUID = Depends(get_current_user_id),
):
    """Get sync statistics for a client."""
    sync_service = get_desktop_sync_service()
    stats = await sync_service.get_sync_stats(client_id)
    return SyncStatsResponse(**stats)


# Watch Events
@router.post("/clients/{client_id}/events", response_model=WatchEventResponse)
async def log_watch_event(
    client_id: UUID,
    data: WatchEventCreate,
    user_id: UUID = Depends(get_current_user_id),
):
    """Log a file system watch event (called by desktop agent)."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(DesktopClient).where(
                DesktopClient.id == client_id,
                DesktopClient.user_id == user_id,
            )
        )
        client = result.scalar_one_or_none()
        if not client:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Desktop client not found"},
            )
    
    sync_service = get_desktop_sync_service()
    event = await sync_service.log_watch_event(
        client_id=client_id,
        event_type=data.event_type,
        path=data.path,
        watched_folder_id=data.watched_folder_id,
        old_path=data.old_path,
        is_directory=data.is_directory,
        size=data.size,
        metadata=data.metadata,
    )
    return WatchEventResponse(
        id=event.id,
        client_id=event.client_id,
        watched_folder_id=event.watched_folder_id,
        event_type=event.event_type,
        path=event.path,
        old_path=event.old_path,
        is_directory=event.is_directory,
        size=event.size,
        metadata=event.metadata_,
        created_at=event.created_at,
    )


@router.get("/clients/{client_id}/events", response_model=WatchEventListResponse)
async def list_watch_events(
    client_id: UUID,
    watched_folder_id: Optional[UUID] = Query(None),
    limit: int = Query(100, ge=1, le=1000),
    user_id: UUID = Depends(get_current_user_id),
):
    """List recent watch events."""
    async with get_db_context() as session:
        from sqlalchemy import select
        result = await session.execute(
            select(DesktopClient).where(
                DesktopClient.id == client_id,
                DesktopClient.user_id == user_id,
            )
        )
        client = result.scalar_one_or_none()
        if not client:
            raise HTTPException(
                status_code=404,
                detail={"code": "NOT_FOUND", "message": "Desktop client not found"},
            )
    
    sync_service = get_desktop_sync_service()
    events = await sync_service.get_recent_events(
        client_id=client_id,
        limit=limit,
        watched_folder_id=watched_folder_id,
    )
    
    return WatchEventListResponse(
        events=[_to_event_response(e) for e in events],
        total=len(events),
        page=1,
        page_size=limit,
        total_pages=1,
    )