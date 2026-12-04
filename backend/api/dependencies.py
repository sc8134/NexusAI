"""
FastAPI dependencies for authentication, database, and common operations.

Factory functions return mock adapters when APP_MODE=mock and real
services when APP_MODE=real, with graceful fallback to mock on error.
"""
import logging
from typing import Optional, Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status, Cookie

from core.mode import is_mock_mode

logger = logging.getLogger("nexusai.deps")

# ---------------------------------------------------------------------------
# Dev user constant (mock mode)
# ---------------------------------------------------------------------------

DEV_USER_DICT = {
    "id": "dev-user",
    "email": "dev@nexus.local",
    "name": "Dev User",
    "full_name": "Dev User",
    "role": "admin",
    "is_active": True,
    "is_verified": True,
}


# ---------------------------------------------------------------------------
# get_current_user
# ---------------------------------------------------------------------------

async def get_current_user(
    authorization: Annotated[Optional[str], Header()] = None,
    access_token: Annotated[Optional[str], Cookie()] = None,
):
    """
    Return the authenticated user dict.

    Mock mode: always returns DEV_USER_DICT.
    Real mode: validates JWT and loads user from DB; falls back to 401 on failure.
    """
    if is_mock_mode():
        return DEV_USER_DICT

    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    elif access_token:
        token = access_token

    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")

    try:
        from core.security import decode_token, get_token_subject, get_token_type
        from core.database import get_db_context
        from sqlalchemy import select
        from models.user import User

        payload = decode_token(token)
        if not payload or get_token_type(token) != "access":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired token")

        user_id = get_token_subject(token)
        if not user_id:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token payload")

        async with get_db_context() as db:
            result = await db.execute(select(User).where(User.id == UUID(user_id)))
            user = result.scalar_one_or_none()

        if not user:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
        if not user.is_active:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is deactivated")

        return user
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("get_current_user real-mode error: %s", exc)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication failed")


# ---------------------------------------------------------------------------
# get_vector_search_service
# ---------------------------------------------------------------------------

def get_vector_search_service():
    """Return MockVectorSearch in mock mode, real VectorSearch in real mode."""
    if is_mock_mode():
        from mock.adapters import MockVectorSearch
        return MockVectorSearch()
    try:
        from services.vector_search import get_vector_search_service as _real
        return _real()
    except Exception as exc:
        logger.warning("VectorSearch unavailable, falling back to mock: %s", exc)
        from mock.adapters import MockVectorSearch
        return MockVectorSearch()


# ---------------------------------------------------------------------------
# get_document_processor
# ---------------------------------------------------------------------------

def get_document_processor():
    """Return MockDocumentProcessor in mock mode, real DocumentProcessor in real mode."""
    if is_mock_mode():
        from mock.adapters import MockDocumentProcessor
        return MockDocumentProcessor()
    try:
        from services.document_processor import get_document_processor as _real
        return _real()
    except Exception as exc:
        logger.warning("DocumentProcessor unavailable, falling back to mock: %s", exc)
        from mock.adapters import MockDocumentProcessor
        return MockDocumentProcessor()


# ---------------------------------------------------------------------------
# Database session dependency (only used in real mode)
# ---------------------------------------------------------------------------

async def get_db():
    """Yield a DB session in real mode; yield None in mock mode."""
    if is_mock_mode():
        yield None
        return
    from core.database import get_db as _get_db
    async for session in _get_db():
        yield session


# ---------------------------------------------------------------------------
# Pagination helpers
# ---------------------------------------------------------------------------

class PaginationParams:
    def __init__(self, page: int = 1, page_size: int = 20):
        self.page = max(1, page)
        self.page_size = min(max(1, page_size), 100)

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size

    @property
    def limit(self) -> int:
        return self.page_size


async def get_pagination(page: int = 1, page_size: int = 20) -> PaginationParams:
    return PaginationParams(page, page_size)


async def get_current_user_id(
    current_user=Depends(get_current_user),
) -> str:
    """Get the current user's ID as a string."""
    if isinstance(current_user, dict):
        return current_user.get("id", "dev-user")
    return str(getattr(current_user, "id", "dev-user"))
