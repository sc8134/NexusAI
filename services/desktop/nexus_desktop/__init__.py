"""
NexusAI Desktop Companion Package.

This package provides the local desktop agent for NexusAI:
- Local file synchronization
- Folder watching and clipboard monitoring
- System tray integration
- Native window (WebView) for the UI
- Protocol handler (nexus://)
- Browser cookie extraction for authenticated downloads
"""

__version__ = "0.1.0"
__product_name__ = "NexusAI"
__protocol__ = "nexus"
__agent_port__ = 47821

from .config import Config, DEFAULT_CONFIG
from .agent import NexusAgent

__all__ = [
    "Config",
    "DEFAULT_CONFIG", 
    "NexusAgent",
    "__version__",
    "__product_name__",
    "__protocol__",
    "__agent_port__",
]