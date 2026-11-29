"""
API routes package.
"""
from api.routes.auth import router as auth_router
from api.routes.workspaces import router as workspaces_router
from api.routes.documents import router as documents_router

__all__ = [
    "auth_router",
    "workspaces_router",
    "documents_router",
]