"""
Application mode detection.

APP_MODE=mock (default) — no infrastructure needed.
APP_MODE=real           — PostgreSQL + pgvector + Redis + Ollama.
"""
from functools import lru_cache

try:
    from core.config import settings
except Exception:
    settings = None


@lru_cache
def is_mock_mode() -> bool:
    """Return True when the app is running in mock/dev mode."""
    if settings is None:
        return True
    mode = getattr(settings, "APP_MODE", "mock")
    use_mock = getattr(settings, "USE_MOCK", True)
    return str(mode).lower() == "mock" or bool(use_mock)
