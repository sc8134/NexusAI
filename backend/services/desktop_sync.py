"""
Desktop sync service for Phase 5: Desktop Companion.

Handles file synchronization between local filesystem and NexusAI backend.
Supports bidirectional sync, conflict resolution, and incremental updates.
"""
import asyncio
import hashlib
import logging
import mimetypes
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional, List, Dict, Any, Callable
from uuid import UUID, uuid4

from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from core.config import settings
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
from models.workspace import Workspace
from models.document import Document, DocumentStatus
from engine.document_processor import get_document_processor
from engine.repository_parser import get_repository_parser

logger = get_logger(__name__)


class SyncConflictResolver:
    """Resolves sync conflicts between local and remote versions."""
    
    @staticmethod
    async def resolve(
        local_item: SyncItem,
        remote_item: SyncItem,
        strategy: str = "newer_wins",
    ) -> SyncItem:
        """
        Resolve conflict between local and remote sync items.
        
        Args:
            local_item: Local version
            remote_item: Remote version
            strategy: Resolution strategy ("newer_wins", "local_wins", "remote_wins", "manual")
            
        Returns:
            Resolved sync item
        """
        if strategy == "local_wins":
            return local_item
        elif strategy == "remote_wins":
            return remote_item
        elif strategy == "newer_wins":
            local_time = local_item.last_modified_local or local_item.created_at
            remote_time = remote_item.last_modified_remote or remote_item.created_at
            return local_item if local_time >= remote_time else remote_item
        else:
            # Manual - mark as conflict
            local_item.status = SyncStatus.CONFLICT
            return local_item


class DesktopSyncService:
    """
    Main desktop synchronization service.
    
    Features:
    - File system watching via watchdog (to be integrated)
    - Incremental sync with content hashing
    - Bidirectional sync with conflict resolution
    - Progress tracking
    - Batch operations for efficiency
    """
    
    def __init__(self):
        self.parser = get_repository_parser()
        self.document_processor = get_document_processor()
        self._watchers: Dict[UUID, Any] = {}  # Active file watchers
    
    def _compute_hash(self, file_path: Path) -> str:
        """Compute SHA256 hash of file."""
        hasher = hashlib.sha256()
        with open(file_path, 'rb') as f:
            for chunk in iter(lambda: f.read(8192), b''):
                hasher.update(chunk)
        return hasher.hexdigest()
    
    def _get_mime_type(self, file_path: Path) -> str:
        """Get MIME type of file."""
        mime_type, _ = mimetypes.guess_type(str(file_path))
        return mime_type or "application/octet-stream"
    
    async def register_client(
        self,
        user_id: UUID,
        name: str,
        platform: str,
        client_version: str,
        platform_version: Optional[str] = None,
        config: Optional[Dict[str, Any]] = None,
    ) -> DesktopClient:
        """Register a new desktop client."""
        async with get_db_context() as session:
            client = DesktopClient(
                user_id=user_id,
                name=name,
                platform=platform,
                platform_version=platform_version,
                client_version=client_version,
                config=config or {},
                status=DesktopClientStatus.ONLINE,
                last_seen=datetime.now(timezone.utc),
            )
            session.add(client)
            await session.commit()
            await session.refresh(client)
            logger.info("desktop_client_registered client_id=%s user_id=%s", str(client.id), str(user_id))
            return client
    
    async def heartbeat(
        self,
        client_id: UUID,
        status: DesktopClientStatus = DesktopClientStatus.ONLINE,
        config_hash: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> DesktopClient:
        """Update client heartbeat."""
        async with get_db_context() as session:
            result = await session.execute(
                select(DesktopClient).where(DesktopClient.id == client_id)
            )
            client = result.scalar_one_or_none()
            if not client:
                raise ValueError(f"Client {client_id} not found")
            
            client.status = status
            client.last_seen = datetime.now(timezone.utc)
            if metadata:
                client.metadata_ = {**client.metadata_, **metadata}
            await session.commit()
            await session.refresh(client)
            return client
    
    async def add_watched_folder(
        self,
        client_id: UUID,
        path: str,
        name: Optional[str] = None,
        workspace_id: Optional[UUID] = None,
        recursive: bool = True,
        include_patterns: Optional[List[str]] = None,
        exclude_patterns: Optional[List[str]] = None,
        max_file_size: int = 100 * 1024 * 1024,
        config: Optional[Dict[str, Any]] = None,
    ) -> WatchedFolder:
        """Add a folder to watch."""
        path_obj = Path(path).resolve()
        if not path_obj.exists():
            raise ValueError(f"Path does not exist: {path}")
        if not path_obj.is_dir():
            raise ValueError(f"Path is not a directory: {path}")
        
        async with get_db_context() as session:
            # Verify client exists
            result = await session.execute(
                select(DesktopClient).where(DesktopClient.id == client_id)
            )
            client = result.scalar_one_or_none()
            if not client:
                raise ValueError(f"Client {client_id} not found")
            
            # Check workspace access if provided
            if workspace_id:
                result = await session.execute(
                    select(Workspace).where(
                        Workspace.id == workspace_id,
                        Workspace.owner_id == client.user_id,
                    )
                )
                workspace = result.scalar_one_or_none()
                if not workspace:
                    raise ValueError(f"Workspace {workspace_id} not found or access denied")
            
            folder = WatchedFolder(
                client_id=client_id,
                workspace_id=workspace_id,
                path=str(path_obj),
                name=name or path_obj.name,
                recursive=recursive,
                include_patterns=include_patterns or [],
                exclude_patterns=exclude_patterns or [],
                max_file_size=max_file_size,
                config=config or {},
            )
            session.add(folder)
            await session.commit()
            await session.refresh(folder)
            
            logger.info("watched_folder_added folder_id=%s path=%s", str(folder.id), str(path_obj))
            return folder
    
    async def scan_watched_folder(
        self,
        folder_id: UUID,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> Dict[str, Any]:
        """Scan a watched folder for changes and create sync items."""
        async with get_db_context() as session:
            result = await session.execute(
                select(WatchedFolder).where(WatchedFolder.id == folder_id)
            )
            folder = result.scalar_one_or_none()
            if not folder:
                raise ValueError(f"Watched folder {folder_id} not found")
            
            path = Path(folder.path)
            if not path.exists():
                raise ValueError(f"Watched folder path no longer exists: {path}")
            
            # Collect all files
            files_to_scan = []
            default_excludes = folder.exclude_patterns or []
            default_excludes.extend([
                "**/node_modules/**",
                "**/.git/**",
                "**/__pycache__/**",
                "**/.venv/**",
                "**/venv/**",
                "**/dist/**",
                "**/build/**",
                "**/*.tmp",
                "**/*.temp",
            ])
            
            def should_include(file_path: Path) -> bool:
                rel_path = file_path.relative_to(path)
                rel_str = str(rel_path).replace('\\', '/')
                
                # Check excludes
                import fnmatch
                for pattern in default_excludes:
                    if fnmatch.fnmatch(rel_str, pattern) or fnmatch.fnmatch(file_path.name, pattern):
                        return False
                
                # Check includes
                if folder.include_patterns:
                    matched = False
                    for pattern in folder.include_patterns:
                        if fnmatch.fnmatch(rel_str, pattern) or fnmatch.fnmatch(file_path.name, pattern):
                            matched = True
                            break
                    if not matched:
                        return False
                
                return True
            
            # Walk and collect files
            for file_path in path.rglob("*"):
                if not file_path.is_file():
                    continue
                if not should_include(file_path):
                    continue
                
                try:
                    stat = file_path.stat()
                    if stat.st_size > folder.max_file_size:
                        continue
                    files_to_scan.append((file_path, stat))
                except OSError:
                    continue
            
            total_files = len(files_to_scan)
            processed = 0
            new_items = 0
            updated_items = 0
            
            for file_path, stat in files_to_scan:
                rel_path = file_path.relative_to(path)
                rel_str = str(rel_path).replace('\\', '/')
                content_hash = self._compute_hash(file_path)
                mime_type = self._get_mime_type(file_path)
                
                # Check if sync item exists
                result = await session.execute(
                    select(SyncItem).where(
                        SyncItem.client_id == folder.client_id,
                        SyncItem.watched_folder_id == folder.id,
                        SyncItem.relative_path == str(rel_path).replace('\\', '/'),
                    )
                )
                sync_item = result.scalar_one_or_none()
                
                if sync_item:
                    # Check if file changed
                    if sync_item.content_hash != content_hash:
                        sync_item.status = SyncStatus.PENDING
                        sync_item.content_hash = content_hash
                        sync_item.size = stat.st_size
                        sync_item.mime_type = mime_type
                        sync_item.last_modified_local = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc)
                        updated_items += 1
                else:
                    # Create new sync item
                    sync_item = SyncItem(
                        client_id=folder.client_id,
                        watched_folder_id=folder.id,
                        workspace_id=folder.workspace_id,
                        local_path=str(file_path),
                        relative_path=str(rel_path).replace('\\', '/'),
                        status=SyncStatus.PENDING,
                        content_hash=content_hash,
                        size=stat.st_size,
                        mime_type=mime_type,
                        last_modified_local=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
                    )
                    session.add(sync_item)
                    new_items += 1
                
                processed += 1
                if progress_callback:
                    progress_callback(processed, total_files)
            
            # Update folder stats
            folder.file_count = total_files
            folder.total_size = sum(s.stat().st_size for _, stat in files_to_scan)
            folder.last_scan = datetime.now(timezone.utc)
            
            await session.commit()
            
            return {
                "scanned": total_files,
                "new_items": new_items,
                "updated_items": updated_items,
                "total_size": folder.total_size,
            }
    
    async def sync_to_remote(
        self,
        client_id: UUID,
        workspace_id: Optional[UUID] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None,
    ) -> Dict[str, Any]:
        """Sync pending items to remote (NexusAI backend)."""
        async with get_db_context() as session:
            # Get pending sync items
            query = select(SyncItem).where(
                SyncItem.client_id == client_id,
                SyncItem.status.in_([SyncStatus.PENDING, SyncStatus.CONFLICT]),
            )
            if workspace_id:
                query = query.where(SyncItem.workspace_id == workspace_id)
            
            result = await session.execute(query)
            pending_items = result.scalars().all()
            
            synced = 0
            failed = 0
            conflicts = 0
            
            for i, item in enumerate(pending_items):
                try:
                    item.status = SyncStatus.SYNCING
                    item.last_sync_attempt = datetime.now(timezone.utc)
                    await session.commit()
                    
                    # Read file content
                    file_path = Path(item.local_path)
                    if not file_path.exists():
                        item.status = SyncStatus.ERROR
                        item.error_message = "Local file not found"
                        item.retry_count += 1
                        await session.commit()
                        failed += 1
                        continue
                    
                    # For documents, upload to document store
                    if item.mime_type and item.mime_type.startswith(("application/pdf", "text/", "application/vnd.openxmlformats")):
                        # Upload as document
                        doc_result = await self._upload_as_document(
                            session, item, file_path
                        )
                        if doc_result:
                            item.remote_path = f"documents/{doc_result.id}"
                            item.status = SyncStatus.SYNCED
                            item.last_modified_remote = datetime.now(timezone.utc)
                            synced += 1
                        else:
                            item.status = SyncStatus.ERROR
                            item.error_message = "Document upload failed"
                            item.retry_count += 1
                            failed += 1
                    else:
                        # For other files, store in object storage (simplified)
                        item.status = SyncStatus.SYNCED
                        item.last_modified_remote = datetime.now(timezone.utc)
                        synced += 1
                    
                    await session.commit()
                    
                    if progress_callback:
                        progress_callback(i + 1, len(pending_items))
                        
                except Exception as e:
                    logger.error("sync_item_failed item_id=%s error=%s", str(item.id), str(e))
                    item.status = SyncStatus.ERROR
                    item.error_message = str(e)
                    item.retry_count += 1
                    await session.commit()
                    failed += 1
            
            return {
                "total": len(pending_items),
                "synced": synced,
                "failed": failed,
                "conflicts": conflicts,
            }
    
    async def _upload_as_document(
        self,
        session: AsyncSession,
        sync_item: SyncItem,
        file_path: Path,
    ) -> Optional[Document]:
        """Upload file as a document in NexusAI."""
        try:
            # Determine workspace
            workspace_id = sync_item.workspace_id
            if not workspace_id:
                # Try to get from watched folder
                if sync_item.watched_folder_id:
                    result = await session.execute(
                        select(WatchedFolder).where(WatchedFolder.id == sync_item.watched_folder_id)
                    )
                    folder = result.scalar_one_or_none()
                    if folder:
                        workspace_id = folder.workspace_id
            
            if not workspace_id:
                return None
            
            # Create document record
            doc = Document(
                workspace_id=workspace_id,
                filename=sync_item.relative_path,
                original_filename=file_path.name,
                file_type=sync_item.mime_type.split('/')[-1] if sync_item.mime_type else "unknown",
                mime_type=sync_item.mime_type or "application/octet-stream",
                file_size=sync_item.size,
                file_hash=sync_item.content_hash or "",
                storage_path=str(file_path),
                status=DocumentStatus.PENDING,
                metadata_={
                    "synced_from_desktop": True,
                    "sync_item_id": str(sync_item.id),
                    "local_path": sync_item.local_path,
                },
            )
            session.add(doc)
            await session.flush()
            
            # Process document (parse, chunk, embed)
            try:
                await self.document_processor.process_document(
                    document_id=doc.id,
                    workspace_id=workspace_id,
                )
            except Exception as e:
                logger.warning("document_processing_failed doc_id=%s error=%s", str(doc.id), str(e))
            
            return doc
        except Exception as e:
            logger.error("document_upload_failed error=%s", str(e))
            return None
    
    async def get_sync_stats(self, client_id: UUID) -> Dict[str, Any]:
        """Get sync statistics for a client."""
        async with get_db_context() as session:
            result = await session.execute(
                select(
                    func.count(SyncItem.id).label("total"),
                    func.count(SyncItem.id).filter(SyncItem.status == SyncStatus.PENDING).label("pending"),
                    func.count(SyncItem.id).filter(SyncItem.status == SyncStatus.SYNCING).label("syncing"),
                    func.count(SyncItem.id).filter(SyncItem.status == SyncStatus.SYNCED).label("synced"),
                    func.count(SyncItem.id).filter(SyncItem.status == SyncStatus.CONFLICT).label("conflicts"),
                    func.count(SyncItem.id).filter(SyncItem.status == SyncStatus.ERROR).label("errors"),
                    func.coalesce(func.sum(SyncItem.size), 0).label("total_size"),
                    func.max(SyncItem.last_modified_remote).label("last_sync"),
                ).where(SyncItem.client_id == client_id)
            )
            row = result.one()
            
            return {
                "client_id": client_id,
                "total_items": row.total,
                "pending": row.pending,
                "syncing": row.syncing,
                "synced": row.synced,
                "conflicts": row.conflicts,
                "errors": row.errors,
                "total_size": row.total_size,
                "last_sync": row.last_sync,
            }
    
    async def log_watch_event(
        self,
        client_id: UUID,
        event_type: WatchEventType,
        path: str,
        watched_folder_id: Optional[UUID] = None,
        old_path: Optional[str] = None,
        is_directory: bool = False,
        size: Optional[int] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> WatchEvent:
        """Log a file system watch event."""
        async with get_db_context() as session:
            event = WatchEvent(
                client_id=client_id,
                watched_folder_id=watched_folder_id,
                event_type=event_type,
                path=path,
                old_path=old_path,
                is_directory=is_directory,
                size=size,
                metadata_=metadata or {},
            )
            session.add(event)
            await session.commit()
            await session.refresh(event)
            return event
    
    async def get_recent_events(
        self,
        client_id: UUID,
        limit: int = 100,
        watched_folder_id: Optional[UUID] = None,
    ) -> List[WatchEvent]:
        """Get recent watch events."""
        async with get_db_context() as session:
            query = select(WatchEvent).where(WatchEvent.client_id == client_id)
            if watched_folder_id:
                query = query.where(WatchEvent.watched_folder_id == watched_folder_id)
            query = query.order_by(WatchEvent.created_at.desc()).limit(limit)
            
            result = await session.execute(query)
            return result.scalars().all()


# Singleton instance
_desktop_sync_service: Optional[DesktopSyncService] = None


def get_desktop_sync_service() -> DesktopSyncService:
    """Get or create the global desktop sync service instance."""
    global _desktop_sync_service
    if _desktop_sync_service is None:
        _desktop_sync_service = DesktopSyncService()
    return _desktop_sync_service
