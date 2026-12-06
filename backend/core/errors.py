"""
Shared error helpers for route handlers.

The key rule: in APP_MODE=real, infrastructure failures surface as 503.
In APP_MODE=mock, the mock store is always the source of truth and no
real infrastructure is attempted.

Usage in a route:
    if not is_mock_mode():
        try:
            ... real DB path ...
            return result
        except Exception as exc:
            raise real_mode_error(exc, "list_workspaces")
    # mock path below
"""
import logging
from fastapi import HTTPException

logger = logging.getLogger("nexusai.errors")


def real_mode_error(exc: Exception, operation: str) -> HTTPException:
    """
    Log the full error and return a 503 for the caller to raise.

    Never swallows: the exception type and message are always logged at ERROR
    level so operators can diagnose the problem.
    """
    logger.error(
        "real_mode_failure op=%s type=%s msg=%s",
        operation,
        type(exc).__name__,
        exc,
        exc_info=False,  # stack trace is noisy in structured logs; set True when debugging
    )
    return HTTPException(
        status_code=503,
        detail={
            "code": "SERVICE_UNAVAILABLE",
            "message": f"Infrastructure error during {operation}. Check server logs.",
        },
    )
