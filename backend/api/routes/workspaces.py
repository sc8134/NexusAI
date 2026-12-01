"""
Workspace routes — mock data (development mode).
Real DB implementation lives in git history; re-wire when infrastructure is ready.
"""
from datetime import datetime, timezone
from uuid import uuid4
from fastapi import APIRouter, status, HTTPException
from pydantic import BaseModel
from typing import Optional

from mock.store import workspaces

router = APIRouter(prefix="/workspaces", tags=["Workspaces"])


class WorkspaceCreate(BaseModel):
    name: str
    description: Optional[str] = None


class WorkspaceUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None


def _ws_list():
    return sorted(workspaces.values(), key=lambda w: w["updated_at"], reverse=True)


@router.get("")
async def list_workspaces():
    items = _ws_list()
    return {
        "workspaces": items,
        "total": len(items),
        "page": 1,
        "page_size": 50,
        "total_pages": 1,
    }


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_workspace(data: WorkspaceCreate):
    now = datetime.now(timezone.utc).isoformat()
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
    ws = workspaces.get(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    return ws


@router.patch("/{workspace_id}")
async def update_workspace(workspace_id: str, data: WorkspaceUpdate):
    ws = workspaces.get(workspace_id)
    if not ws:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    if data.name is not None:
        ws["name"] = data.name
    if data.description is not None:
        ws["description"] = data.description
    ws["updated_at"] = datetime.now(timezone.utc).isoformat()
    return ws


@router.delete("/{workspace_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_workspace(workspace_id: str):
    if workspace_id not in workspaces:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    del workspaces[workspace_id]


@router.get("/{workspace_id}/members")
async def list_members(workspace_id: str):
    if workspace_id not in workspaces:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    return [{"id": "dev-user", "email": "dev@nexusai.local", "full_name": "Dev User", "role": "owner"}]
