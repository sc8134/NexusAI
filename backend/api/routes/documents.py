"""
Document routes — real mode only.
"""
import logging
from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, status, HTTPException, UploadFile, File, Form, Query
from sqlalchemy import select, update

from core.database import get_db_context
from core.errors import real_mode_error
from models.document import Document, DocumentStatus, DocumentType

router = APIRouter(prefix="/documents", tags=["Documents"])
logger = logging.getLogger("nexusai.documents")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _doc_to_dict(d: Document) -> dict:
    return {
        "id": str(d.id),
        "workspace_id": str(d.workspace_id),
        "filename": d.filename,
        "original_filename": d.original_filename or d.filename,
        "file_type": d.file_type.value if hasattr(d.file_type, "value") else str(d.file_type or ""),
        "mime_type": d.mime_type or "application/octet-stream",
        "file_size": d.file_size or 0,
        "file_hash": d.file_hash or "",
        "storage_path": d.storage_path or "",
        "status": d.status.value if hasattr(d.status, "value") else str(d.status),
        "error_message": d.error_message,
        "metadata": d.metadata_ or {},
        "chunk_count": d.chunk_count or 0,
        "created_at": d.created_at.isoformat() if d.created_at else _now(),
        "updated_at": d.updated_at.isoformat() if d.updated_at else _now(),
        "processed_at": d.processed_at.isoformat() if d.processed_at else None,
    }


@router.get("")
async def list_documents(workspace_id: str = Query(...)):
    try:
        async with get_db_context() as db:
            result = await db.execute(
                select(Document).where(Document.workspace_id == workspace_id)
                .order_by(Document.created_at.desc())
            )
            rows = result.scalars().all()
        items = [_doc_to_dict(d) for d in rows]
        return {"documents": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}
    except Exception as exc:
        raise real_mode_error(exc, "list_documents")


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_document(
    background_tasks: BackgroundTasks,
    workspace_id: str = Form(...),
    file: UploadFile = File(...),
):
    try:
        from services.file_storage import save_upload

        content = await file.read()
        doc_id = str(uuid4())
        ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else "unknown"
        storage_path, file_hash = save_upload(content, workspace_id, doc_id, file.filename)

        try:
            doc_type = DocumentType(ext)
        except ValueError:
            doc_type = DocumentType.UNKNOWN

        async with get_db_context() as db:
            doc = Document(
                id=doc_id,
                workspace_id=workspace_id,
                filename=file.filename,
                original_filename=file.filename,
                file_type=doc_type,
                mime_type=file.content_type or "application/octet-stream",
                file_size=len(content),
                file_hash=file_hash,
                storage_path=storage_path,
                status=DocumentStatus.PENDING,
            )
            db.add(doc)
            await db.commit()

        background_tasks.add_task(_process_document_background, doc_id, workspace_id)
        return {"id": doc_id, "filename": file.filename, "status": "pending", "message": "Document uploaded: processing started."}
    except HTTPException:
        raise
    except Exception as exc:
        raise real_mode_error(exc, "upload_document")


@router.get("/{document_id}")
async def get_document(document_id: str):
    try:
        async with get_db_context() as db:
            doc = (await db.execute(
                select(Document).where(Document.id == document_id)
            )).scalar_one_or_none()
        if not doc:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
        return _doc_to_dict(doc)
    except HTTPException:
        raise
    except Exception as exc:
        raise real_mode_error(exc, "get_document")


@router.get("/{document_id}/status")
async def get_document_status(document_id: str):
    try:
        async with get_db_context() as db:
            doc = (await db.execute(
                select(Document).where(Document.id == document_id)
            )).scalar_one_or_none()
        if not doc:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
        d = _doc_to_dict(doc)
        progress_map = {"pending": 0, "processing": 50, "indexed": 100, "failed": 0}
        return {
            "id": d["id"],
            "filename": d["original_filename"],
            "status": d["status"],
            "progress": progress_map.get(d["status"], 0),
            "error_message": d["error_message"],
            "chunk_count": d["chunk_count"],
            "created_at": d["created_at"],
            "updated_at": d["updated_at"],
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise real_mode_error(exc, "get_document_status")


@router.post("/{document_id}/reprocess")
async def reprocess_document(document_id: str, background_tasks: BackgroundTasks):
    try:
        async with get_db_context() as db:
            doc = (await db.execute(
                select(Document).where(Document.id == document_id)
            )).scalar_one_or_none()
        if not doc:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
        workspace_id = str(doc.workspace_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise real_mode_error(exc, "reprocess_document")

    background_tasks.add_task(_process_document_background, document_id, workspace_id)
    return {"id": document_id, "status": "processing", "message": "Reprocessing started."}


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: str):
    try:
        from services.file_storage import delete_file as _delete_file
        async with get_db_context() as db:
            doc = (await db.execute(
                select(Document).where(Document.id == document_id)
            )).scalar_one_or_none()
            if not doc:
                raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
            if doc.storage_path:
                try:
                    _delete_file(doc.storage_path)
                except Exception:
                    pass
            await db.delete(doc)
            await db.commit()
    except HTTPException:
        raise
    except Exception as exc:
        raise real_mode_error(exc, "delete_document")


@router.post("/{document_id}/process")
async def trigger_processing(document_id: str, background_tasks: BackgroundTasks):
    try:
        async with get_db_context() as db:
            doc = (await db.execute(
                select(Document).where(Document.id == document_id)
            )).scalar_one_or_none()
        if not doc:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
        workspace_id = str(doc.workspace_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise real_mode_error(exc, "trigger_processing")

    background_tasks.add_task(_process_document_background, document_id, workspace_id)
    return {"id": document_id, "status": "processing", "message": "Processing started."}


# ---------------------------------------------------------------------------
# Background processing
# ---------------------------------------------------------------------------

async def _process_document_background(document_id: str, workspace_id: str) -> None:
    """Parse → chunk → embed → store. Marks failed on error."""
    from core.database import get_db_context
    from models.document import Document, DocumentStatus
    from sqlalchemy import update as _update

    # Mark processing
    try:
        async with get_db_context() as db:
            await db.execute(
                _update(Document).where(Document.id == document_id)
                .values(status=DocumentStatus.PROCESSING)
            )
            await db.commit()
    except Exception as exc:
        logger.warning("process_doc status update error: %s", exc)
        return

    try:
        from services.document_processor import get_document_processor
        import uuid as _uuid
        result = await get_document_processor().process_document(
            _uuid.UUID(document_id), _uuid.UUID(workspace_id)
        )
        if result.success:
            logger.info("document_processed id=%s chunks=%s", document_id, result.chunk_count)
        else:
            logger.warning("document_failed id=%s error=%s", document_id, result.error)
    except Exception as exc:
        logger.warning("document_pipeline_error: %s", exc)
        try:
            async with get_db_context() as db:
                await db.execute(
                    _update(Document).where(Document.id == document_id)
                    .values(status=DocumentStatus.FAILED, error_message=str(exc))
                )
                await db.commit()
        except Exception:
            pass
