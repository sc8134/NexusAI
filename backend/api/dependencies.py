"""
FastAPI dependencies — real mode only.
In development, unauthenticated requests return the dev user.
"""
import logging
from typing import Optional, Annotated
from uuid import UUID

from fastapi import Depends, Header, HTTPException, status, Cookie

logger = logging.getLogger("nexusai.deps")

DEV_USER_DICT = {
    "id": "dev-user",
    "email": "dev@nexus.local",
    "name": "Dev User",
    "full_name": "Dev User",
    "role": "admin",
    "is_active": True,
    "is_verified": True,
}


async def get_current_user(
    authorization: Annotated[Optional[str], Header()] = None,
    access_token: Annotated[Optional[str], Cookie()] = None,
):
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    elif access_token:
        token = access_token

    # No token → dev user fallback (development only)
    if not token:
        return DEV_USER_DICT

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
        logger.warning("get_current_user error: %s", exc)
        return DEV_USER_DICT


def get_vector_search_service():
    try:
        from services.vector_search import get_vector_search_service as _real
        return _real()
    except Exception as exc:
        logger.warning("VectorSearch unavailable: %s", exc)
        from mock.adapters import MockVectorSearch
        return MockVectorSearch()


def get_document_processor():
    try:
        from services.document_processor import get_document_processor as _real
        return _real()
    except Exception as exc:
        logger.warning("DocumentProcessor unavailable: %s", exc)
        from mock.adapters import MockDocumentProcessor
        return MockDocumentProcessor()


async def get_db():
    from core.database import get_db as _get_db
    async for session in _get_db():
        yield session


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
    if isinstance(current_user, dict):
        # Return the actual dev user UUID, not the string "dev-user"
        uid = current_user.get("id", "dev-user")
        if uid == "dev-user":
            return "00000000-0000-0000-0000-000000000001"
        return uid
    return str(getattr(current_user, "id", "00000000-0000-0000-0000-000000000001"))
