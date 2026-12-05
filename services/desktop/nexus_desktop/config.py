"""
Configuration management for NexusAI Desktop Agent.

Configuration is stored as JSON in the platform-appropriate config directory:
- Windows: %APPDATA%\NexusAI\config.json
- macOS: ~/Library/Application Support/NexusAI/config.json
- Linux: ~/.config/nexus-ai/config.json (respects XDG_CONFIG_HOME)
"""

import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, Optional
from dataclasses import dataclass, asdict, field


def get_config_dir() -> Path:
    """Get platform-appropriate config directory."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "NexusAI"
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "NexusAI"
    else:
        xdg = os.environ.get("XDG_CONFIG_HOME")
        if xdg:
            return Path(xdg) / "nexus-ai"
        return Path.home() / ".config" / "nexus-ai"


def get_state_dir() -> Path:
    """Get platform-appropriate state directory (for logs, outbox, activity)."""
    if sys.platform == "win32":
        base = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
        return Path(base) / "NexusAI"
    elif sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "NexusAI"
    else:
        xdg = os.environ.get("XDG_STATE_HOME")
        if xdg:
            return Path(xdg) / "nexus-ai"
        return Path.home() / ".local" / "state" / "nexus-ai"


def get_download_dir() -> Path:
    """Get default download directory."""
    return Path.home() / "Downloads" / "NexusAI"


@dataclass
class Config:
    """NexusAI Desktop Agent configuration."""

    # Server connection
    server_base: str = "http://127.0.0.1:8000"
    
    # Download settings
    download_dir: str = field(default_factory=lambda: str(get_download_dir()))
    
    # Browser cookie extraction
    cookie_browser: str = "auto"  # auto, firefox, chrome, edge, brave, off
    
    # Security: allowed web origins that can call the agent
    allowed_origins: list[str] = field(default_factory=lambda: [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ])
    
    # Agent lifecycle
    idle_timeout_minutes: int = 30
    
    # State directory (logs, outbox, activity, watch folder state)
    state_dir: str = field(default_factory=lambda: str(get_state_dir()))
    
    # Global hotkey (Windows only)
    hotkey: str = "ctrl+alt+s"
    
    # Link detection
    clipboard_monitor: bool = False
    watch_folder: str = ""
    
    # Device token (set after pairing)
    device_token: str = ""
    
    # Pairing token (temporary, used during initial pairing)
    pairing_token: str = ""
    
    # Version of config format (for migrations)
    config_version: int = 1

    @classmethod
    def load(cls) -> "Config":
        """Load config from disk, creating defaults if needed."""
        config_dir = get_config_dir()
        config_dir.mkdir(parents=True, exist_ok=True)
        config_path = config_dir / "config.json"
        
        if config_path.exists():
            try:
                with open(config_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                # Merge with defaults to handle new fields
                default = cls()
                default_dict = asdict(default)
                default_dict.update(data)
                return cls(**default_dict)
            except (json.JSONDecodeError, TypeError):
                pass
        
        # Return defaults
        return cls()
    
    def save(self) -> None:
        """Save config to disk."""
        config_dir = get_config_dir()
        config_dir.mkdir(parents=True, exist_ok=True)
        config_path = config_dir / "config.json"
        
        # Ensure download directory exists
        Path(self.download_dir).mkdir(parents=True, exist_ok=True)
        Path(self.state_dir).mkdir(parents=True, exist_ok=True)
        
        with open(config_path, "w", encoding="utf-8") as f:
            json.dump(asdict(self), f, indent=2)
    
    def update(self, **kwargs: Any) -> None:
        """Update config fields and save."""
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)
        self.save()


DEFAULT_CONFIG = Config()

# Environment variable overrides
ENV_OVERRIDES = {
    "SHOREKEEP_SERVER": "server_base",
    "SHOREKEEP_DOWNLOAD_DIR": "download_dir",
    "SHOREKEEP_ALLOWED_ORIGINS": "allowed_origins",
    "SHOREKEEP_HOTKEY": "hotkey",
    "SHOREKEEP_CLIPBOARD": "clipboard_monitor",
    "SHOREKEEP_WATCH_FOLDER": "watch_folder",
    "NEXUS_SERVER": "server_base",
    "NEXUS_DOWNLOAD_DIR": "download_dir",
    "NEXUS_ALLOWED_ORIGINS": "allowed_origins",
    "NEXUS_HOTKEY": "hotkey",
    "NEXUS_CLIPBOARD": "clipboard_monitor",
    "NEXUS_WATCH_FOLDER": "watch_folder",
}


def apply_env_overrides(config: Config) -> Config:
    """Apply environment variable overrides to config."""
    for env_var, attr in ENV_OVERRIDES.items():
        value = os.environ.get(env_var)
        if value is not None:
            if attr == "allowed_origins":
                value = [v.strip() for v in value.split(",") if v.strip()]
            elif attr == "clipboard_monitor":
                value = value.lower() in ("1", "true", "yes", "on")
            elif attr == "idle_timeout_minutes":
                value = int(value)
            setattr(config, attr, value)
    return config