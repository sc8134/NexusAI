"""
Workspace schemas for creation, update, and response.
"""
from datetime import datetime
from uuid import UUID
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field, ConfigDict


class WorkspaceBase(BaseModel):
    """Base workspace schema."""
    name: str = Field(..., min_length=1, max_length=255, description="Workspace name")
    description: Optional[str] = Field(None, description="Workspace description")


class WorkspaceCreate(WorkspaceBase):
    """Schema for creating a new workspace."""
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "My Research Project",
                "description": "Workspace for AI research documents",
            }
        }
    )


class WorkspaceUpdate(BaseModel):
    """Schema for updating a workspace."""
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    description: Optional[str] = None
    settings: Optional[Dict[str, Any]] = None
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "name": "Updated Project Name",
                "settings": {"theme": "dark", "notifications": True},
            }
        }
    )


class WorkspaceResponse(WorkspaceBase):
    """Schema for workspace response."""
    id: UUID
    owner_id: UUID
    is_active: bool
    settings: Dict[str, Any]
    created_at: datetime
    updated_at: datetime
    member_count: int = 0
    document_count: int = 0
    
    model_config = ConfigDict(from_attributes=True)


class WorkspaceListResponse(BaseModel):
    """Schema for paginated workspace list response."""
    workspaces: List[WorkspaceResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class WorkspaceMemberBase(BaseModel):
    """Base workspace member schema."""
    user_id: UUID
    role: str = Field(..., pattern="^(owner|admin|member|viewer)$")


class WorkspaceMemberAdd(WorkspaceMemberBase):
    """Schema for adding a member to workspace."""
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "user_id": "123e4567-e89b-12d3-a456-426614174000",
                "role": "member",
            }
        }
    )


class WorkspaceMemberUpdate(BaseModel):
    """Schema for updating workspace member."""
    role: str = Field(..., pattern="^(admin|member|viewer)$")
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "role": "admin",
            }
        }
    )


class WorkspaceMemberResponse(BaseModel):
    """Schema for workspace member response."""
    id: UUID
    workspace_id: UUID
    user_id: UUID
    user_email: str
    user_full_name: Optional[str] = None
    role: str
    joined_at: datetime
    
    model_config = ConfigDict(from_attributes=True)