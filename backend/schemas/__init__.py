"""
Pydantic schemas package for request/response validation.
"""
from schemas.user import (
    UserCreate,
    UserUpdate,
    UserResponse,
    UserLogin,
    TokenResponse,
    TokenRefresh,
    PasswordChange,
)
from schemas.workspace import (
    WorkspaceCreate,
    WorkspaceUpdate,
    WorkspaceResponse,
    WorkspaceListResponse,
    WorkspaceMemberAdd,
    WorkspaceMemberUpdate,
    WorkspaceMemberResponse,
)
from schemas.document import (
    DocumentUploadResponse,
    DocumentResponse,
    DocumentListResponse,
    DocumentStatusResponse,
)
from schemas.conversation import (
    ConversationCreate,
    ConversationUpdate,
    ConversationResponse,
    ConversationListResponse,
    MessageCreate,
    MessageResponse,
    ChatRequest,
    ChatResponse,
)
from schemas.common import (
    PaginatedResponse,
    ErrorResponse,
    SuccessResponse,
)

__all__ = [
    # User
    "UserCreate",
    "UserUpdate",
    "UserResponse",
    "UserLogin",
    "TokenResponse",
    "TokenRefresh",
    "PasswordChange",
    # Workspace
    "WorkspaceCreate",
    "WorkspaceUpdate",
    "WorkspaceResponse",
    "WorkspaceListResponse",
    "WorkspaceMemberAdd",
    "WorkspaceMemberUpdate",
    "WorkspaceMemberResponse",
    # Document
    "DocumentUploadResponse",
    "DocumentResponse",
    "DocumentListResponse",
    "DocumentStatusResponse",
    # Conversation
    "ConversationCreate",
    "ConversationUpdate",
    "ConversationResponse",
    "ConversationListResponse",
    "MessageCreate",
    "MessageResponse",
    "ChatRequest",
    "ChatResponse",
    # Common
    "PaginatedResponse",
    "ErrorResponse",
    "SuccessResponse",
]