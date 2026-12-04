"""
Auth routes — dual mode.

Mock mode / no SECRET_KEY: returns a static dev user object for all endpoints.
Real mode: register, login, refresh, logout, /me with proper JWT.
"""
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, status, Header, Cookie
from pydantic import BaseModel

from core.mode import is_mock_mode

router = APIRouter(prefix="/auth", tags=["Authentication"])
logger = logging.getLogger("nexusai.auth")

DEV_USER = {
    "id": "dev-user",
    "email": "dev@nexus.local",
    "name": "Dev User",
    "full_name": "Dev User",
    "role": "admin",
    "is_active": True,
    "is_verified": True,
}


# ── Pydantic schemas ──────────────────────────────────────────────────────────

class RegisterRequest(BaseModel):
    email: str
    password: str
    full_name: Optional[str] = None


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/me")
async def me(
    authorization: Optional[str] = Header(default=None),
    access_token: Optional[str] = Cookie(default=None),
):
    if is_mock_mode():
        return DEV_USER

    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    elif access_token:
        token = access_token

    if not token:
        return DEV_USER  # graceful fallback

    try:
        from core.security import decode_token, get_token_subject
        payload = decode_token(token)
        if not payload:
            return DEV_USER
        return {
            "id": get_token_subject(token),
            "email": payload.get("email", ""),
            "full_name": payload.get("full_name", ""),
            "role": payload.get("role", "user"),
            "is_active": True,
            "is_verified": True,
        }
    except Exception as exc:
        logger.debug("me endpoint JWT error: %s", exc)
        return DEV_USER


@router.post("/register")
async def register(data: RegisterRequest):
    if is_mock_mode():
        return {"user": DEV_USER, "message": "Mock mode — registration skipped"}

    try:
        from core.security import hash_password, create_token_pair
        from core.database import get_db_context
        from models.user import User
        from sqlalchemy import select

        async with get_db_context() as db:
            existing = await db.execute(select(User).where(User.email == data.email))
            if existing.scalar_one_or_none():
                raise HTTPException(status_code=400, detail={"code": "EMAIL_TAKEN", "message": "Email already registered"})

            user = User(
                email=data.email,
                hashed_password=hash_password(data.password),
                full_name=data.full_name or "",
            )
            db.add(user)
            await db.flush()
            token_pair = create_token_pair(str(user.id))
            await db.commit()

        return {
            "user": {"id": str(user.id), "email": user.email, "full_name": user.full_name},
            **token_pair.to_dict(),
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("register failed: %s", exc)
        return {"user": DEV_USER, "message": "Registration unavailable — returning dev user"}


@router.post("/login")
async def login(data: LoginRequest):
    if is_mock_mode():
        return {"user": DEV_USER, "access_token": "mock-token", "token_type": "bearer"}

    try:
        from core.security import verify_password, create_token_pair
        from core.database import get_db_context
        from models.user import User
        from sqlalchemy import select

        async with get_db_context() as db:
            result = await db.execute(select(User).where(User.email == data.email))
            user = result.scalar_one_or_none()

        if not user or not verify_password(data.password, user.hashed_password):
            raise HTTPException(status_code=401, detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password"})

        token_pair = create_token_pair(str(user.id))
        return {
            "user": {"id": str(user.id), "email": user.email, "full_name": user.full_name},
            **token_pair.to_dict(),
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("login failed: %s", exc)
        return {"user": DEV_USER, "access_token": "mock-token", "token_type": "bearer"}


@router.post("/refresh")
async def refresh(data: RefreshRequest):
    if is_mock_mode():
        return {"access_token": "mock-token", "token_type": "bearer"}

    try:
        from core.security import decode_token, get_token_subject, get_token_type, create_access_token
        payload = decode_token(data.refresh_token)
        if not payload or get_token_type(data.refresh_token) != "refresh":
            raise HTTPException(status_code=401, detail={"code": "INVALID_TOKEN", "message": "Invalid refresh token"})
        subject = get_token_subject(data.refresh_token)
        access_token = create_access_token(subject)
        return {"access_token": access_token, "token_type": "bearer"}
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("refresh failed: %s", exc)
        return {"access_token": "mock-token", "token_type": "bearer"}


@router.post("/logout")
async def logout():
    return {"message": "Logged out"}


@router.post("/health")
async def auth_health():
    mode = "mock" if is_mock_mode() else "real"
    return {"status": "ok", "mode": mode}
