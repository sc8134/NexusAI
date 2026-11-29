"""
Core module for NexusAI backend.
Exports configuration, database, security, exceptions, and logging.
"""
from core.config import settings, get_settings
from core.database import (
    Base,
    engine,
    async_session_maker,
    get_db,
    get_db_context,
    init_db,
    close_db,
)
from core.security import (
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    decode_token,
    create_token_pair,
    validate_password_strength,
    TokenPair,
)
from core.exceptions import (
    NexusAIException,
    ValidationError,
    AuthenticationError,
    AuthorizationError,
    NotFoundError,
    ConflictError,
    RateLimitError,
    ExternalServiceError,
    FileProcessingError,
    to_http_exception,
    raise_not_found,
    raise_conflict,
    raise_unauthorized,
    raise_forbidden,
    raise_validation_error,
)
from core.logging import (
    get_logger,
    api_logger,
    auth_logger,
    db_logger,
    ai_logger,
    worker_logger,
    storage_logger,
)

__all__ = [
    # Config
    "settings",
    "get_settings",
    # Database
    "Base",
    "engine",
    "async_session_maker",
    "get_db",
    "get_db_context",
    "init_db",
    "close_db",
    # Security
    "hash_password",
    "verify_password",
    "create_access_token",
    "create_refresh_token",
    "decode_token",
    "create_token_pair",
    "validate_password_strength",
    "TokenPair",
    # Exceptions
    "NexusAIException",
    "ValidationError",
    "AuthenticationError",
    "AuthorizationError",
    "NotFoundError",
    "ConflictError",
    "RateLimitError",
    "ExternalServiceError",
    "FileProcessingError",
    "to_http_exception",
    "raise_not_found",
    "raise_conflict",
    "raise_unauthorized",
    "raise_forbidden",
    "raise_validation_error",
    # Logging
    "get_logger",
    "api_logger",
    "auth_logger",
    "db_logger",
    "ai_logger",
    "worker_logger",
    "storage_logger",
]