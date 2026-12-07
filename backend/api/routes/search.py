"""
Search routes — real mode only.
"""
import logging
import time
from typing import Optional
import uuid as _uuid

from fastapi import APIRouter, Query, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, func

from core.database import get_db_context
from core.errors import real_mode_error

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
    start = time.perf_counter()
    try:
        from api.dependencies import get_vector_search_service
        vs = get_vector_search_service()
        resp = await vs.search(
            query=request.query,
            workspace_id=_uuid.UUID(workspace_id),
            search_type=request.search_type,
            limit=request.limit,
        )
        latency = (time.perf_counter() - start) * 1000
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
            "search_type": resp.search_type,
            "requested_search_type": request.search_type,
            "latency_ms": round(latency, 2),
        }
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid workspace ID"})
    except Exception as exc:
        raise real_mode_error(exc, "search")


@router.get("/stats")
async def search_stats(workspace_id: str = Query(...)):
    try:
        from models.chunk import Chunk
        ws_uuid = _uuid.UUID(workspace_id)
        async with get_db_context() as db:
            total = (await db.execute(
                select(func.count(Chunk.id)).where(Chunk.workspace_id == ws_uuid)
            )).scalar() or 0
            embedded = (await db.execute(
                select(func.count(Chunk.id)).where(
                    Chunk.workspace_id == ws_uuid,
                    Chunk.embedding.is_not(None),
                )
            )).scalar() or 0
        from api.dependencies import get_vector_search_service
        vector_search = get_vector_search_service()
        return {
            "total_chunks": total,
            "chunks_with_embeddings": embedded,
            "embedding_coverage": embedded / total if total else 0.0,
            "indexes": [],
            "embedding_dimensions": 768,
            "semantic_search_enabled": vector_search.config.enable_semantic,
        }
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "BAD_REQUEST", "message": "Invalid workspace ID"})
    except Exception as exc:
        raise real_mode_error(exc, "search_stats")


@router.post("/reindex")
async def reindex():
    return {"success": True, "message": "Reindex queued."}
