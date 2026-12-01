"""
NexusAI Backend — development mode (mock data, no DB/Redis required).

Real infrastructure (PostgreSQL, pgvector, Redis, Ollama) will be wired
in the final phase. For now all routes serve in-memory mock data.
"""
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.routes.auth import router as auth_router
from api.routes.workspaces import router as workspaces_router
from api.routes.documents import router as documents_router
from api.routes.search import router as search_router
from api.routes.chat import router as chat_router

API_PREFIX = "/api/v1"

CORS_ORIGINS = [
    "http://localhost:5173",
    "http://localhost:3000",
]


def create_app() -> FastAPI:
    app = FastAPI(
        title="NexusAI",
        version="0.1.0",
        description="Personal Intelligence Operating System API — dev/mock mode",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=CORS_ORIGINS,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request, exc):
        return JSONResponse(
            status_code=422,
            content={"code": "VALIDATION_ERROR", "message": "Validation failed", "details": exc.errors()},
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_handler(request, exc):
        detail = exc.detail if isinstance(exc.detail, dict) else {"code": "HTTP_ERROR", "message": str(exc.detail)}
        return JSONResponse(status_code=exc.status_code, content=detail)

    app.include_router(auth_router,       prefix=API_PREFIX)
    app.include_router(workspaces_router, prefix=API_PREFIX)
    app.include_router(documents_router,  prefix=API_PREFIX)
    app.include_router(search_router,     prefix=API_PREFIX)
    app.include_router(chat_router,       prefix=API_PREFIX)

    @app.get(API_PREFIX + "/health", tags=["Health"])
    async def health():
        return {"status": "healthy", "mode": "development/mock", "version": "0.1.0"}

    @app.get("/", tags=["Root"])
    async def root():
        return {
            "name": "NexusAI",
            "version": "0.1.0",
            "mode": "development/mock — no DB or infrastructure required",
            "docs": "/docs",
            "health": f"{API_PREFIX}/health",
        }

    return app


app = create_app()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
