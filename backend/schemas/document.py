"""
Document schemas for upload, status, and response.
"""
from datetime import datetime
from uuid import UUID
from typing import Optional, List, Dict, Any

from pydantic import BaseModel, Field, ConfigDict


class DocumentUploadResponse(BaseModel):
    """Response after document upload initiation."""
    id: UUID
    filename: str
    status: str
    message: str
    
    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            "example": {
                "id": "123e4567-e89b-12d3-a456-426614174000",
                "filename": "research.pdf",
                "status": "pending",
                "message": "Document uploaded successfully. Processing will begin shortly.",
            }
        }
    )


class DocumentBase(BaseModel):
    """Base document schema."""
    filename: str
    original_filename: str
    file_type: str
    mime_type: str
    file_size: int
    file_hash: str


class DocumentResponse(DocumentBase):
    """Schema for document response."""
    id: UUID
    workspace_id: UUID
    status: str
    error_message: Optional[str] = None
    metadata: Dict[str, Any]
    chunk_count: int
    created_at: datetime
    updated_at: datetime
    processed_at: Optional[datetime] = None
    
    model_config = ConfigDict(from_attributes=True)


class DocumentListResponse(BaseModel):
    """Schema for paginated document list response."""
    documents: List[DocumentResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class DocumentStatusResponse(BaseModel):
    """Schema for document processing status."""
    id: UUID
    filename: str
    status: str
    progress: int = Field(default=0, ge=0, le=100)
    error_message: Optional[str] = None
    chunk_count: int
    created_at: datetime
    updated_at: datetime
    
    model_config = ConfigDict(from_attributes=True)