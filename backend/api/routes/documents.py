"""
Document routes: dual mode.

Mock mode: in-memory mock store (instant "indexed" for dev UX).
Real mode: saves file to disk, triggers background processing pipeline
           (parse → chunk → embed → store), falls back to mock on error.
"""
import logging
from datetime import datetime, timezone
from uuid import uuid4
from typing import Optional

from fastapi import APIRouter, BackgroundTasks, status, HTTPException, UploadFile, File, Form, Query

from core.mode import is_mock_mode
from core.errors import real_mode_error
from mock.store import documents, workspaces

router = APIRouter(prefix="/documents", tags=["Documents"])
logger = logging.getLogger("nexusai.documents")


def _docs_for_workspace(workspace_id: str):
    return [d for d in documents.values() if d["workspace_id"] == workspace_id]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@router.get("")
async def list_documents(workspace_id: str = Query(...)):
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.document import Document
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                result = await db.execute(
                    select(Document).where(Document.workspace_id == _uuid.UUID(workspace_id))
                )
                rows = result.scalars().all()
            items = [_doc_to_dict(d) for d in rows]
            return {"documents": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}
        except ValueError:
            raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid workspace ID"})
        except Exception as exc:
            raise real_mode_error(exc, "list_documents")

    if workspace_id not in workspaces:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    items = _docs_for_workspace(workspace_id)
    return {"documents": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}


def _doc_to_dict(d) -> dict:
    """Convert a Document ORM object to a plain dict."""
    return {
        "id": str(d.id),
        "workspace_id": str(d.workspace_id),
        "filename": d.filename,
        "original_filename": d.original_filename or d.filename,
        "file_type": d.file_type or "",
        "mime_type": d.mime_type or "application/octet-stream",
        "file_size": d.file_size or 0,
        "file_hash": d.file_hash or "",
        "storage_path": d.storage_path or "",
        "status": d.status.value if hasattr(d.status, "value") else str(d.status),
        "error_message": d.error_message,
        "metadata": d.metadata or {},
        "chunk_count": d.chunk_count or 0,
        "created_at": d.created_at.isoformat() if d.created_at else _now(),
        "updated_at": d.updated_at.isoformat() if d.updated_at else _now(),
        "processed_at": d.processed_at.isoformat() if d.processed_at else None,
    }


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_document(
    background_tasks: BackgroundTasks,
    workspace_id: str = Form(...),
    file: UploadFile = File(...),
):
    if workspace_id not in workspaces and is_mock_mode():
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})

    content = await file.read()

    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.document import Document, DocumentStatus, DocumentType
            from services.file_storage import save_upload
            import uuid as _uuid

            ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else "unknown"
            doc_id = str(_uuid.uuid4())
            storage_path, file_hash = save_upload(content, workspace_id, doc_id, file.filename)

            async with get_db_context() as db:
                try:
                    doc_type = DocumentType(ext)
                except ValueError:
                    doc_type = DocumentType.UNKNOWN

                doc = Document(
                    id=_uuid.UUID(doc_id),
                    workspace_id=_uuid.UUID(workspace_id),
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

            # Kick off background processing pipeline (parse → chunk → embed → store)
            background_tasks.add_task(_process_document_background, doc_id, workspace_id)

            return {"id": doc_id, "filename": file.filename, "status": "pending", "message": "Document uploaded: processing started."}
        except HTTPException:
            raise
        except Exception as exc:
            raise real_mode_error(exc, "upload_document")

    # Mock path
    now = _now()
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else "unknown"
    doc_id = f"doc-{uuid4().hex[:8]}"
    doc = {
        "id": doc_id,
        "workspace_id": workspace_id,
        "filename": file.filename,
        "original_filename": file.filename,
        "file_type": ext,
        "mime_type": file.content_type or "application/octet-stream",
        "file_size": len(content),
        "file_hash": f"mock-{doc_id}",
        "storage_path": f"/mock/{doc_id}.{ext}",
        "status": "indexed",
        "error_message": None,
        "metadata": {"mock": True},
        "chunk_count": max(1, len(content) // 500),
        "created_at": now,
        "updated_at": now,
        "processed_at": now,
    }
    documents[doc_id] = doc
    workspaces[workspace_id]["document_count"] = len(_docs_for_workspace(workspace_id))
    return {"id": doc_id, "filename": file.filename, "status": "indexed", "message": "Document uploaded (mock)."}


@router.get("/{document_id}")
async def get_document(document_id: str):
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.document import Document
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                result = await db.execute(
                    select(Document).where(Document.id == _uuid.UUID(document_id))
                )
                doc = result.scalar_one_or_none()
            if doc:
                return _doc_to_dict(doc)
        except ValueError:
            raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid document ID"})
        except Exception as exc:
            raise real_mode_error(exc, "get_document")

    doc = documents.get(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
    return doc


@router.get("/{document_id}/status")
async def get_document_status(document_id: str):
    doc_data = None
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.document import Document
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                result = await db.execute(
                    select(Document).where(Document.id == _uuid.UUID(document_id))
                )
                db_doc = result.scalar_one_or_none()
            if db_doc:
                doc_data = _doc_to_dict(db_doc)
        except Exception as exc:
            raise real_mode_error(exc, "get_document_status")

    if doc_data is None:
        doc_data = documents.get(document_id)
    if not doc_data:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})

    progress_map = {"pending": 0, "processing": 50, "indexed": 100, "failed": 0}
    return {
        "id": doc_data["id"],
        "filename": doc_data.get("original_filename", doc_data["filename"]),
        "status": doc_data["status"],
        "progress": progress_map.get(doc_data["status"], 0),
        "error_message": doc_data["error_message"],
        "chunk_count": doc_data["chunk_count"],
        "created_at": doc_data["created_at"],
        "updated_at": doc_data["updated_at"],
    }


@router.post("/{document_id}/reprocess")
async def reprocess_document(document_id: str):
    doc = documents.get(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
    doc["status"] = "indexed"
    doc["error_message"] = None
    return {"id": doc["id"], "filename": doc["filename"], "status": "indexed", "message": "Reprocessed (mock)."}


@router.delete("/{document_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_document(document_id: str):
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.document import Document
            from services.file_storage import delete_file
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                result = await db.execute(
                    select(Document).where(Document.id == _uuid.UUID(document_id))
                )
                doc = result.scalar_one_or_none()
                if doc:
                    if doc.storage_path:
                        delete_file(doc.storage_path)
                    await db.delete(doc)
                    await db.commit()
                    return
        except ValueError:
            raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid document ID"})
        except Exception as exc:
            raise real_mode_error(exc, "delete_document")

    doc = documents.get(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
    ws_id = doc["workspace_id"]
    del documents[document_id]
    if ws_id in workspaces:
        workspaces[ws_id]["document_count"] = len(_docs_for_workspace(ws_id))


@router.post("/{document_id}/process")
async def trigger_processing(document_id: str, background_tasks: BackgroundTasks):
    """Manually trigger processing for a pending/failed document (real mode only)."""
    if is_mock_mode():
        doc = documents.get(document_id)
        if not doc:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
        doc["status"] = "indexed"
        return {"id": document_id, "status": "indexed", "message": "Mock: processing triggered."}

    try:
        from core.database import get_db_context
        from models.document import Document
        from sqlalchemy import select
        import uuid as _uuid

        async with get_db_context() as db:
            result = await db.execute(select(Document).where(Document.id == _uuid.UUID(document_id)))
            doc = result.scalar_one_or_none()
        if not doc:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
        workspace_id = str(doc.workspace_id)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("trigger_processing lookup error: %s", exc)
        raise HTTPException(status_code=500, detail="Failed to look up document")

    background_tasks.add_task(_process_document_background, document_id, workspace_id)
    return {"id": document_id, "status": "processing", "message": "Processing started in background."}


# ---------------------------------------------------------------------------
# Background processing helpers
# ---------------------------------------------------------------------------

async def _process_document_background(document_id: str, workspace_id: str) -> None:
    """
    Run the full document pipeline in the background.

    parse → chunk → embed → store
    Falls back gracefully when Ollama is offline: marks the document as
    'failed' with a clear error message rather than silently dropping it.
    """
    import uuid as _uuid
    from core.database import get_db_context
    from models.document import Document, DocumentStatus
    from sqlalchemy import update

    doc_uuid = _uuid.UUID(document_id)
    ws_uuid = _uuid.UUID(workspace_id)

    # Mark as processing
    try:
        async with get_db_context() as db:
            await db.execute(
                update(Document).where(Document.id == doc_uuid).values(status=DocumentStatus.PROCESSING)
            )
            await db.commit()
    except Exception as exc:
        logger.warning("_process_document_background status update error: %s", exc)
        return

    try:
        from services.document_processor import get_document_processor
        processor = get_document_processor()
        result = await processor.process_document(doc_uuid, ws_uuid)
        if result.success:
            logger.info(
                "document_processed_ok",
                document_id=document_id,
                chunks=result.chunk_count,
                ms=round(result.processing_time_ms),
            )
        else:
            logger.warning("document_processing_failed", document_id=document_id, error=result.error)
    except Exception as exc:
        logger.warning("_process_document_background pipeline error: %s", exc)
        try:
            async with get_db_context() as db:
                await db.execute(
                    update(Document).where(Document.id == doc_uuid).values(
                        status=DocumentStatus.FAILED,
                        error_message=str(exc),
                    )
                )
                await db.commit()
        except Exception:
            pass
