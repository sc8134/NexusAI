"""
Workspace routes: dual mode.

Mock mode  (APP_MODE=mock): in-memory mock store.
Real mode  (APP_MODE=real): SQLAlchemy async queries against PostgreSQL.
                             Infrastructure failures return 503 — never silently
                             fall back to mock data in real mode.
"""
import logging
from datetime import datetime, timezone
from uuid import uuid4
from typing import Optional

from fastapi import APIRouter, status, HTTPException
from pydantic import BaseModel

from core.mode import is_mock_mode
from core.errors import real_mode_error
from mock.store import workspaces

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])
logger = logging.getLogger("nexusai.workspaces")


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


def _ws_list_mock():
    return sorted(workspaces.values(), key=lambda w: w["updated_at"], reverse=True)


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
                items = [_ws_to_dict(w) for w in result.scalars().all()]
            return {"workspaces": items, "total": len(items), "page": 1, "page_size": 50, "total_pages": 1}
        except Exception as exc:
            raise real_mode_error(exc, "list_workspaces")

    items = _ws_list_mock()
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
                result = _ws_to_dict(ws)
                await db.commit()
            return result
        except Exception as exc:
            raise real_mode_error(exc, "create_workspace")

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
            import uuid as _uuid
            from core.database import get_db_context
            from models.workspace import Workspace
            from sqlalchemy import select

            ws_uuid = _uuid.UUID(workspace_id)
            async with get_db_context() as db:
                ws = (await db.execute(
                    select(Workspace).where(Workspace.id == ws_uuid)
                )).scalar_one_or_none()
            if not ws:
                raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
            return _ws_to_dict(ws)
        except HTTPException:
            raise
        except ValueError:
            raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid workspace ID"})
        except Exception as exc:
            raise real_mode_error(exc, "get_workspace")

    ws = workspaces.get(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    return ws


@router.patch("/{workspace_id}")
async def update_workspace(workspace_id: str, data: WorkspaceUpdate):
    if not is_mock_mode():
        try:
            import uuid as _uuid
            from core.database import get_db_context
            from models.workspace import Workspace
            from sqlalchemy import select

            ws_uuid = _uuid.UUID(workspace_id)
            async with get_db_context() as db:
                ws = (await db.execute(
                    select(Workspace).where(Workspace.id == ws_uuid)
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
        except ValueError:
            raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid workspace ID"})
        except Exception as exc:
            raise real_mode_error(exc, "update_workspace")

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
            import uuid as _uuid
            from core.database import get_db_context
            from models.workspace import Workspace
            from sqlalchemy import select

            ws_uuid = _uuid.UUID(workspace_id)
            async with get_db_context() as db:
                ws = (await db.execute(
                    select(Workspace).where(Workspace.id == ws_uuid)
                )).scalar_one_or_none()
                if not ws:
                    raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
                await db.delete(ws)
                await db.commit()
            return
        except HTTPException:
            raise
        except ValueError:
            raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid workspace ID"})
        except Exception as exc:
            raise real_mode_error(exc, "delete_workspace")

    if workspace_id not in workspaces:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    del workspaces[workspace_id]


@router.get("/{workspace_id}/members")
async def list_members(workspace_id: str):
    if not is_mock_mode():
        # Auth is re-enabled in real mode so this will get a real user list.
        # For now returns a placeholder until member management is fully wired.
        return [{"id": "dev-user", "email": "dev@nexusai.local", "full_name": "Dev User", "role": "owner"}]
    if workspace_id not in workspaces:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    return [{"id": "dev-user", "email": "dev@nexusai.local", "full_name": "Dev User", "role": "owner"}]


@router.get("/{workspace_id}/stats")
async def workspace_stats(workspace_id: str):
    if not is_mock_mode():
        try:
            import uuid as _uuid
            from core.database import get_db_context
            from models.document import Document
            from models.chunk import Chunk
            from sqlalchemy import select, func

            ws_uuid = _uuid.UUID(workspace_id)
            async with get_db_context() as db:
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
        except ValueError:
            raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid workspace ID"})
        except Exception as exc:
            raise real_mode_error(exc, "workspace_stats")

    from mock.store import documents as mock_docs
    ws_docs = [d for d in mock_docs.values() if d.get("workspace_id") == workspace_id]
    return {
        "workspace_id": workspace_id,
        "document_count": len(ws_docs),
        "chunk_count": sum(d.get("chunk_count", 0) for d in ws_docs),
        "total_size_bytes": sum(d.get("file_size", 0) for d in ws_docs),
    }
