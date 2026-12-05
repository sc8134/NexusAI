"""
System tray integration for NexusAI Desktop Agent.

Uses pystray for cross-platform system tray icon with menu.
"""

import threading
import sys
from pathlib import Path
from typing import Callable, Optional, List, Dict, Any
from dataclasses import dataclass

try:
    import pystray
    from PIL import Image, ImageDraw
    PYSTRAY_AVAILABLE = True
except ImportError:
    PYSTRAY_AVAILABLE = False
    pystray = None
    Image = None


@dataclass
class TrayMenuItem:
    """Menu item configuration."""
    text: str
    action: Callable[[], None]
    enabled: bool = True
    checked: bool = False
    icon: Optional[str] = None  # Icon name or path


class SystemTray:
    """System tray manager."""
    
    def __init__(
        self,
        name: str = "NexusAI",
        icon_path: Optional[str] = None,
        on_show: Optional[Callable] = None,
        on_hide: Optional[Callable] = None,
        on_quit: Optional[Callable] = None,
        on_pause: Optional[Callable] = None,
        on_resume: Optional[Callable] = None,
        on_settings: Optional[Callable] = None,
        get_status: Optional[Callable[[], Dict[str, Any]]] = None,
    ):
        self.name = name
        self.icon_path = icon_path
        self.on_show = on_show
        self.on_hide = on_hide
        self.on_quit = on_quit
        self.on_pause = on_pause
        self.on_resume = on_resume
        self.on_settings = on_settings
        self.get_status = get_status or (lambda: {})
        
        self.icon: Optional[pystray.Icon] = None
        self.running = False
        self.paused = False
        self._menu_items: List[TrayMenuItem] = []
        self._status_thread: Optional[threading.Thread] = None
        self._stop_status = threading.Event()
    
    def create_icon_image(self, color: str = "#6366f1") -> "Image.Image":
        """Create a default icon image programmatically."""
        if not PYSTRAY_AVAILABLE:
            return None
        
        img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(img)
        
        # Draw a simple "N" logo
        # Background circle
        draw.ellipse([8, 8, 56, 56], fill=color)
        # N shape
        draw.rectangle([20, 16, 24, 48], fill="white")
        draw.rectangle([24, 16, 44, 20], fill="white")
        draw.polygon([(44, 16), (40, 16), (24, 48), (28, 48)], fill="white")
        draw.rectangle([40, 16, 44, 48], fill="white")
        
        return img
    
    def build_menu(self) -> "pystray.Menu":
        """Build the tray menu."""
        if not PYSTRAY_AVAILABLE:
            return None
        
        status = self.get_status()
        
        items = []
        
        # Show/Hide window
        if self.on_show:
            items.append(pystray.MenuItem(
                "Show Window",
                lambda: self.on_show(),
                default=True,
            ))
        
        items.append(pystray.Menu.SEPARATOR)
        
        # Status display
        mode = status.get("mode", "unknown")
        items.append(pystray.MenuItem(
            f"Mode: {mode.capitalize()}",
            lambda: None,
            enabled=False,
        ))
        
        # Active job count
        active_jobs = status.get("active_jobs", 0)
        items.append(pystray.MenuItem(
            f"Active Jobs: {active_jobs}",
            lambda: None,
            enabled=False,
        ))
        
        # Sync status
        sync_status = status.get("sync_status", "idle")
        items.append(pystray.MenuItem(
            f"Sync: {sync_status.capitalize()}",
            lambda: None,
            enabled=False,
        ))
        
        items.append(pystray.Menu.SEPARATOR)
        
        # Pause/Resume
        if self.on_pause and self.on_resume:
            if self.paused:
                items.append(pystray.MenuItem(
                    "Resume Sync",
                    lambda: self.on_resume(),
                ))
            else:
                items.append(pystray.MenuItem(
                    "Pause Sync",
                    lambda: self.on_pause(),
                ))
        
        items.append(pystray.Menu.SEPARATOR)
        
        # Settings
        if self.on_settings:
            items.append(pystray.MenuItem(
                "Settings",
                lambda: self.on_settings(),
            ))
        
        # Quit
        if self.on_quit:
            items.append(pystray.MenuItem(
                "Quit NexusAI",
                lambda: self.on_quit(),
            ))
        
        return pystray.Menu(*items)
    
    def run(self) -> None:
        """Run the tray icon (blocking)."""
        if not PYSTRAY_AVAILABLE:
            print("pystray not available, tray disabled")
            return
        
        if self.icon_path and Path(self.icon_path).exists():
            image = Image.open(self.icon_path)
        else:
            image = self.create_icon_image()
        
        self.icon = pystray.Icon(
            self.name,
            image,
            self.name,
            self.build_menu(),
        )
        
        self.running = True
        
        # Start status update thread
        self._stop_status.clear()
        self._status_thread = threading.Thread(target=self._update_status_loop, daemon=True)
        self._status_thread.start()
        
        # Run tray (blocks)
        self.icon.run()
        
        self.running = False
        self._stop_status.set()
    
    def run_detached(self) -> None:
        """Run tray in background thread."""
        thread = threading.Thread(target=self.run, daemon=True)
        thread.start()
    
    def _update_status_loop(self) -> None:
        """Periodically update tray menu with current status."""
        while not self._stop_status.is_set():
            if self.icon and self.running:
                try:
                    self.icon.menu = self.build_menu()
                    self.icon.update_menu()
                except Exception:
                    pass
            time.sleep(5)
    
    def update_status(self, **kwargs) -> None:
        """Update status (will reflect on next menu rebuild)."""
        # Status is fetched via get_status callback
        pass
    
    def set_paused(self, paused: bool) -> None:
        """Update pause state."""
        self.paused = paused
        if self.icon:
            try:
                self.icon.menu = self.build_menu()
                self.icon.update_menu()
            except Exception:
                pass
    
    def show_notification(self, title: str, message: str) -> None:
        """Show tray notification."""
        if self.icon:
            try:
                self.icon.notify(message, title)
            except Exception:
                pass
    
    def stop(self) -> None:
        """Stop the tray."""
        self._stop_status.set()
        if self.icon:
            self.icon.stop()
        self.running = False


def create_tray_icon(
    name: str = "NexusAI",
    icon_path: Optional[str] = None,
    **callbacks,
) -> Optional[SystemTray]:
    """Factory function to create tray (returns None if pystray unavailable)."""
    if not PYSTRAY_AVAILABLE:
        return None
    return SystemTray(name=name, icon_path=icon_path, **callbacks)


# Windows-specific: global hotkey support
if sys.platform == "win32":
    try:
        import win32api
        import win32con
        import win32gui
        WIN32_AVAILABLE = True
    except ImportError:
        WIN32_AVAILABLE = False
    
    class GlobalHotkey:
        """Register global hotkey on Windows."""
        
        def __init__(self, hotkey: str, callback: Callable):
            self.hotkey = hotkey.lower()
            self.callback = callback
            self.hwnd = None
            self.hotkey_id = 1
            self._parse_hotkey()
            self._register()
        
        def _parse_hotkey(self) -> None:
            """Parse hotkey string like 'ctrl+alt+s'."""
            self.modifiers = 0
            self.vk = 0
            
            parts = self.hotkey.split("+")
            key = parts[-1].upper()
            
            for part in parts[:-1]:
                if part in ("ctrl", "control"):
                    self.modifiers |= win32con.MOD_CONTROL
                elif part in ("alt",):
                    self.modifiers |= win32con.MOD_ALT
                elif part in ("shift",):
                    self.modifiers |= win32con.MOD_SHIFT
                elif part in ("win", "windows"):
                    self.modifiers |= win32con.MOD_WIN
            
            # Virtual key code
            if len(key) == 1 and key.isalpha():
                self.vk = ord(key)
            elif key.startswith("F") and key[1:].isdigit():
                self.vk = getattr(win32con, f"VK_{key}", 0)
        
        def _register(self) -> None:
            """Register the hotkey."""
            if not WIN32_AVAILABLE:
                return
            
            # Create a hidden window to receive messages
            wc = win32gui.WNDCLASS()
            wc.lpfnWndProc = self._wnd_proc
            wc.lpszClassName = "NexusAIHotkeyWindow"
            win32gui.RegisterClass(wc)
            
            self.hwnd = win32gui.CreateWindow(
                wc.lpszClassName,
                "NexusAI Hotkey Window",
                0, 0, 0, 0, 0, 0,
                win32con.HWND_MESSAGE,
                None, None, None
            )
            
            win32gui.RegisterHotKey(self.hwnd, self.hotkey_id, self.modifiers, self.vk)
        
        def _wnd_proc(self, hwnd, msg, wparam, lparam):
            if msg == win32con.WM_HOTKEY and wparam == self.hotkey_id:
                self.callback()
            return win32gui.DefWindowProc(hwnd, msg, wparam, lparam)
        
        def unregister(self) -> None:
            """Unregister hotkey."""
            if self.hwnd and WIN32_AVAILABLE:
                win32gui.UnregisterHotKey(self.hwnd, self.hotkey_id)
                win32gui.DestroyWindow(self.hwnd)
                self.hwnd = None


def register_global_hotkey(hotkey: str, callback: Callable) -> Optional[object]:
    """Register global hotkey (Windows only)."""
    if sys.platform != "win32" or not WIN32_AVAILABLE:
        return None
    try:
        return GlobalHotkey(hotkey, callback)
    except Exception as e:
        print(f"Failed to register hotkey {hotkey}: {e}")
        return None