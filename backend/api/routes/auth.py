"""
Authentication API routes.
Handles registration, login, token refresh, and password management.
"""
from datetime import timedelta
from fastapi import APIRouter, Depends, Response, status, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from core.config import settings
from core.database import get_db
from core.security import (
    hash_password,
    verify_password,
    create_token_pair,
    validate_password_strength,
)
from core.exceptions import (
    raise_conflict,
    raise_unauthorized,
    raise_validation_error,
    to_http_exception,
    ValidationError,
)
from core.logging import auth_logger
from api.dependencies import get_current_user
from models.user import User
from schemas.user import (
    UserCreate,
    UserLogin,
    UserResponse,
    TokenResponse,
    TokenRefresh,
    PasswordChange,
    UserUpdate,
)

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(
    user_data: UserCreate,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """
    Register a new user.
    
    Creates a new user account and returns access/refresh token pair.
    Sets HttpOnly cookies for secure token storage.
    """
    # Validate password strength
    is_valid, errors = validate_password_strength(user_data.password)
    if not is_valid:
        raise_validation_error("Password does not meet requirements", {"errors": errors})
    
    # Check if user already exists
    existing = await db.execute(select(User).where(User.email == user_data.email))
    if existing.scalar_one_or_none():
        raise_conflict("Email already registered")
    
    # Create user
    password_hash = hash_password(user_data.password)
    user = User(
        email=user_data.email,
        password_hash=password_hash,
        full_name=user_data.full_name,
    )
    
    try:
        db.add(user)
        await db.commit()
        await db.refresh(user)
    except IntegrityError:
        await db.rollback()
        raise_conflict("Email already registered")
    
    auth_logger.info("user_registered", user_id=str(user.id), email=user.email)
    
    # Create token pair
    tokens = create_token_pair(str(user.id))
    
    # Set HttpOnly cookies
    _set_auth_cookies(response, tokens)
    
    return tokens


@router.post("/login", response_model=TokenResponse)
async def login(
    credentials: UserLogin,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """
    Authenticate user and return token pair.
    
    Verifies email/password and returns access/refresh tokens.
    Sets HttpOnly cookies for secure token storage.
    """
    # Find user by email
    result = await db.execute(select(User).where(User.email == credentials.email))
    user = result.scalar_one_or_none()
    
    if not user or not verify_password(credentials.password, user.password_hash):
        auth_logger.warning("login_failed", email=credentials.email, reason="invalid_credentials")
        raise_unauthorized("Invalid email or password")
    
    if not user.is_active:
        auth_logger.warning("login_failed", email=credentials.email, reason="account_inactive")
        raise_unauthorized("Account is deactivated")
    
    # Update last login
    from datetime import datetime, timezone
    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()
    
    auth_logger.info("user_logged_in", user_id=str(user.id), email=user.email)
    
    # Create token pair
    tokens = create_token_pair(str(user.id))
    
    # Set HttpOnly cookies
    _set_auth_cookies(response, tokens)
    
    return tokens


@router.post("/refresh", response_model=TokenResponse)
async def refresh_token(
    token_data: TokenRefresh,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    """
    Refresh access token using refresh token.
    
    Validates refresh token and issues new access/refresh token pair.
    Implements refresh token rotation for security.
    """
    from core.security import decode_token, get_token_subject, get_token_type
    
    # Validate refresh token
    payload = decode_token(token_data.refresh_token)
    if not payload:
        raise_unauthorized("Invalid or expired refresh token")
    
    if get_token_type(token_data.refresh_token) != "refresh":
        raise_unauthorized("Invalid token type")
    
    user_id = get_token_subject(token_data.refresh_token)
    if not user_id:
        raise_unauthorized("Invalid token payload")
    
    # Verify user exists and is active
    try:
        from uuid import UUID
        user_uuid = UUID(user_id)
    except ValueError:
        raise_unauthorized("Invalid user ID")
    
    result = await db.execute(select(User).where(User.id == user_uuid))
    user = result.scalar_one_or_none()
    
    if not user or not user.is_active:
        raise_unauthorized("User not found or inactive")
    
    # Create new token pair (rotation)
    tokens = create_token_pair(str(user.id))
    
    # Set new HttpOnly cookies
    _set_auth_cookies(response, tokens)
    
    auth_logger.info("token_refreshed", user_id=str(user.id))
    
    return tokens


@router.post("/logout", response_model=dict)
async def logout(response: Response):
    """
    Logout user by clearing authentication cookies.
    """
    _clear_auth_cookies(response)
    return {"message": "Logged out successfully"}


@router.get("/me", response_model=UserResponse)
async def get_current_user_profile(
    current_user: User = Depends(get_current_user),
):
    """
    Get current authenticated user's profile.
    """
    return current_user


@router.patch("/me", response_model=UserResponse)
async def update_profile(
    user_update: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Update current user's profile.
    """
    update_data = user_update.model_dump(exclude_unset=True)
    
    for field, value in update_data.items():
        setattr(current_user, field, value)
    
    await db.commit()
    await db.refresh(current_user)
    
    auth_logger.info("profile_updated", user_id=str(current_user.id), fields=list(update_data.keys()))
    
    return current_user


@router.post("/change-password", response_model=dict)
async def change_password(
    password_data: PasswordChange,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """
    Change user's password.
    
    Requires current password for verification.
    """
    # Verify current password
    if not verify_password(password_data.current_password, current_user.password_hash):
        raise_unauthorized("Current password is incorrect")
    
    # Validate new password strength
    is_valid, errors = validate_password_strength(password_data.new_password)
    if not is_valid:
        raise_validation_error("New password does not meet requirements", {"errors": errors})
    
    # Update password
    current_user.password_hash = hash_password(password_data.new_password)
    await db.commit()
    
    auth_logger.info("password_changed", user_id=str(current_user.id))
    
    return {"message": "Password changed successfully"}


def _set_auth_cookies(response: Response, tokens: TokenResponse) -> None:
    """Set HttpOnly authentication cookies."""
    cookie_options = {
        "httponly": True,
        "secure": settings.ENVIRONMENT == "production",
        "samesite": "lax",
        "path": "/",
    }
    
    response.set_cookie(
        key="access_token",
        value=tokens.access_token,
        max_age=tokens.access_expires_in,
        **cookie_options,
    )
    
    response.set_cookie(
        key="refresh_token",
        value=tokens.refresh_token,
        max_age=tokens.refresh_expires_in,
        **cookie_options,
    )


def _clear_auth_cookies(response: Response) -> None:
    """Clear authentication cookies."""
    cookie_options = {
        "httponly": True,
        "secure": settings.ENVIRONMENT == "production",
        "samesite": "lax",
        "path": "/",
    }
    
    response.delete_cookie(key="access_token", **cookie_options)
    response.delete_cookie(key="refresh_token", **cookie_options)