"""
FastAPI dependencies for authentication, database, and common operations.
"""
from typing import Optional, Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status, Cookie, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from core.config import settings
from core.database import get_db
from core.security import decode_token, get_token_subject, get_token_type
from core.exceptions import raise_unauthorized, raise_forbidden
from models.user import User
from models.workspace import Workspace, WorkspaceMember, WorkspaceRole


async def get_current_user(
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[Optional[str], Header()] = None,
    access_token: Annotated[Optional[str], Cookie()] = None,
) -> User:
    """
    Get current authenticated user from JWT token.
    Supports both Authorization header and HttpOnly cookie.
    """
    token = None
    
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    elif access_token:
        token = access_token
    
    if not token:
        raise_unauthorized("Authentication required")
    
    payload = decode_token(token)
    if not payload:
        raise_unauthorized("Invalid or expired token")
    
    if get_token_type(token) != "access":
        raise_unauthorized("Invalid token type")
    
    user_id = get_token_subject(token)
    if not user_id:
        raise_unauthorized("Invalid token payload")
    
    try:
        user_uuid = UUID(user_id)
    except ValueError:
        raise_unauthorized("Invalid user ID in token")
    
    result = await db.execute(select(User).where(User.id == user_uuid))
    user = result.scalar_one_or_none()
    
    if not user:
        raise_unauthorized("User not found")
    
    if not user.is_active:
        raise_forbidden("Account is deactivated")
    
    return user


async def get_optional_user(
    db: Annotated[AsyncSession, Depends(get_db)],
    authorization: Annotated[Optional[str], Header()] = None,
    access_token: Annotated[Optional[str], Cookie()] = None,
) -> Optional[User]:
    """Get current user if authenticated, otherwise None."""
    try:
        return await get_current_user(db, authorization, access_token)
    except HTTPException:
        return None


def require_role(*allowed_roles: str):
    """Dependency factory for role-based access control."""
    async def role_checker(
        current_user: Annotated[User, Depends(get_current_user)],
    ) -> User:
        if current_user.role.value not in allowed_roles:
            raise_forbidden(f"Requires one of roles: {', '.join(allowed_roles)}")
        return current_user
    return role_checker


async def get_workspace(
    workspace_id: UUID,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> Workspace:
    """Get workspace and verify user has access."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    
    result = await db.execute(
        select(Workspace)
        .options(selectinload(Workspace.members))
        .where(Workspace.id == workspace_id)
    )
    workspace = result.scalar_one_or_none()
    
    if not workspace:
        from core.exceptions import raise_not_found
        raise_not_found("Workspace", workspace_id)
    
    # Check if user is owner or member
    is_owner = workspace.owner_id == current_user.id
    is_member = any(m.user_id == current_user.id for m in workspace.members)
    
    if not (is_owner or is_member):
        raise_forbidden("Access denied to this workspace")
    
    return workspace


async def get_workspace_with_role(
    workspace_id: UUID,
    required_roles: list[WorkspaceRole],
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> tuple[Workspace, WorkspaceRole]:
    """Get workspace and verify user has required role."""
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    
    result = await db.execute(
        select(Workspace)
        .options(selectinload(Workspace.members))
        .where(Workspace.id == workspace_id)
    )
    workspace = result.scalar_one_or_none()
    
    if not workspace:
        from core.exceptions import raise_not_found
        raise_not_found("Workspace", workspace_id)
    
    # Check ownership
    if workspace.owner_id == current_user.id:
        return workspace, WorkspaceRole.OWNER
    
    # Check membership
    member = next((m for m in workspace.members if m.user_id == current_user.id), None)
    if not member:
        raise_forbidden("Access denied to this workspace")
    
    if member.role not in required_roles:
        raise_forbidden(f"Requires one of roles: {', '.join(r.value for r in required_roles)}")
    
    return workspace, member.role


async def get_pagination_params(
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """Get pagination parameters with validation."""
    if page < 1:
        page = 1
    if page_size < 1:
        page_size = 1
    if page_size > 100:
        page_size = 100
    
    return {"page": page, "page_size": page_size}


class PaginationParams:
    """Pagination parameters class for dependency injection."""
    def __init__(self, page: int = 1, page_size: int = 20):
        self.page = max(1, page)
        self.page_size = min(max(1, page_size), 100)
    
    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size
    
    @property
    def limit(self) -> int:
        return self.page_size


async def get_pagination(
    page: int = 1,
    page_size: int = 20,
) -> PaginationParams:
    """Get pagination parameters as object."""
    return PaginationParams(page, page_size)