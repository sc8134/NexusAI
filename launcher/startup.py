"""
Windows startup registry manager.

Adds / removes NexusAI from the Windows startup programs list
so it launches automatically on login.
"""
import sys
import logging
from pathlib import Path

logger = logging.getLogger("nexusai.startup")

APP_NAME = "NexusAI"
STARTUP_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def get_exe_path() -> str:
    """Return the path to the current executable."""
    if getattr(sys, "frozen", False):
        return sys.executable  # PyInstaller bundle
    # During development point to app.py
    return f'"{sys.executable}" "{Path(__file__).parent.parent / "app.py"}"'


def enable_startup() -> bool:
    """Add NexusAI to Windows startup. Returns True on success."""
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, STARTUP_KEY,
            0, winreg.KEY_SET_VALUE
        )
        winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, get_exe_path())
        winreg.CloseKey(key)
        logger.info("Added NexusAI to Windows startup")
        return True
    except Exception as exc:
        logger.warning("Could not set startup registry: %s", exc)
        return False


def disable_startup() -> bool:
    """Remove NexusAI from Windows startup. Returns True on success."""
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, STARTUP_KEY,
            0, winreg.KEY_SET_VALUE
        )
        try:
            winreg.DeleteValue(key, APP_NAME)
        except FileNotFoundError:
            pass  # Already removed
        winreg.CloseKey(key)
        logger.info("Removed NexusAI from Windows startup")
        return True
    except Exception as exc:
        logger.warning("Could not remove startup registry: %s", exc)
        return False


def is_startup_enabled() -> bool:
    """Return True if NexusAI is registered for startup."""
    try:
        import winreg
        key = winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, STARTUP_KEY,
            0, winreg.KEY_READ
        )
        try:
            winreg.QueryValueEx(key, APP_NAME)
            winreg.CloseKey(key)
            return True
        except FileNotFoundError:
            winreg.CloseKey(key)
            return False
    except Exception:
        return False
