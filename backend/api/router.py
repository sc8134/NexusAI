"""
Main API router combining all route modules.
"""
from fastapi import APIRouter

from api.routes import auth_router, workspaces_router, documents_router, search_router, chat_router, repositories_router, desktop_router

api_router = APIRouter()

# Include all route modules
api_router.include_router(auth_router, prefix="/auth", tags=["Authentication"])
api_router.include_router(workspaces_router, prefix="/workspaces", tags=["Workspaces"])
api_router.include_router(documents_router, prefix="/documents", tags=["Documents"])
api_router.include_router(search_router, prefix="/search", tags=["Search"])
api_router.include_router(chat_router, prefix="/chat", tags=["Chat"])
api_router.include_router(repositories_router, prefix="/repositories", tags=["Repositories"])
api_router.include_router(desktop_router, prefix="/desktop", tags=["Desktop"])


@api_router.get("/health", tags=["Health"])
async def health_check():
    """Health check endpoint."""
    from core.config import settings
    return {
        "status": "healthy",
        "version": settings.APP_VERSION,
        "environment": settings.ENVIRONMENT,
    }