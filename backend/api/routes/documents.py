"""
Document API routes.
Handles file upload, listing, status checking, and deletion.
"""
import os
import hashlib
import mimetypes
from pathlib import Path
from uuid import UUID
from typing import Annotated

from fastapi import (
    APIRouter, Depends, status, UploadFile, File, Form, HTTPException
)
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload

from core.config import settings
from core.database import get_db
from core.exceptions import raise_not_found, raise_forbidden, raise_validation_error, raise_conflict
from core.logging import api_logger, storage_logger
from api.dependencies import get_current_user, get_workspace, get_pagination
from models.user import User
from models.workspace import Workspace
from models.document import Document, DocumentStatus, DocumentType
from schemas.document import (
    DocumentUploadResponse,
    DocumentResponse,
    DocumentListResponse,
    DocumentStatusResponse,
)
from schemas.common import PaginatedResponse
from workers.document_worker import get_document_worker

router = APIRouter(prefix="/documents", tags=["Documents"])

# File type detection
MIME_TO_TYPE = {
    "application/pdf": DocumentType.PDF,
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": DocumentType.DOCX,
    "text/plain": DocumentType.TXT,
    "text/markdown": DocumentType.MD,
    "text/csv": DocumentType.CSV,
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": DocumentType.XLSX,
}

EXTENSION_TO_TYPE = {
    ".pdf": DocumentType.PDF,
    ".docx": DocumentType.DOCX,
    ".txt": DocumentType.TXT,
    ".md": DocumentType.MD,
    ".csv": DocumentType.CSV,
    ".xlsx": DocumentType.XLSX,
}


def detect_document_type(filename: str, mime_type: str) -> DocumentType:
    """Detect document type from filename and MIME type."""
    # Try MIME type first
    if mime_type in MIME_TO_TYPE:
        return MIME_TO_TYPE[mime_type]
    
    # Try extension
    ext = Path(filename).suffix.lower()
    if ext in EXTENSION_TO_TYPE:
        return EXTENSION_TO_TYPE[ext]
    
    return DocumentType.UNKNOWN


def validate_file(file: UploadFile) -> tuple[bool, str]:
    """Validate uploaded file."""
    # Check file size
    if file.size and file.size > settings.STORAGE_MAX_FILE_SIZE:
        return False, f"File size exceeds maximum allowed size of {settings.STORAGE_MAX_FILE_SIZE / (1024*1024)}MB"
    
    # Check MIME type
    if file.content_type not in settings.STORAGE_ALLOWED_TYPES:
        return False, f"File type {file.content_type} is not allowed"
    
    return True, ""


def compute_file_hash(file_path: Path) -> str:
    """Compute SHA-256 hash of file."""
    sha256 = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(8192), b""):
            sha256.update(chunk)
    return sha256.hexdigest()


@router.post("/upload", response_model=DocumentUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    workspace_id: Annotated[UUID, Form()],
    file: Annotated[UploadFile, File()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Upload a document to a workspace.
    
    The file is saved to local storage and a document record is created.
    Processing happens asynchronously in the background.
    """
    # Verify workspace access
    workspace = await db.execute(
        select(Workspace).where(Workspace.id == workspace_id)
    )
    workspace = workspace.scalar_one_or_none()
    
    if not workspace:
        raise_not_found("Workspace", workspace_id)
    
    # Check if user is owner or member
    from models.workspace import WorkspaceMember
    is_owner = workspace.owner_id == current_user.id
    is_member = False
    if not is_owner:
        member = await db.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == current_user.id,
            )
        )
        is_member = member.scalar_one_or_none() is not None
    
    if not (is_owner or is_member):
        raise_forbidden("Access denied to this workspace")
    
    # Validate file
    is_valid, error = validate_file(file)
    if not is_valid:
        raise_validation_error(error)
    
    # Create storage directory
    storage_path = Path(settings.STORAGE_LOCAL_PATH) / "uploads" / str(workspace_id)
    storage_path.mkdir(parents=True, exist_ok=True)
    
    # Generate unique filename
    file_ext = Path(file.filename).suffix
    unique_filename = f"{UUID.__new__(UUID).hex}{file_ext}"
    file_path = storage_path / unique_filename
    
    # Save file
    try:
        content = await file.read()
        with open(file_path, "wb") as f:
            f.write(content)
    except Exception as e:
        storage_logger.error("file_save_failed", error=str(e), filename=file.filename)
        raise HTTPException(status_code=500, detail="Failed to save file")
    
    # Compute file hash
    file_hash = compute_file_hash(file_path)
    
    # Check for duplicate
    existing = await db.execute(
        select(Document).where(
            Document.workspace_id == workspace_id,
            Document.file_hash == file_hash,
        )
    )
    if existing.scalar_one_or_none():
        # Clean up uploaded file
        file_path.unlink(missing_ok=True)
        raise_conflict("A file with the same content already exists in this workspace")
    
    # Detect document type
    mime_type = file.content_type or mimetypes.guess_type(file.filename)[0] or "application/octet-stream"
    doc_type = detect_document_type(file.filename, mime_type)
    
    # Create document record
    document = Document(
        workspace_id=workspace_id,
        filename=unique_filename,
        original_filename=file.filename,
        file_type=doc_type,
        mime_type=mime_type,
        file_size=len(content),
        file_hash=file_hash,
        storage_path=str(file_path),
        status=DocumentStatus.PENDING,
    )
    
    db.add(document)
    await db.commit()
    await db.refresh(document)
    
    storage_logger.info(
        "document_uploaded",
        document_id=str(document.id),
        workspace_id=str(workspace_id),
        filename=file.filename,
        size=len(content),
    )
    
    # Queue document for background processing
    try:
        worker = get_document_worker()
        job_id = await worker.process_document(document.id, workspace_id)
        
        # Update document with job ID
        document.metadata_ = {
            **(document.metadata_ or {}),
            "processing_job_id": job_id,
        }
        await db.commit()
        
        storage_logger.info(
            "document_processing_queued",
            document_id=str(document.id),
            job_id=job_id,
        )
    except Exception as e:
        # Log but don't fail upload if queueing fails
        storage_logger.error(
            "document_queue_failed",
            document_id=str(document.id),
            error=str(e),
        )
        # Document stays in PENDING status, can be retried manually
    
    return DocumentUploadResponse(
        id=document.id,
        filename=document.filename,
        status=document.status.value,
        message="Document uploaded successfully. Processing will begin shortly.",
    )


@router.get("", response_model=DocumentListResponse)
async def list_documents(
    workspace_id: Annotated[UUID, Query()],
    pagination: Annotated[dict, Depends(get_pagination)],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    List documents in a workspace.
    """
    # Verify workspace access
    workspace = await db.execute(
        select(Workspace).where(Workspace.id == workspace_id)
    )
    workspace = workspace.scalar_one_or_none()
    
    if not workspace:
        raise_not_found("Workspace", workspace_id)
    
    # Check access
    from models.workspace import WorkspaceMember
    is_owner = workspace.owner_id == current_user.id
    is_member = False
    if not is_owner:
        member = await db.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace_id,
                WorkspaceMember.user_id == current_user.id,
            )
        )
        is_member = member.scalar_one_or_none() is not None
    
    if not (is_owner or is_member):
        raise_forbidden("Access denied to this workspace")
    
    # Query documents
    query = select(Document).where(Document.workspace_id == workspace_id).order_by(Document.created_at.desc())
    
    # Count total
    count_query = select(func.count()).select_from(query.subquery())
    total = await db.scalar(count_query)
    
    # Apply pagination
    query = query.offset(pagination["page_size"] * (pagination["page"] - 1)).limit(pagination["page_size"])
    
    result = await db.execute(query)
    documents = result.scalars().all()
    
    doc_responses = [
        DocumentResponse(
            id=doc.id,
            workspace_id=doc.workspace_id,
            filename=doc.filename,
            original_filename=doc.original_filename,
            file_type=doc.file_type.value,
            mime_type=doc.mime_type,
            file_size=doc.file_size,
            file_hash=doc.file_hash,
            status=doc.status.value,
            error_message=doc.error_message,
            metadata=doc.metadata_,
            chunk_count=doc.chunk_count,
            created_at=doc.created_at,
            updated_at=doc.updated_at,
            processed_at=doc.processed_at,
        )
        for doc in documents
    ]
    
    return DocumentListResponse(
        documents=doc_responses,
        total=total,
        page=pagination["page"],
        page_size=pagination["page_size"],
        total_pages=(total + pagination["page_size"] - 1) // pagination["page_size"],
    )


@router.get("/{document_id}", response_model=DocumentResponse)
async def get_document(
    document_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Get document details by ID.
    """
    result = await db.execute(
        select(Document).where(Document.id == document_id)
    )
    document = result.scalar_one_or_none()
    
    if not document:
        raise_not_found("Document", document_id)
    
    # Verify workspace access
    workspace = await db.execute(
        select(Workspace).where(Workspace.id == document.workspace_id)
    )
    workspace = workspace.scalar_one_or_none()
    
    if not workspace:
        raise_not_found("Workspace", document.workspace_id)
    
    from models.workspace import WorkspaceMember
    is_owner = workspace.owner_id == current_user.id
    is_member = False
    if not is_owner:
        member = await db.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace.id,
                WorkspaceMember.user_id == current_user.id,
            )
        )
        is_member = member.scalar_one_or_none() is not None
    
    if not (is_owner or is_member):
        raise_forbidden("Access denied to this document")
    
    return DocumentResponse(
        id=document.id,
        workspace_id=document.workspace_id,
        filename=document.filename,
        original_filename=document.original_filename,
        file_type=document.file_type.value,
        mime_type=document.mime_type,
        file_size=document.file_size,
        file_hash=document.file_hash,
        status=document.status.value,
        error_message=document.error_message,
        metadata=document.metadata_,
        chunk_count=document.chunk_count,
        created_at=document.created_at,
        updated_at=document.updated_at,
        processed_at=document.processed_at,
    )


@router.get("/{document_id}/status", response_model=DocumentStatusResponse)
async def get_document_status(
    document_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Get document processing status.
    """
    result = await db.execute(
        select(Document).where(Document.id == document_id)
    )
    document = result.scalar_one_or_none()
    
    if not document:
        raise_not_found("Document", document_id)
    
    # Verify workspace access (same as above)
    workspace = await db.execute(
        select(Workspace).where(Workspace.id == document.workspace_id)
    )
    workspace = workspace.scalar_one_or_none()
    
    if not workspace:
        raise_not_found("Workspace", document.workspace_id)
    
    from models.workspace import WorkspaceMember
    is_owner = workspace.owner_id == current_user.id
    is_member = False
    if not is_owner:
        member = await db.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace.id,
                WorkspaceMember.user_id == current_user.id,
            )
        )
        is_member = member.scalar_one_or_none() is not None
    
    if not (is_owner or is_member):
        raise_forbidden("Access denied to this document")
    
    # Calculate progress based on status
    progress_map = {
        DocumentStatus.PENDING: 0,
        DocumentStatus.PROCESSING: 50,
        DocumentStatus.INDEXED: 100,
        DocumentStatus.FAILED: 0,
    }
    
    return DocumentStatusResponse(
        id=document.id,
        filename=document.original_filename,
        status=document.status.value,
        progress=progress_map.get(document.status, 0),
        error_message=document.error_message,
        chunk_count=document.chunk_count,
        created_at=document.created_at,
        updated_at=document.updated_at,
    )


@router.post("/{document_id}/reprocess", response_model=DocumentUploadResponse)
async def reprocess_document(
    document_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Reprocess a document (re-parse, re-chunk, re-embed).
    
    Useful when processing failed or after configuration changes.
    """
    result = await db.execute(
        select(Document).where(Document.id == document_id)
    )
    document = result.scalar_one_or_none()
    
    if not document:
        raise_not_found("Document", document_id)
    
    # Verify workspace access
    workspace = await db.execute(
        select(Workspace).where(Workspace.id == document.workspace_id)
    )
    workspace = workspace.scalar_one_or_none()
    
    if not workspace:
        raise_not_found("Workspace", document.workspace_id)
    
    from models.workspace import WorkspaceMember
    is_owner = workspace.owner_id == current_user.id
    is_member = False
    if not is_owner:
        member = await db.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace.id,
                WorkspaceMember.user_id == current_user.id,
            )
        )
        is_member = member.scalar_one_or_none() is not None
    
    if not (is_owner or is_member):
        raise_forbidden("Access denied to this document")
    
    # Queue for reprocessing
    try:
        worker = get_document_worker()
        job_id = await worker.reprocess_document(document.id, workspace.id)
        
        # Update document status
        document.status = DocumentStatus.PENDING
        document.error_message = None
        document.metadata_ = {
            **(document.metadata_ or {}),
            "processing_job_id": job_id,
        }
        await db.commit()
        
        storage_logger.info(
            "document_reprocessing_queued",
            document_id=str(document.id),
            job_id=job_id,
        )
    except Exception as e:
        storage_logger.error(
            "document_requeue_failed",
            document_id=str(document.id),
            error=str(e),
        )
        raise HTTPException(status_code=500, detail="Failed to queue reprocessing")
    
    return DocumentUploadResponse(
        id=document.id,
        filename=document.filename,
        status=document.status.value,
        message="Document queued for reprocessing.",
    )


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(
    document_id: UUID,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Delete a document.
    
    Removes the document record and the physical file from storage.
    """
    result = await db.execute(
        select(Document).where(Document.id == document_id)
    )
    document = result.scalar_one_or_none()
    
    if not document:
        raise_not_found("Document", document_id)
    
    # Verify workspace access and permissions
    workspace = await db.execute(
        select(Workspace).where(Workspace.id == document.workspace_id)
    )
    workspace = workspace.scalar_one_or_none()
    
    if not workspace:
        raise_not_found("Workspace", document.workspace_id)
    
    from models.workspace import WorkspaceMember
    is_owner = workspace.owner_id == current_user.id
    is_admin = False
    if not is_owner:
        member = await db.execute(
            select(WorkspaceMember).where(
                WorkspaceMember.workspace_id == workspace.id,
                WorkspaceMember.user_id == current_user.id,
            )
        )
        member = member.scalar_one_or_none()
        is_admin = member and member.role.value in ["admin", "owner"]
    
    if not (is_owner or is_admin):
        raise_forbidden("Insufficient permissions to delete this document")
    
    # Delete physical file
    file_path = Path(document.storage_path)
    if file_path.exists():
        try:
            file_path.unlink()
        except Exception as e:
            storage_logger.error("file_delete_failed", path=str(file_path), error=str(e))
    
    # Delete document record (cascades to chunks)
    await db.delete(document)
    await db.commit()
    
    storage_logger.info("document_deleted", document_id=str(document_id), workspace_id=str(workspace.id))