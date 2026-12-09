"""
Engine health and status endpoint.

Exposes the state of the deterministic worker pool, the job queue,
Ollama availability, and DB connectivity in one place.
"""
from typing import Any

from fastapi import APIRouter

router = APIRouter(prefix="/engine", tags=["Engine"])


@router.get("/health")
async def engine_health() -> dict[str, Any]:
    """
    Returns the live state of the intelligence engine.

    Fields:
      worker_pool: running, job_types, queue_depth, last_error
      ollama: healthy (bool), model, cached (bool), optional (bool)
      database: healthy (bool)
      overall: 'healthy' | 'degraded'
    """
    # Worker pool
    pool_info: dict[str, Any] = {
        "running": False,
        "job_types": [],
        "queue_depth": 0,
        "last_error": None,
    }
    try:
        from engine.workers import get_worker_pool
        pool = get_worker_pool()
        pool_info = {
            "running": pool.is_running(),
            "job_types": pool.job_types(),
            "queue_depth": pool.queue_depth(),
            "last_error": pool.last_error,
        }
    except Exception as exc:
        pool_info["last_error"] = str(exc)

    # Ollama (use cached health — no extra round trip)
    ollama_info: dict[str, Any] = {
        "healthy": False,
        "model": "qwen3:8b",
        "cached": True,
        "optional": True,
    }
    try:
        from engine.coordinator import _ollama_cache
        from core.config import settings
        import time
        cached = (time.monotonic() - _ollama_cache["checked_at"]) < settings.COORDINATOR_HEALTH_CACHE_S
        ollama_info = {
            "healthy": _ollama_cache["healthy"],
            "model": settings.OLLAMA_GRAPH_MODEL,
            "cached": cached,
            "optional": True,
        }
    except Exception as exc:
        ollama_info["error"] = str(exc)

    # Database
    db_healthy = False
    db_error = None
    try:
        from core.database import get_db_context
        from sqlalchemy import select
        async with get_db_context() as db:
            await db.execute(select(1))
        db_healthy = True
    except Exception as exc:
        db_error = str(exc)

    overall = "healthy" if (db_healthy and pool_info.get("running")) else "degraded"

    return {
        "overall": overall,
        "worker_pool": pool_info,
        "ollama": ollama_info,
        "database": {"healthy": db_healthy, "error": db_error},
    }
