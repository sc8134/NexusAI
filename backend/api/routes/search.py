"""
Search routes: dual mode.

Mock mode: returns canned mock results.
Real mode: uses VectorSearch service with pgvector; falls back to mock on failure.
"""
import logging
import time
from typing import Optional

from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel

from core.mode import is_mock_mode
from core.errors import real_mode_error
from mock.store import MOCK_SEARCH_RESULTS, workspaces

router = APIRouter(prefix="/search", tags=["Search"])
logger = logging.getLogger("nexusai.search")


class SearchRequest(BaseModel):
    query: str
    search_type: str = "hybrid"
    limit: int = 10
    document_ids: Optional[list[str]] = None
    similarity_threshold: Optional[float] = None


@router.post("")
async def search(workspace_id: str = Query(...), request: SearchRequest = ...):
    if workspace_id not in workspaces and is_mock_mode():
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "Workspace not found"})

    start = time.perf_counter()

    if not is_mock_mode():
        try:
            from api.dependencies import get_vector_search_service
            import uuid as _uuid

            vs = get_vector_search_service()
            resp = await vs.search(
                query=request.query,
                workspace_id=_uuid.UUID(workspace_id),
                search_type=request.search_type,
                limit=request.limit,
            )
            latency = (time.perf_counter() - start) * 1000
            # Normalise result objects to dicts
            results = []
            for r in (resp.results or []):
                if isinstance(r, dict):
                    results.append(r)
                else:
                    results.append({
                        "chunk_id": str(getattr(r, "chunk_id", "")),
                        "document_id": str(getattr(r, "document_id", "")),
                        "document_filename": getattr(r, "document_filename", ""),
                        "content": getattr(r, "content", ""),
                        "chunk_index": getattr(r, "chunk_index", 0),
                        "token_count": getattr(r, "token_count", 0),
                        "score": getattr(r, "score", 0.0),
                        "search_type": getattr(r, "search_type", request.search_type),
                        "rank": getattr(r, "rank", 1),
                        "metadata": getattr(r, "metadata", {}),
                    })
            return {
                "results": results,
                "total_found": len(results),
                "query": request.query,
                "search_type": request.search_type,
                "latency_ms": round(latency, 2),
                "embedding_latency_ms": 0.0,
            }
        except Exception as exc:
            raise real_mode_error(exc, "search")

    # Mock path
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
    if workspace_id not in workspaces and is_mock_mode():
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
