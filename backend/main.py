"""
NexusAI Backend: dual-mode (APP_MODE=mock|real).

mock (default): no DB, Redis, or Ollama required; all routes use in-memory data.
real:           PostgreSQL + pgvector + Redis + Ollama (graceful fallback on connect error).
"""
from contextlib import asynccontextmanager
import logging
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from core.mode import is_mock_mode

logger = logging.getLogger("nexusai")

API_PREFIX = "/api/v1"

CORS_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:3000",
]

# Track service health for the /health endpoint
_service_status: dict[str, str] = {}


@asynccontextmanager
async def lifespan(app: FastAPI) -> None:
    global _service_status

    if is_mock_mode():
        logger.info("NexusAI starting in MOCK mode: no infrastructure required")
        _service_status = {
            "database": "skipped",
            "ollama": "skipped",
            "redis": "skipped",
        }
    else:
        logger.info("NexusAI starting in REAL mode: connecting to infrastructure")
        _service_status = {
            "database": "skipped",
            "ollama": "skipped",
            "redis": "skipped",
        }

        # Database init
        try:
            from core.database import init_db
            await init_db()
            _service_status["database"] = "connected"
            logger.info("Database initialized")
        except Exception as exc:
            logger.warning("Database init failed: continuing without DB: %s", exc)

        # Redis connect check
        try:
            from core.config import settings
            import redis.asyncio as redis
            client = redis.from_url(settings.REDIS_URL, socket_connect_timeout=2)
            await client.ping()
            await client.close()
            _service_status["redis"] = "connected"
            logger.info("Redis connected")
        except Exception as exc:
            logger.warning("Redis not available: continuing without Redis: %s", exc)

        # Ollama health check
        try:
            from ai.providers.ollama import OllamaLLMProvider, LLMConfig
            provider = OllamaLLMProvider(LLMConfig())
            result = await provider.health_check()
            if result.get("healthy"):
                _service_status["ollama"] = "healthy"
                logger.info("Ollama connected")
            else:
                logger.warning("Ollama not healthy: continuing without Ollama")
        except Exception as exc:
            logger.warning("Ollama not available: continuing without Ollama: %s", exc)

    yield

    # Shutdown
    if not is_mock_mode():
        try:
            from core.database import close_db
            await close_db()
        except Exception:
            pass


def create_app() -> FastAPI:
    app = FastAPI(
        title="NexusAI",
        version="0.1.0",
        description="Personal Intelligence Operating System API",
        docs_url="/docs",
        redoc_url="/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Any, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"code": "VALIDATION_ERROR", "message": "Validation failed", "details": exc.errors()},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_handler(request: Any, exc: StarletteHTTPException) -> JSONResponse:
        detail = exc.detail if isinstance(exc.detail, dict) else {"code": "HTTP_ERROR", "message": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=detail)

    # Import routers locally to avoid circular imports
    from api.routes.auth import router as auth_router
    from api.routes.workspaces import router as workspaces_router
    from api.routes.documents import router as documents_router
    from api.routes.search import router as search_router
    from api.routes.chat import router as chat_router
    from api.routes.repositories import router as repositories_router
    from api.routes.desktop import router as desktop_router
    from api.routes.knowledge_graph import router as knowledge_graph_router

    app.include_router(auth_router, prefix=API_PREFIX)
    app.include_router(workspaces_router, prefix=API_PREFIX)
    app.include_router(documents_router, prefix=API_PREFIX)
    app.include_router(search_router, prefix=API_PREFIX)
    app.include_router(chat_router, prefix=API_PREFIX)
    app.include_router(repositories_router, prefix=f"{API_PREFIX}/repositories", tags=["Repositories"])
    app.include_router(desktop_router, prefix=API_PREFIX)
    app.include_router(knowledge_graph_router, prefix=API_PREFIX)

    @app.get(f"{API_PREFIX}/health", tags=["Health"])
    async def health() -> dict[str, Any]:
        mode = "mock" if is_mock_mode() else "real"
        return {
            "status": "healthy",
            "mode": mode,
            "version": "0.1.0",
            "services": _service_status,
        }

    @app.get(f"{API_PREFIX}/stats", tags=["Health"])
    async def global_stats() -> dict[str, Any]:
        """Return aggregate counts across the whole application."""
        if not is_mock_mode():
            try:
                from core.database import get_db_context
                from models.workspace import Workspace
                from models.document import Document
                from models.chunk import Chunk
                from models.conversation import Conversation
                from models.repository import Repository
                from sqlalchemy import select, func

                async with get_db_context() as db:
                    ws_count = (await db.execute(select(func.count(Workspace.id)))).scalar() or 0
                    doc_count = (await db.execute(select(func.count(Document.id)))).scalar() or 0
                    chunk_count = (await db.execute(select(func.count(Chunk.id)))).scalar() or 0
                    conv_count = (await db.execute(select(func.count(Conversation.id)))).scalar() or 0
                    repo_count = (await db.execute(select(func.count(Repository.id)))).scalar() or 0

                return {
                    "workspaces": ws_count,
                    "documents": doc_count,
                    "chunks": chunk_count,
                    "conversations": conv_count,
                    "repositories": repo_count,
                    "mode": "real",
                }
            except Exception as exc:
                logger.warning("global_stats real-mode error: %s", exc)

        # Mock stats
        from mock.store import (
            workspaces as mock_ws,
            documents as mock_docs,
            conversations as mock_convs,
            repositories as mock_repos,
        )
        return {
            "workspaces": len(mock_ws),
            "documents": len(mock_docs),
            "chunks": sum(d.get("chunk_count", 0) for d in mock_docs.values()),
            "conversations": len(mock_convs),
            "repositories": len(mock_repos),
            "mode": "mock",
        }

    @app.get("/", tags=["Root"])
    async def root() -> dict[str, Any]:
        mode = "mock" if is_mock_mode() else "real"
        return {
            "name": "NexusAI",
            "version": "0.1.0",
            "mode": mode,
            "docs": "/docs",
            "health": f"{API_PREFIX}/health",
        }

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)