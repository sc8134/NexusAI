"""
Workspace routes — dual mode.

Mock mode: in-memory mock store (mock.store.workspaces).
Real mode: SQLAlchemy async queries against the workspaces table,
           with graceful fallback to mock store on DB error.
"""
import logging
from datetime import datetime, timezone
from uuid import uuid4
from typing import Optional

from fastapi import APIRouter, status, HTTPException
from pydantic import BaseModel

from core.mode import is_mock_mode
from mock.store import workspaces

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])
logger = logging.getLogger("nexusai.workspaces")


class WorkspaceCreate(BaseModel):
    name: str
    description: Optional[str] = None


class WorkspaceUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


# ── Helpers ───────────────────────────────────────────────────────────────────

def _ws_list():
    return sorted(workspaces.values(), key=lambda w: w["updated_at"], reverse=True)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ── Routes ────────────────────────────────────────────────────────────────────

@router.get("")
async def list_workspaces():
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.workspace import Workspace
            from sqlalchemy import select

            async with get_db_context() as db:
                result = await db.execute(select(Workspace))
                rows = result.scalars().all()
            items = [
                {
                    "id": str(w.id),
                    "name": w.name,
                    "description": w.description,
                    "owner_id": str(w.owner_id),
                    "is_active": w.is_active,
                    "settings": w.settings or {},
                    "created_at": w.created_at.isoformat() if w.created_at else _now(),
                    "updated_at": w.updated_at.isoformat() if w.updated_at else _now(),
                    "member_count": 1,
                    "document_count": 0,
                }
                for w in rows
            ]
            return {"workspaces": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}
        except Exception as exc:
            logger.warning("list_workspaces real-mode error, using mock: %s", exc)

    items = _ws_list()
    return {"workspaces": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_workspace(data: WorkspaceCreate):
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.workspace import Workspace

            async with get_db_context() as db:
                ws = Workspace(name=data.name, description=data.description)
                db.add(ws)
                await db.flush()
                ws_dict = {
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
                await db.commit()
            return ws_dict
        except Exception as exc:
            logger.warning("create_workspace real-mode error, using mock: %s", exc)

    # Mock path
    now = _now()
    ws_id = f"ws-{uuid4().hex[:8]}"
    ws = {
        "id": ws_id,
        "name": data.name,
        "description": data.description,
        "owner_id": "dev-user",
        "is_active": True,
        "settings": {},
        "created_at": now,
        "updated_at": now,
        "member_count": 1,
        "document_count": 0,
    }
    workspaces[ws_id] = ws
    return ws


@router.get("/{workspace_id}")
async def get_workspace(workspace_id: str):
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.workspace import Workspace
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                result = await db.execute(
                    select(Workspace).where(Workspace.id == _uuid.UUID(workspace_id))
                )
                ws = result.scalar_one_or_none()
            if ws:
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
        except ValueError:
            pass  # not a UUID — fall through to mock
        except Exception as exc:
            logger.warning("get_workspace real-mode error, using mock: %s", exc)

    ws = workspaces.get(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    return ws


@router.patch("/{workspace_id}")
async def update_workspace(workspace_id: str, data: WorkspaceUpdate):
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.workspace import Workspace
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                result = await db.execute(
                    select(Workspace).where(Workspace.id == _uuid.UUID(workspace_id))
                )
                ws = result.scalar_one_or_none()
                if ws:
                    if data.name is not None:
                        ws.name = data.name
                    if data.description is not None:
                        ws.description = data.description
                    await db.commit()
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
        except ValueError:
            pass
        except Exception as exc:
            logger.warning("update_workspace real-mode error, using mock: %s", exc)

    ws = workspaces.get(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    if data.name is not None:
        ws["name"] = data.name
    if data.description is not None:
        ws["description"] = data.description
    ws["updated_at"] = _now()
    return ws


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(workspace_id: str):
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.workspace import Workspace
            from sqlalchemy import select
            import uuid as _uuid

            async with get_db_context() as db:
                result = await db.execute(
                    select(Workspace).where(Workspace.id == _uuid.UUID(workspace_id))
                )
                ws = result.scalar_one_or_none()
                if ws:
                    await db.delete(ws)
                    await db.commit()
                    return
        except ValueError:
            pass
        except Exception as exc:
            logger.warning("delete_workspace real-mode error, using mock: %s", exc)

    if workspace_id not in workspaces:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    del workspaces[workspace_id]


@router.get("/{workspace_id}/members")
async def list_members(workspace_id: str):
    if workspace_id not in workspaces and is_mock_mode():
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    return [{"id": "dev-user", "email": "dev@nexusai.local", "full_name": "Dev User", "role": "owner"}]


@router.get("/{workspace_id}/stats")
async def workspace_stats(workspace_id: str):
    """Return document count, chunk count, and storage size for a workspace."""
    if not is_mock_mode():
        try:
            from core.database import get_db_context
            from models.document import Document
            from models.chunk import Chunk
            from sqlalchemy import select, func
            import uuid as _uuid

            async with get_db_context() as db:
                ws_uuid = _uuid.UUID(workspace_id)
                doc_count = (await db.execute(
                    select(func.count(Document.id)).where(Document.workspace_id == ws_uuid)
                )).scalar() or 0
                chunk_count = (await db.execute(
                    select(func.count(Chunk.id)).where(Chunk.workspace_id == ws_uuid)
                )).scalar() or 0
                total_size = (await db.execute(
                    select(func.sum(Document.file_size)).where(Document.workspace_id == ws_uuid)
                )).scalar() or 0

            return {
                "workspace_id": workspace_id,
                "document_count": doc_count,
                "chunk_count": chunk_count,
                "total_size_bytes": total_size,
            }
        except Exception as exc:
            logger.warning("workspace_stats real-mode error, using mock: %s", exc)

    # Mock stats
    from mock.store import documents as mock_docs
    ws_docs = [d for d in mock_docs.values() if d.get("workspace_id") == workspace_id]
    return {
        "workspace_id": workspace_id,
        "document_count": len(ws_docs),
        "chunk_count": sum(d.get("chunk_count", 0) for d in ws_docs),
        "total_size_bytes": sum(d.get("file_size", 0) for d in ws_docs),
    }
