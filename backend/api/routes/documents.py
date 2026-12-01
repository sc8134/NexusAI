"""
Document routes — mock data (development mode).
"""
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, status, HTTPException, UploadFile, File, Form, Query
from typing import Optional
from uuid import UUID

from mock.store import documents, workspaces

router = APIRouter(prefix="/documents", tags=["Documents"])


def _docs_for_workspace(workspace_id: str):
    return [d for d in documents.values() if d["workspace_id"] == workspace_id]


@router.get("")
async def list_documents(workspace_id: str = Query(...)):
    if workspace_id not in workspaces:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    items = _docs_for_workspace(workspace_id)
    return {"documents": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_document(
    workspace_id: str = Form(...),
    file: UploadFile = File(...),
):
    if workspace_id not in workspaces:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})

    content = await file.read()
    now = datetime.now(timezone.utc).isoformat()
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
        "status": "indexed",          # mock: immediately indexed
        "error_message": None,
        "metadata": {"mock": True},
        "chunk_count": max(1, len(content) // 500),
        "created_at": now,
        "updated_at": now,
        "processed_at": now,
    }
    documents[doc_id] = doc

    # Update workspace doc count
    workspaces[workspace_id]["document_count"] = len(_docs_for_workspace(workspace_id))

    return {
        "id": doc_id,
        "filename": file.filename,
        "status": "indexed",
        "message": "Document uploaded (mock — no real processing in dev mode).",
    }


@router.get("/{document_id}")
async def get_document(document_id: str):
    doc = documents.get(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
    return doc


@router.get("/{document_id}/status")
async def get_document_status(document_id: str):
    doc = documents.get(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
    progress_map = {"pending": 0, "processing": 50, "indexed": 100, "failed": 0}
    return {
        "id": doc["id"],
        "filename": doc["original_filename"],
        "status": doc["status"],
        "progress": progress_map.get(doc["status"], 0),
        "error_message": doc["error_message"],
        "chunk_count": doc["chunk_count"],
        "created_at": doc["created_at"],
        "updated_at": doc["updated_at"],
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
    doc = documents.get(document_id)
    if not doc:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Document not found"})
    ws_id = doc["workspace_id"]
    del documents[document_id]
    if ws_id in workspaces:
        workspaces[ws_id]["document_count"] = len(_docs_for_workspace(ws_id))
