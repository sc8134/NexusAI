"""
System tray icon for NexusAI.

Shows a tray icon with a right-click menu:
  Open NexusAI   → opens browser to the UI
  ─────────────
  Status         → shows backend + Ollama status
  Restart        → restarts backend and Ollama
  ─────────────
  Start on login → toggle Windows startup
  ─────────────
  Quit           → clean shutdown

Requires: pip install pystray pillow
"""
import logging
import threading
import webbrowser
from pathlib import Path
from typing import Callable

logger = logging.getLogger("nexusai.tray")


def _make_icon():
    """Create a simple tray icon image (blue circle with 'N')."""
    try:
        from PIL import Image, ImageDraw, ImageFont
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        draw.ellipse([4, 4, 60, 60], fill=(59, 130, 246))  # blue
        draw.text((18, 14), "N", fill="white")
        return img
    except ImportError:
        # Fallback: tiny solid blue square
        try:
            from PIL import Image
            img = Image.new("RGB", (16, 16), (59, 130, 246))
            return img
        except ImportError:
            return None


def _load_icon_file() -> "Image.Image | None":
    """Try to load icon from assets/brand/ folder."""
    try:
        from PIL import Image
        candidates = [
            Path(__file__).parent.parent / "assets" / "brand" / "icon.png",
            Path(__file__).parent.parent / "assets" / "brand" / "icon.ico",
        ]
        for p in candidates:
            if p.exists():
                return Image.open(p)
    except Exception:
        pass
    return None


class TrayApp:
    def __init__(
        self,
        on_quit: Callable,
        on_restart: Callable,
        get_status: Callable[[], str],
        frontend_url: str = "http://localhost:8000",
    ):
        self._on_quit = on_quit
        self._on_restart = on_restart
        self._get_status = get_status
        self._frontend_url = frontend_url
        self._icon = None

    def _open_ui(self, icon=None, item=None):
        webbrowser.open(self._frontend_url)

    def _show_status(self, icon=None, item=None):
        status = self._get_status()
        logger.info("Status: %s", status)
        # On Windows we can show a balloon notification
        try:
            if self._icon:
                self._icon.notify(status, "NexusAI Status")
        except Exception:
            pass

    def _restart(self, icon=None, item=None):
        logger.info("Restart requested from tray")
        threading.Thread(target=self._on_restart, daemon=True).start()

    def _toggle_startup(self, icon=None, item=None):
        from launcher.startup import enable_startup, disable_startup, is_startup_enabled
        if is_startup_enabled():
            disable_startup()
        else:
            enable_startup()

    def _quit(self, icon=None, item=None):
        logger.info("Quit requested from tray")
        if self._icon:
            self._icon.stop()
        self._on_quit()

    def run(self):
        """Start the tray icon (blocks until quit)."""
        try:
            import pystray
            from pystray import MenuItem as Item, Menu
        except ImportError:
            logger.warning("pystray not installed — tray icon unavailable. Install with: pip install pystray pillow")
            # Without tray, just keep the app alive
            import time
            while True:
                time.sleep(1)
            return

        from launcher.startup import is_startup_enabled

        icon_image = _load_icon_file() or _make_icon()

        menu = Menu(
            Item("Open NexusAI", self._open_ui, default=True),
            Menu.SEPARATOR,
            Item("Status", self._show_status),
            Item("Restart", self._restart),
            Menu.SEPARATOR,
            Item(
                "Start on login",
                self._toggle_startup,
                checked=lambda item: is_startup_enabled(),
            ),
            Menu.SEPARATOR,
            Item("Quit", self._quit),
        )

        self._icon = pystray.Icon("NexusAI", icon_image, "NexusAI", menu)
        logger.info("Tray icon started")
        self._icon.run()
