"""
Core module — lazy exports so imports never crash when DB is unavailable.
"""

try:
    from core.config import settings, get_settings, Settings
except Exception:
    settings = None  # type: ignore[assignment]
    get_settings = None  # type: ignore[assignment]
    Settings = None  # type: ignore[assignment]

try:
    from core.database import get_db, Base
except Exception:
    get_db = None  # type: ignore[assignment]
    Base = None  # type: ignore[assignment]

try:
    from core.mode import is_mock_mode
except Exception:
    def is_mock_mode() -> bool:  # type: ignore[misc]
        return True

__all__ = ["settings", "get_settings", "Settings", "get_db", "Base", "is_mock_mode"]
