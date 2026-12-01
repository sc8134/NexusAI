"""
Search routes — mock data (development mode).
"""
import time
from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel
from typing import Optional

from mock.store import MOCK_SEARCH_RESULTS, workspaces

router = APIRouter(prefix="/search", tags=["Search"])


class SearchRequest(BaseModel):
    query: str
    search_type: str = "hybrid"
    limit: int = 10
    document_ids: Optional[list[str]] = None
    similarity_threshold: Optional[float] = None


@router.post("")
async def search(workspace_id: str = Query(...), request: SearchRequest = ...):
    if workspace_id not in workspaces:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})

    start = time.perf_counter()
    # Return mock results filtered to requested limit
    results = MOCK_SEARCH_RESULTS[: request.limit]
    latency = (time.perf_counter() - start) * 1000

    return {
        "results": results,
        "total_found": len(results),
        "query": request.query,
        "search_type": request.search_type,
        "latency_ms": round(latency, 2),
        "embedding_latency_ms": 0.0,
    }


@router.get("/stats")
async def search_stats(workspace_id: str = Query(...)):
    if workspace_id not in workspaces:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})
    return {
        "total_chunks": 240,
        "chunks_with_embeddings": 240,
        "embedding_coverage": 1.0,
        "indexes": [{"name": "ix_chunks_embedding_hnsw", "size": "mock"}],
        "embedding_dimensions": 768,
    }


@router.post("/reindex")
async def reindex():
    return {"success": True, "message": "Mock: index already up to date."}
