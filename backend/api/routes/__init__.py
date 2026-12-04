from api.routes.auth import router as auth_router
from api.routes.workspaces import router as workspaces_router
from api.routes.documents import router as documents_router
from api.routes.search import router as search_router
from api.routes.chat import router as chat_router
from api.routes.repositories import router as repositories_router
from api.routes.desktop import router as desktop_router
from api.routes.knowledge_graph import router as knowledge_graph_router

__all__ = ["auth_router", "workspaces_router", "documents_router", "search_router", "chat_router", "repositories_router", "desktop_router", "knowledge_graph_router"]
