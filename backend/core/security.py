"""
Security utilities for authentication and authorization.
Handles password hashing, JWT token creation/validation, and security headers.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any
from uuid import uuid4

from jose import jwt, JWTError
from pydantic import SecretStr

from core.config import settings

# Password hashing — direct bcrypt to avoid passlib/bcrypt version incompatibility
import bcrypt as _bcrypt_lib


def hash_password(password: str) -> str:
    """Hash a password using bcrypt."""
    return _bcrypt_lib.hashpw(
        password.encode("utf-8"), _bcrypt_lib.gensalt()
    ).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify a plain password against its hash."""
    try:
        return _bcrypt_lib.checkpw(
            plain_password.encode("utf-8"),
            hashed_password.encode("utf-8"),
        )
    except Exception:
        return False


def create_access_token(
    subject: str,
    expires_delta: Optional[timedelta] = None,
    additional_claims: Optional[Dict[str, Any]] = None,
) -> str:
    """
    Create a JWT access token.
    
    Args:
        subject: User ID or email
        expires_delta: Optional custom expiration
        additional_claims: Additional claims to include in token
    
    Returns:
        Encoded JWT token
    """
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    
    claims = {
        "sub": subject,
        "type": "access",
        "iat": now,
        "exp": expire,
        "jti": str(uuid4()),
    }
    
    if additional_claims:
        claims.update(additional_claims)
    
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def create_refresh_token(
    subject: str,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Create a JWT refresh token.
    
    Args:
        subject: User ID or email
        expires_delta: Optional custom expiration
    
    Returns:
        Encoded JWT refresh token
    """
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))
    
    claims = {
        "sub": subject,
        "type": "refresh",
        "iat": now,
        "exp": expire,
        "jti": str(uuid4()),
    }
    
    return jwt.encode(claims, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_token(token: str) -> Optional[Dict[str, Any]]:
    """
    Decode and validate a JWT token.
    
    Args:
        token: JWT token string
    
    Returns:
        Decoded payload if valid, None otherwise
    """
    try:
        payload = jwt.decode(
            token,
            settings.SECRET_KEY,
            algorithms=[settings.ALGORITHM],
        )
        return payload
    except JWTError:
        return None


def get_token_type(token: str) -> Optional[str]:
    """Extract token type from JWT payload."""
    payload = decode_token(token)
    return payload.get("type") if payload else None


def get_token_subject(token: str) -> Optional[str]:
    """Extract subject (user ID) from JWT payload."""
    payload = decode_token(token)
    return payload.get("sub") if payload else None


def is_token_expired(token: str) -> bool:
    """Check if token is expired without raising exception."""
    payload = decode_token(token)
    if not payload:
        return True
    
    exp = payload.get("exp")
    if not exp:
        return True
    
    return datetime.fromtimestamp(exp, tz=timezone.utc) < datetime.now(timezone.utc)


class TokenPair:
    """Container for access and refresh token pair."""
    
    def __init__(
        self,
        access_token: str,
        refresh_token: str,
        access_expires_in: int,
        refresh_expires_in: int,
    ):
        self.access_token = access_token
        self.refresh_token = refresh_token
        self.access_expires_in = access_expires_in
        self.refresh_expires_in = refresh_expires_in
        self.token_type = "bearer"
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "access_token": self.access_token,
            "refresh_token": self.refresh_token,
            "token_type": self.token_type,
            "access_expires_in": self.access_expires_in,
            "refresh_expires_in": self.refresh_expires_in,
        }


def create_token_pair(
    subject: str,
    access_expires_delta: Optional[timedelta] = None,
    refresh_expires_delta: Optional[timedelta] = None,
) -> TokenPair:
    """Create both access and refresh tokens."""
    access_token = create_access_token(subject, access_expires_delta)
    refresh_token = create_refresh_token(subject, refresh_expires_delta)
    
    access_expires = int((access_expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)).total_seconds())
    refresh_expires = int((refresh_expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)).total_seconds())
    
    return TokenPair(access_token, refresh_token, access_expires, refresh_expires)


def validate_password_strength(password: str) -> tuple[bool, list[str]]:
    """
    Validate password meets minimum requirements.
    
    Returns:
        Tuple of (is_valid, list_of_errors)
    """
    errors = []
    
    if len(password) < settings.PASSWORD_MIN_LENGTH:
        errors.append(f"Password must be at least {settings.PASSWORD_MIN_LENGTH} characters")
    
    if not any(c.isupper() for c in password):
        errors.append("Password must contain at least one uppercase letter")
    
    if not any(c.islower() for c in password):
        errors.append("Password must contain at least one lowercase letter")
    
    if not any(c.isdigit() for c in password):
        errors.append("Password must contain at least one number")
    
    if not any(c in "!@#$%^&*()_+-=[]{}|;:,.<>?" for c in password):
        errors.append("Password must contain at least one special character")
    
    return len(errors) == 0, errors