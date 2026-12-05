"""
Link detection: clipboard monitoring and watch folder scanning.

Detects URLs in clipboard and in .txt/.url/.webloc files in a watched folder.
"""

import os
import re
import time
import json
import threading
from pathlib import Path
from typing import Callable, Optional, Set
from urllib.parse import urlparse


# URL regex pattern
URL_PATTERN = re.compile(
    r'(https?://[^\s<>"\'\)\]]+)',
    re.IGNORECASE
)


def extract_urls(text: str) -> list[str]:
    """Extract URLs from text."""
    urls = URL_PATTERN.findall(text)
    # Clean up trailing punctuation
    cleaned = []
    for url in urls:
        # Remove trailing punctuation that's not part of URL
        url = url.rstrip('.,;:!?)\'"')
        cleaned.append(url)
    return cleaned


def is_valid_url(url: str) -> bool:
    """Check if string is a valid HTTP/HTTPS URL."""
    try:
        parsed = urlparse(url)
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


class ClipboardMonitor:
    """Monitors clipboard for new URLs."""
    
    def __init__(
        self,
        callback: Callable[[str, str], None],
        interval: float = 2.0,
    ):
        self.callback = callback
        self.interval = interval
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.last_content: str = ""
        self._seen_urls: Set[str] = set()
    
    def start(self) -> None:
        if self.running:
            return
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
    
    def stop(self) -> None:
        self.running = False
        if self.thread:
            self.thread.join(timeout=5)
    
    def _run(self) -> None:
        while self.running:
            try:
                content = self._get_clipboard()
                if content and content != self.last_content:
                    self.last_content = content
                    urls = extract_urls(content)
                    for url in urls:
                        if is_valid_url(url) and url not in self._seen_urls:
                            self._seen_urls.add(url)
                            # Keep set bounded
                            if len(self._seen_urls) > 1000:
                                self._seen_urls.clear()
                            self.callback(url, "clipboard")
            except Exception:
                pass
            time.sleep(self.interval)
    
    def _get_clipboard(self) -> str:
        """Get clipboard content (cross-platform)."""
        try:
            if sys.platform == "win32":
                import win32clipboard
                win32clipboard.OpenClipboard()
                try:
                    if win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_UNICODETEXT):
                        return win32clipboard.GetClipboardData(win32clipboard.CF_UNICODETEXT)
                    elif win32clipboard.IsClipboardFormatAvailable(win32clipboard.CF_TEXT):
                        return win32clipboard.GetClipboardData(win32clipboard.CF_TEXT).decode("utf-8", "ignore")
                finally:
                    win32clipboard.CloseClipboard()
            elif sys.platform == "darwin":
                import subprocess
                result = subprocess.run(["pbpaste"], capture_output=True, text=True)
                return result.stdout
            else:
                # Linux: try xclip, xsel, or wl-paste
                for cmd in [["xclip", "-o", "-selection", "clipboard"],
                           ["xsel", "-b"],
                           ["wl-paste"]]:
                    try:
                        result = subprocess.run(cmd, capture_output=True, text=True, timeout=1)
                        if result.returncode == 0:
                            return result.stdout
                    except Exception:
                        continue
        except Exception:
            pass
        return ""


class WatchFolderMonitor:
    """Monitors a folder for .txt, .url, .webloc files containing links."""
    
    def __init__(
        self,
        folder: str,
        callback: Callable[[str, str], None],
        state_dir: str,
        interval: float = 10.0,
    ):
        self.folder = Path(folder).expanduser().resolve()
        self.callback = callback
        self.state_dir = Path(state_dir)
        self.interval = interval
        self.running = False
        self.thread: Optional[threading.Thread] = None
        self.state_file = self.state_dir / "watch.json"
        self._seen_files: dict[str, tuple[int, float]] = {}  # path -> (size, mtime)
        self._load_state()
    
    def _load_state(self) -> None:
        """Load previously seen files from state."""
        if self.state_file.exists():
            try:
                data = json.loads(self.state_file.read_text())
                for path, info in data.items():
                    self._seen_files[path] = (info["size"], info["mtime"])
            except Exception:
                pass
    
    def _save_state(self) -> None:
        """Save seen files to state."""
        try:
            data = {
                path: {"size": size, "mtime": mtime}
                for path, (size, mtime) in self._seen_files.items()
            }
            self.state_file.write_text(json.dumps(data))
        except Exception:
            pass
    
    def start(self) -> None:
        if self.running:
            return
        if not self.folder.exists():
            print(f"Watch folder does not exist: {self.folder}")
            return
        self.running = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()
    
    def stop(self) -> None:
        self.running = False
        if self.thread:
            self.thread.join(timeout=5)
        self._save_state()
    
    def _run(self) -> None:
        while self.running:
            try:
                self._scan()
            except Exception as e:
                print(f"Watch folder scan error: {e}")
            time.sleep(self.interval)
    
    def _scan(self) -> None:
        """Scan folder for link files."""
        extensions = {".txt", ".url", ".webloc"}
        max_size = 256 * 1024  # 256 KB
        
        for file_path in self.folder.rglob("*"):
            if not file_path.is_file():
                continue
            if file_path.suffix.lower() not in extensions:
                continue
            
            try:
                stat = file_path.stat()
                if stat.st_size > max_size:
                    continue
                
                key = str(file_path)
                current = (stat.st_size, stat.st_mtime)
                
                if key in self._seen_files:
                    if self._seen_files[key] == current:
                        continue  # Unchanged
                
                # New or modified file
                self._seen_files[key] = current
                self._save_state()
                
                # Extract URLs
                content = file_path.read_text(encoding="utf-8", errors="ignore")
                urls = extract_urls(content)
                
                for url in urls:
                    if is_valid_url(url):
                        self.callback(url, f"watch_folder:{file_path.name}")
                        
            except Exception:
                continue


# For standalone testing
if __name__ == "__main__":
    import sys
    
    def on_link(url: str, source: str):
        print(f"[{source}] {url}")
    
    if len(sys.argv) > 1 and sys.argv[1] == "clipboard":
        monitor = ClipboardMonitor(on_link, interval=1.0)
        monitor.start()
        print("Monitoring clipboard... Press Ctrl+C to stop")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            monitor.stop()
    elif len(sys.argv) > 2 and sys.argv[1] == "folder":
        monitor = WatchFolderMonitor(sys.argv[2], on_link, "/tmp/nexus-watch")
        monitor.start()
        print(f"Monitoring folder: {sys.argv[2]} ... Press Ctrl+C to stop")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            monitor.stop()