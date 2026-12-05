"""
Native window (WebView) for NexusAI Desktop Agent.

Uses pywebview for cross-platform native window with embedded web UI.
"""

import threading
import sys
import os
from pathlib import Path
from typing import Optional, Callable, Dict, Any
from dataclasses import dataclass

try:
    import webview
    WEBVIEW_AVAILABLE = True
except ImportError:
    WEBVIEW_AVAILABLE = False
    webview = None


@dataclass
class WindowConfig:
    """Window configuration."""
    title: str = "NexusAI"
    url: str = "http://127.0.0.1:8000"
    width: int = 1280
    height: int = 800
    min_width: int = 1024
    min_height: int = 768
    resizable: bool = True
    frameless: bool = False
    easy_drag: bool = True
    on_top: bool = False
    confirm_close: bool = True
    background_color: str = "#FFFFFF"
    transparent: bool = False


class NexusWindow:
    """Native window manager using pywebview."""
    
    def __init__(self, config: Optional[WindowConfig] = None):
        self.config = config or WindowConfig()
        self.window: Optional[webview.Window] = None
        self.running = False
        self._api: Optional[Dict[str, Any]] = None
        self._callbacks: Dict[str, Callable] = {}
        self._window_ready = threading.Event()
    
    def set_api(self, api: Dict[str, Callable]) -> None:
        """Set JavaScript API exposed to webview."""
        self._api = api
    
    def set_callback(self, name: str, callback: Callable) -> None:
        """Set window event callback."""
        self._callbacks[name] = callback
    
    def create_window(self) -> None:
        """Create the webview window."""
        if not WEBVIEW_AVAILABLE:
            raise RuntimeError("pywebview not available. Install with: pip install pywebview")
        
        # Prepare JS API
        js_api = None
        if self._api:
            class JSAPI:
                def __init__(self, methods):
                    self._methods = methods
                
                def __getattr__(self, name):
                    if name in self._methods:
                        return self._methods[name]
                    raise AttributeError(f"No such method: {name}")
            
            js_api = JSAPI(self._api)
        
        self.window = webview.create_window(
            title=self.config.title,
            url=self.config.url,
            width=self.config.width,
            height=self.config.height,
            min_size=(self.config.min_width, self.config.min_height),
            resizable=self.config.resizable,
            frameless=self.config.frameless,
            easy_drag=self.config.easy_drag,
            on_top=self.config.on_top,
            confirm_close=self.config.confirm_close,
            background_color=self.config.background_color,
            transparent=self.config.transparent,
            js_api=js_api,
        )
        
        # Set event handlers
        if self.window:
            self.window.events.closing += self._on_closing
            self.window.events.closed += self._on_closed
            self.window.events.loaded += self._on_loaded
            self.window.events.shown += self._on_shown
            self.window.events.hidden += self._on_hidden
    
    def _on_closing(self) -> bool:
        """Handle window closing (return False to cancel)."""
        if "closing" in self._callbacks:
            return self._callbacks["closing"]()
        return True
    
    def _on_closed(self) -> None:
        """Handle window closed."""
        self.running = False
        if "closed" in self._callbacks:
            self._callbacks["closed"]()
        self._window_ready.set()
    
    def _on_loaded(self) -> None:
        """Handle page loaded."""
        self._window_ready.set()
        if "loaded" in self._callbacks:
            self._callbacks["loaded"]()
    
    def _on_shown(self) -> None:
        """Handle window shown."""
        if "shown" in self._callbacks:
            self._callbacks["shown"]()
    
    def _on_hidden(self) -> None:
        """Handle window hidden."""
        if "hidden" in self._callbacks:
            self._callbacks["hidden"]()
    
    def run(self, debug: bool = False, http_server: bool = False) -> None:
        """Run the window event loop (blocking)."""
        if not self.window:
            self.create_window()
        
        self.running = True
        
        # Start webview
        webview.start(
            debug=debug,
            http_server=http_server,
            gui=None,  # Auto-detect
        )
        
        self.running = False
    
    def run_async(self, debug: bool = False, http_server: bool = False) -> None:
        """Run window in background thread."""
        if not self.window:
            self.create_window()
        
        thread = threading.Thread(
            target=lambda: webview.start(debug=debug, http_server=http_server),
            daemon=True,
        )
        thread.start()
    
    def show(self) -> None:
        """Show the window."""
        if self.window:
            self.window.show()
    
    def hide(self) -> None:
        """Hide the window."""
        if self.window:
            self.window.hide()
    
    def toggle(self) -> None:
        """Toggle window visibility."""
        if self.window:
            # pywebview doesn't have is_visible, so we track ourselves
            self.window.show()  # This will raise if already shown on some platforms
    
    def close(self) -> None:
        """Close the window."""
        if self.window:
            self.window.destroy()
    
    def minimize(self) -> None:
        """Minimize the window."""
        if self.window:
            self.window.minimize()
    
    def maximize(self) -> None:
        """Maximize the window."""
        if self.window:
            self.window.maximize()
    
    def restore(self) -> None:
        """Restore the window."""
        if self.window:
            self.window.restore()
    
    def set_title(self, title: str) -> None:
        """Set window title."""
        if self.window:
            self.window.title = title
    
    def set_size(self, width: int, height: int) -> None:
        """Set window size."""
        if self.window:
            self.window.resize(width, height)
    
    def set_position(self, x: int, y: int) -> None:
        """Set window position."""
        if self.window:
            self.window.move(x, y)
    
    def center(self) -> None:
        """Center window on screen."""
        if self.window:
            # Get screen size and center
            try:
                import screeninfo
                monitors = screeninfo.get_monitors()
                if monitors:
                    monitor = monitors[0]
                    x = (monitor.width - self.config.width) // 2
                    y = (monitor.height - self.config.height) // 2
                    self.window.move(x, y)
            except Exception:
                pass
    
    def load_url(self, url: str) -> None:
        """Load a new URL."""
        if self.window:
            self.window.load_url(url)
    
    def evaluate_js(self, script: str) -> Any:
        """Evaluate JavaScript in the window."""
        if self.window:
            return self.window.evaluate_js(script)
    
    def wait_until_ready(self, timeout: float = 30.0) -> bool:
        """Wait until window is loaded and ready."""
        return self._window_ready.wait(timeout)
    
    def get_window_info(self) -> Dict[str, Any]:
        """Get window information."""
        if not self.window:
            return {}
        
        return {
            "title": self.window.title,
            "url": getattr(self.window, "url", self.config.url),
            "width": self.window.width,
            "height": self.window.height,
            "x": self.window.x,
            "y": self.window.y,
            "visible": getattr(self.window, "visible", False),
        }


def create_window(
    title: str = "NexusAI",
    url: str = "http://127.0.0.1:8000",
    width: int = 1280,
    height: int = 800,
    **kwargs,
) -> Optional[NexusWindow]:
    """Factory function to create window (returns None if webview unavailable)."""
    if not WEBVIEW_AVAILABLE:
        print("pywebview not available. Install with: pip install pywebview")
        return None
    
    config = WindowConfig(
        title=title,
        url=url,
        width=width,
        height=height,
        **kwargs,
    )
    return NexusWindow(config)