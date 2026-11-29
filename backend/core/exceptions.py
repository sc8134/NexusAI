"""
Custom exceptions for NexusAI application.
Provides consistent error handling and HTTP status codes.
"""
from typing import Any, Dict, Optional
from fastapi import HTTPException, status


class NexusAIException(Exception):
    """Base exception for all NexusAI errors."""
    
    def __init__(
        self,
        message: str,
        code: str = "INTERNAL_ERROR",
        details: Optional[Dict[str, Any]] = None,
    ):
        self.message = message
        self.code = code
        self.details = details or {}
        super().__init__(message)


class ValidationError(NexusAIException):
    """Raised when input validation fails."""
    
    def __init__(
        self,
        message: str = "Validation failed",
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message, "VALIDATION_ERROR", details)


class AuthenticationError(NexusAIException):
    """Raised when authentication fails."""
    
    def __init__(
        self,
        message: str = "Authentication failed",
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message, "AUTHENTICATION_ERROR", details)


class AuthorizationError(NexusAIException):
    """Raised when authorization fails (insufficient permissions)."""
    
    def __init__(
        self,
        message: str = "Insufficient permissions",
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message, "AUTHORIZATION_ERROR", details)


class NotFoundError(NexusAIException):
    """Raised when a resource is not found."""
    
    def __init__(
        self,
        resource: str,
        identifier: Any,
        details: Optional[Dict[str, Any]] = None,
    ):
        message = f"{resource} not found: {identifier}"
        super().__init__(message, "NOT_FOUND", {"resource": resource, "identifier": identifier, **(details or {})})


class ConflictError(NexusAIException):
    """Raised when a resource conflict occurs (e.g., duplicate)."""
    
    def __init__(
        self,
        message: str = "Resource conflict",
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message, "CONFLICT", details)


class RateLimitError(NexusAIException):
    """Raised when rate limit is exceeded."""
    
    def __init__(
        self,
        message: str = "Rate limit exceeded",
        retry_after: int = 60,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message, "RATE_LIMIT_EXCEEDED", {"retry_after": retry_after, **(details or {})})


class ExternalServiceError(NexusAIException):
    """Raised when an external service (AI provider, storage, etc.) fails."""
    
    def __init__(
        self,
        service: str,
        message: str,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(f"{service}: {message}", "EXTERNAL_SERVICE_ERROR", {"service": service, **(details or {})})


class FileProcessingError(NexusAIException):
    """Raised when file processing fails."""
    
    def __init__(
        self,
        message: str = "File processing failed",
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(message, "FILE_PROCESSING_ERROR", details)


# HTTP Exception mappings for FastAPI
def to_http_exception(exc: NexusAIException) -> HTTPException:
    """Convert NexusAI exception to FastAPI HTTPException."""
    status_code_map = {
        "VALIDATION_ERROR": status.HTTP_422_UNPROCESSABLE_ENTITY,
        "AUTHENTICATION_ERROR": status.HTTP_401_UNAUTHORIZED,
        "AUTHORIZATION_ERROR": status.HTTP_403_FORBIDDEN,
        "NOT_FOUND": status.HTTP_404_NOT_FOUND,
        "CONFLICT": status.HTTP_409_CONFLICT,
        "RATE_LIMIT_EXCEEDED": status.HTTP_429_TOO_MANY_REQUESTS,
        "EXTERNAL_SERVICE_ERROR": status.HTTP_502_BAD_GATEWAY,
        "FILE_PROCESSING_ERROR": status.HTTP_500_INTERNAL_SERVER_ERROR,
        "INTERNAL_ERROR": status.HTTP_500_INTERNAL_SERVER_ERROR,
    }
    
    return HTTPException(
        status_code=status_code_map.get(exc.code, status.HTTP_500_INTERNAL_SERVER_ERROR),
        detail={
            "code": exc.code,
            "message": exc.message,
            "details": exc.details,
        },
    )


# Convenience functions for raising HTTP exceptions directly
def raise_not_found(resource: str, identifier: Any) -> None:
    """Raise 404 HTTP exception."""
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail={
            "code": "NOT_FOUND",
            "message": f"{resource} not found: {identifier}",
            "details": {"resource": resource, "identifier": str(identifier)},
        },
    )


def raise_conflict(message: str, details: Optional[Dict[str, Any]] = None) -> None:
    """Raise 409 HTTP exception."""
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail={
            "code": "CONFLICT",
            "message": message,
            "details": details or {},
        },
    )


def raise_unauthorized(message: str = "Authentication required") -> None:
    """Raise 401 HTTP exception."""
    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail={
            "code": "AUTHENTICATION_ERROR",
            "message": message,
            "details": {},
        },
        headers={"WWW-Authenticate": "Bearer"},
    )


def raise_forbidden(message: str = "Insufficient permissions") -> None:
    """Raise 403 HTTP exception."""
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail={
            "code": "AUTHORIZATION_ERROR",
            "message": message,
            "details": {},
        },
    )


def raise_validation_error(message: str, details: Optional[Dict[str, Any]] = None) -> None:
    """Raise 422 HTTP exception."""
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail={
            "code": "VALIDATION_ERROR",
            "message": message,
            "details": details or {},
        },
    )