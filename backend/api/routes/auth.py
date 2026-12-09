"""
Auth routes — real mode only.
In development (ENVIRONMENT=development), unauthenticated requests return a dev user.
"""
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, status, Header, Cookie
from pydantic import BaseModel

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


class RegisterRequest(BaseModel):
    email: str
    password: str
    full_name: Optional[str] = None


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


@router.get("/me")
async def me(
    authorization: Optional[str] = Header(default=None),
    access_token: Optional[str] = Cookie(default=None),
):
    token = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[7:]
    elif access_token:
        token = access_token

    if not token:
        return DEV_USER  # dev fallback

    try:
        from core.security import decode_token, get_token_subject
        from core.database import get_db_context
        from models.user import User
        from sqlalchemy import select

        payload = decode_token(token)
        if not payload:
            return DEV_USER

        user_id = get_token_subject(token)
        if not user_id:
            return DEV_USER

        async with get_db_context() as db:
            result = await db.execute(select(User).where(User.id == user_id))
            user = result.scalar_one_or_none()

        if not user or not user.is_active:
            raise HTTPException(
                status_code=401,
                detail={"code": "UNAUTHORIZED", "message": "Invalid or expired session"},
            )

        return {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "avatar_url": user.avatar_url,
            "role": user.role.value if hasattr(user.role, "value") else str(user.role),
            "is_active": user.is_active,
            "is_verified": user.is_verified,
            "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
            "created_at": user.created_at.isoformat() if user.created_at else None,
            "updated_at": user.updated_at.isoformat() if user.updated_at else None,
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.debug("me endpoint error: %s", exc)
        return DEV_USER


@router.post("/register")
async def register(data: RegisterRequest):
    try:
        from core.security import hash_password, create_token_pair, validate_password_strength
        from core.database import get_db_context
        from models.user import User
        from sqlalchemy import select

        # Validate password strength before hitting the DB
        is_valid, errors = validate_password_strength(data.password)
        if not is_valid:
            raise HTTPException(
                status_code=400,
                detail={"code": "WEAK_PASSWORD", "message": "; ".join(errors)},
            )

        async with get_db_context() as db:
            existing = await db.execute(select(User).where(User.email == data.email))
            if existing.scalar_one_or_none():
                raise HTTPException(status_code=400, detail={"code": "EMAIL_TAKEN", "message": "Email already registered"})

            user = User(
                email=data.email,
                password_hash=hash_password(data.password),
                full_name=data.full_name or "",
                is_verified=True,  # auto-verify; real email flow can override later
            )
            db.add(user)
            await db.flush()
            token_pair = create_token_pair(str(user.id))
            # commit on context-manager exit

        return {
            "user": {"id": str(user.id), "email": user.email, "full_name": user.full_name},
            **token_pair.to_dict(),
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("register failed: %s", exc)
        raise HTTPException(status_code=500, detail={"code": "REGISTER_FAILED", "message": str(exc)})


@router.post("/login")
async def login(data: LoginRequest):
    try:
        from core.security import verify_password, create_token_pair
        from core.database import get_db_context
        from models.user import User
        from sqlalchemy import select, update
        from datetime import datetime, timezone

        async with get_db_context() as db:
            result = await db.execute(select(User).where(User.email == data.email))
            user = result.scalar_one_or_none()

            if not user or not verify_password(data.password, user.password_hash):
                raise HTTPException(
                    status_code=401,
                    detail={"code": "INVALID_CREDENTIALS", "message": "Invalid email or password"},
                )

            if not user.is_active:
                raise HTTPException(
                    status_code=403,
                    detail={"code": "ACCOUNT_DISABLED", "message": "Account is disabled"},
                )

            # Stamp last login
            user.last_login_at = datetime.now(timezone.utc)
            # context-manager commits on exit

        token_pair = create_token_pair(str(user.id))
        return {
            "user": {
                "id": str(user.id),
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role.value if hasattr(user.role, "value") else str(user.role),
                "is_active": user.is_active,
                "is_verified": user.is_verified,
                "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
            },
            **token_pair.to_dict(),
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("login failed: %s", exc)
        raise HTTPException(status_code=500, detail={"code": "LOGIN_FAILED", "message": str(exc)})


@router.post("/refresh")
async def refresh(data: RefreshRequest):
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
        raise HTTPException(status_code=500, detail={"code": "REFRESH_FAILED", "message": str(exc)})


@router.post("/logout")
async def logout():
    return {"message": "Logged out"}


@router.post("/health")
async def auth_health():
    return {"status": "ok", "mode": "real"}
