"""
Workspace routes — real mode only (SQLite via SQLAlchemy).
"""
import logging
from datetime import datetime, timezone
from typing import Optional
import uuid as _uuid

from fastapi import APIRouter, status, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func

from core.database import get_db_context
from core.errors import real_mode_error
from models.workspace import Workspace

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])
logger = logging.getLogger("nexusai.workspaces")

DEV_USER_ID = _uuid.UUID("00000000-0000-0000-0000-000000000001")


class WorkspaceCreate(BaseModel):
    name: str
    description: Optional[str] = None


class WorkspaceUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ws_to_dict(ws) -> dict:
    return {
        "id": str(ws.id),
        "name": ws.name,
        "description": ws.description,
        "owner_id": str(ws.owner_id) if ws.owner_id else "dev-user",
        "is_active": ws.is_active,
        "settings": ws.settings or {},
        "created_at": ws.created_at.isoformat() if ws.created_at else _now(),
        "updated_at": ws.updated_at.isoformat() if ws.updated_at else _now(),
        "member_count": 1,
        "document_count": 0,
    }


@router.get("")
async def list_workspaces():
    try:
        async with get_db_context() as db:
            result = await db.execute(select(Workspace))
            items = [_ws_to_dict(w) for w in result.scalars().all()]
        return {"workspaces": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}
    except Exception as exc:
        raise real_mode_error(exc, "list_workspaces")


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_workspace(data: WorkspaceCreate):
    try:
        async with get_db_context() as db:
            ws = Workspace(name=data.name, description=data.description, owner_id=str(DEV_USER_ID))
            db.add(ws)
            await db.flush()
            result = _ws_to_dict(ws)
        return result
    except Exception as exc:
        raise real_mode_error(exc, "create_workspace")


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: str):
    try:
        async with get_db_context() as db:
            ws = (await db.execute(
                select(Workspace).where(Workspace.id == workspace_id)
            )).scalar_one_or_none()
        if not ws:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
        return _ws_to_dict(ws)
    except HTTPException:
        raise
    except Exception as exc:
        raise real_mode_error(exc, "get_workspace")


@router.patch("/{workspace_id}")
async def update_workspace(workspace_id: str, data: WorkspaceUpdate):
    try:
        async with get_db_context() as db:
            ws = (await db.execute(
                select(Workspace).where(Workspace.id == workspace_id)
            )).scalar_one_or_none()
            if not ws:
                raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
            if data.name is not None:
                ws.name = data.name
            if data.description is not None:
                ws.description = data.description
            await db.commit()
        return _ws_to_dict(ws)
    except HTTPException:
        raise
    except Exception as exc:
        raise real_mode_error(exc, "update_workspace")


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(workspace_id: str):
    try:
        async with get_db_context() as db:
            ws = (await db.execute(
                select(Workspace).where(Workspace.id == workspace_id)
            )).scalar_one_or_none()
            if not ws:
                raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
            await db.delete(ws)
            await db.commit()
    except HTTPException:
        raise
    except Exception as exc:
        raise real_mode_error(exc, "delete_workspace")


@router.get("/{workspace_id}/members")
async def list_members(workspace_id: str):
    return [{"id": "dev-user", "email": "dev@nexusai.local", "full_name": "Dev User", "role": "owner"}]


@router.get("/{workspace_id}/stats")
async def workspace_stats(workspace_id: str):
    try:
        from models.document import Document
        from models.chunk import Chunk

        async with get_db_context() as db:
            doc_count = (await db.execute(
                select(func.count(Document.id)).where(Document.workspace_id == workspace_id)
            )).scalar() or 0
            chunk_count = (await db.execute(
                select(func.count(Chunk.id)).where(Chunk.workspace_id == workspace_id)
            )).scalar() or 0
            total_size = (await db.execute(
                select(func.sum(Document.file_size)).where(Document.workspace_id == workspace_id)
            )).scalar() or 0
        return {
            "workspace_id": workspace_id,
            "document_count": doc_count,
            "chunk_count": chunk_count,
            "total_size_bytes": total_size,
        }
    except Exception as exc:
        raise real_mode_error(exc, "workspace_stats")
