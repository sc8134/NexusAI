"""
NexusAI Backend — real mode, SQLite database.
"""
from contextlib import asynccontextmanager
import logging
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("nexusai")

API_PREFIX = "/api/v1"

CORS_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:3000",
]

_service_status: dict[str, str] = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    global _service_status
    logger.info("NexusAI starting in REAL mode")
    _service_status = {"database": "skipped", "ollama": "skipped", "redis": "skipped"}

    # Init database (creates all tables if they don't exist)
    try:
        import models  # noqa: F401 — registers all ORM models with Base.metadata
        from core.database import init_db
        await init_db()
        _service_status["database"] = "connected"
        logger.info("Database initialised (SQLite)")

        # Run any needed column migrations
        try:
            from sqlalchemy import text
            from core.database import get_engine
            async with (await get_engine().connect()) as conn:
                for stmt in [
                    "ALTER TABLE kg_entities ADD COLUMN confidence REAL NOT NULL DEFAULT 0.7",
                    "ALTER TABLE kg_relationships ADD COLUMN confidence REAL NOT NULL DEFAULT 0.6",
                ]:
                    try:
                        await conn.execute(text(stmt))
                        await conn.commit()
                    except Exception:
                        pass  # column already exists
        except Exception:
            pass

        # Seed dev user if it doesn't exist
        from core.database import get_db_context
        from models.user import User
        from sqlalchemy import select
        import uuid as _uuid

        DEV_USER_ID = "00000000-0000-0000-0000-000000000001"
        async with get_db_context() as db:
            existing = (await db.execute(select(User).where(User.id == DEV_USER_ID))).scalar_one_or_none()
            if not existing:
                from core.security import hash_password
                dev_user = User(
                    id=DEV_USER_ID,
                    email="dev@nexus.local",
                    password_hash=hash_password("DevPassword1!"),
                    full_name="Dev User",
                    is_active=True,
                    is_verified=True,
                )
                db.add(dev_user)
                await db.commit()
                logger.info("Dev user seeded (password: DevPassword1!)")

    except Exception as exc:
        logger.warning("Database init failed: %s", exc)

    # Optional: Ollama health check
    try:
        from ai.providers.ollama import OllamaLLMProvider, LLMConfig
        result = await OllamaLLMProvider(LLMConfig()).health_check()
        if result.get("healthy"):
            _service_status["ollama"] = "healthy"
            logger.info("Ollama connected")
        else:
            _service_status["ollama"] = "unavailable"
    except Exception:
        _service_status["ollama"] = "unavailable"

    # Start the deterministic engine worker pool
    try:
        from engine.workers import get_worker_pool
        await get_worker_pool().start()
        _service_status["engine_workers"] = "running"
        logger.info("Engine worker pool started")
    except Exception as exc:
        _service_status["engine_workers"] = "unavailable"
        logger.warning("Engine worker pool failed to start: %s", exc)

    yield

    try:
        from engine.workers import get_worker_pool
        pool = get_worker_pool()
        if pool.is_running():
            await pool.stop()
    except Exception:
        pass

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

    from api.routes.auth import router as auth_router
    from api.routes.workspaces import router as workspaces_router
    from api.routes.documents import router as documents_router
    from api.routes.search import router as search_router
    from api.routes.chat import router as chat_router
    from api.routes.repositories import router as repositories_router
    from api.routes.desktop import router as desktop_router
    from api.routes.knowledge_graph import router as knowledge_graph_router
    from api.routes.engine import router as engine_router

    app.include_router(auth_router, prefix=API_PREFIX)
    app.include_router(workspaces_router, prefix=API_PREFIX)
    app.include_router(documents_router, prefix=API_PREFIX)
    app.include_router(search_router, prefix=API_PREFIX)
    app.include_router(chat_router, prefix=API_PREFIX)
    app.include_router(repositories_router, prefix=f"{API_PREFIX}/repositories", tags=["Repositories"])
    app.include_router(desktop_router, prefix=API_PREFIX)
    app.include_router(knowledge_graph_router, prefix=API_PREFIX)
    app.include_router(engine_router, prefix=API_PREFIX)

    @app.get(f"{API_PREFIX}/health", tags=["Health"])
    async def health() -> dict[str, Any]:
        return {
            "status": "healthy",
            "mode": "real",
            "version": "0.1.0",
            "services": _service_status,
        }

    @app.get(f"{API_PREFIX}/stats", tags=["Health"])
    async def global_stats() -> dict[str, Any]:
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
            logger.warning("global_stats error: %s", exc)
            return {"workspaces": 0, "documents": 0, "chunks": 0, "conversations": 0, "repositories": 0, "mode": "real"}

    @app.get("/health", tags=["Health"])
    async def health_bare() -> dict[str, Any]:
        return {"status": "healthy", "mode": "real", "version": "0.1.0", "services": _service_status}

    @app.get("/", tags=["Root"])
    async def root() -> dict[str, Any]:
        return {"name": "NexusAI", "version": "0.1.0", "mode": "real", "docs": "/docs", "health": f"{API_PREFIX}/health"}

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
