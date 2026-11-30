"""
Search API routes for semantic, keyword, and hybrid search.
"""
import logging
from uuid import UUID
from typing import Annotated, Optional

from fastapi import APIRouter, Depends, Query, HTTPException, status
from pydantic import BaseModel, Field, ConfigDict

from core.config import settings
from core.database import get_db
from core.exceptions import raise_not_found, raise_forbidden, raise_validation_error
from core.logging import api_logger
from api.dependencies import get_current_user, get_workspace, get_pagination
from models.user import User
from models.workspace import Workspace
from models.document import Document
from services.vector_search import get_vector_search_service, SearchResponse, SearchConfig
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

router = APIRouter(prefix="/search", tags=["Search"])


class SearchRequest(BaseModel):
    """Search request payload."""
    query: str = Field(..., min_length=1, max_length=1000, description="Search query")
    search_type: str = Field(default="hybrid", pattern="^(semantic|keyword|hybrid)$")
    limit: int = Field(default=10, ge=1, le=100)
    document_ids: Optional[list[UUID]] = None
    similarity_threshold: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "query": "machine learning algorithms",
                "search_type": "hybrid",
                "limit": 10,
            }
        }
    )


class SearchResultItem(BaseModel):
    """Single search result item."""
    chunk_id: UUID
    document_id: UUID
    document_filename: str
    content: str
    chunk_index: int
    token_count: int
    score: float
    search_type: str
    rank: int
    metadata: dict
    
    model_config = ConfigDict(from_attributes=True)


class SearchResponseModel(BaseModel):
    """Search response model."""
    results: list[SearchResultItem]
    total_found: int
    query: str
    search_type: str
    latency_ms: float
    embedding_latency_ms: float = 0.0
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "results": [
                    {
                        "chunk_id": "123e4567-e89b-12d3-a456-426614174000",
                        "document_id": "123e4567-e89b-12d3-a456-426614174001",
                        "document_filename": "research.pdf",
                        "content": "Machine learning algorithms...",
                        "chunk_index": 0,
                        "token_count": 256,
                        "score": 0.92,
                        "search_type": "hybrid",
                        "rank": 1,
                        "metadata": {},
                    }
                ],
                "total_found": 1,
                "query": "machine learning",
                "search_type": "hybrid",
                "latency_ms": 45.2,
                "embedding_latency_ms": 12.5,
            }
        }
    )


class SearchStatsResponse(BaseModel):
    """Search index statistics."""
    total_chunks: int
    chunks_with_embeddings: int
    embedding_coverage: float
    indexes: list[dict]
    embedding_dimensions: int
    
    model_config = ConfigDict(from_attributes=True)


@router.post("", response_model=SearchResponseModel)
async def search(
    workspace_id: Annotated[UUID, Query(description="Workspace ID")],
    request: SearchRequest,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Search documents in a workspace.
    
    Supports semantic, keyword, and hybrid search modes.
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
    
    # Perform search
    vector_search = get_vector_search_service()
    
    try:
        response: SearchResponse = await vector_search.search(
            query=request.query,
            workspace_id=workspace_id,
            search_type=request.search_type,
            limit=request.limit,
            document_ids=request.document_ids,
        )
    except Exception as e:
        api_logger.error("search_failed", query=request.query, error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "code": "SEARCH_ERROR",
                "message": "Search failed",
                "details": {"error": str(e)},
            },
        )
    
    # Convert to response model
    results = [
        SearchResultItem(
            chunk_id=r.chunk.id,
            document_id=r.document.id,
            document_filename=r.document.original_filename,
            content=r.chunk.content,
            chunk_index=r.chunk.chunk_index,
            token_count=r.chunk.token_count,
            score=r.score,
            search_type=r.search_type,
            rank=r.rank,
            metadata=r.chunk.metadata_,
        )
        for r in response.results
    ]
    
    api_logger.info(
        "search_completed",
        workspace_id=str(workspace_id),
        query=request.query[:50],
        search_type=request.search_type,
        results=len(results),
        latency_ms=response.latency_ms,
    )
    
    return SearchResponseModel(
        results=results,
        total_found=response.total_found,
        query=response.query,
        search_type=response.search_type,
        latency_ms=response.latency_ms,
        embedding_latency_ms=response.embedding_latency_ms,
    )


@router.get("/stats", response_model=SearchStatsResponse)
async def get_search_stats(
    workspace_id: Annotated[UUID, Query(description="Workspace ID")],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Get search index statistics for a workspace.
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
    
    # Get stats
    vector_search = get_vector_search_service()
    stats = await vector_search.get_index_stats()
    
    return SearchStatsResponse(**stats)


@router.post("/reindex")
async def create_hnsw_index(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
):
    """
    Create HNSW index for faster vector search (admin only).
    
    Note: Requires pgvector 0.5.0+ and sufficient data.
    """
    # Check admin role
    if current_user.role.value != "admin":
        raise_forbidden("Admin access required")
    
    vector_search = get_vector_search_service()
    success = await vector_search.create_hnsw_index()
    
    if success:
        return {"success": True, "message": "HNSW index created successfully"}
    else:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "code": "INDEX_CREATION_FAILED",
                "message": "Failed to create HNSW index",
                "details": {},
            },
        )