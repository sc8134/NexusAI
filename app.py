"""
NexusAI — Python System App Entry Point

Startup sequence:
  1. Configure logging
  2. Find and start Ollama (auto-detect install path)
  3. Pull required models if not present
  4. Start FastAPI backend (uvicorn)
  5. Open UI in default browser
  6. Show system tray icon (blocks until Quit)
  7. On Quit: stop backend, stop Ollama (if we started it), exit

Run directly:   python app.py
Package later:  pyinstaller nexusai.spec
"""
import logging
import sys
import threading
import time
import webbrowser
from pathlib import Path

# ── Logging ───────────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(Path.home() / ".nexusai" / "nexusai.log", encoding="utf-8"),
    ],
)

# Ensure log directory exists
(Path.home() / ".nexusai").mkdir(exist_ok=True)

logger = logging.getLogger("nexusai.app")
logger.info("NexusAI starting...")

# ── Imports (after logging) ────────────────────────────────────────────────────

from launcher.ollama_manager import find_ollama, start as start_ollama, ensure_models, stop as stop_ollama
from launcher.server_manager import start_backend, stop_backend, get_frontend_url, is_backend_running
from launcher.tray import TrayApp

# ── Global state ──────────────────────────────────────────────────────────────

_ollama_proc = None
_backend_proc = None
_shutdown_event = threading.Event()


# ── Lifecycle ─────────────────────────────────────────────────────────────────

def startup() -> None:
    global _ollama_proc, _backend_proc

    # 1. Start Ollama
    ollama_path = find_ollama()
    if ollama_path:
        logger.info("Found Ollama at %s", ollama_path)
        _ollama_proc = start_ollama(ollama_path)
        # Pull models in background so startup isn't blocked
        threading.Thread(
            target=ensure_models, args=(ollama_path,), daemon=True, name="model-puller"
        ).start()
    else:
        logger.warning("Ollama not found — AI features will be limited")

    # 2. Start backend
    _backend_proc = start_backend()

    if not is_backend_running():
        logger.error("Backend failed to start — NexusAI may not work correctly")
    else:
        logger.info("Backend ready at http://localhost:8000")

    # 3. Open UI in browser (slight delay so backend is fully ready)
    def _open_browser():
        time.sleep(1)
        url = get_frontend_url()
        logger.info("Opening %s", url)
        webbrowser.open(url)

    threading.Thread(target=_open_browser, daemon=True, name="browser-opener").start()


def get_status() -> str:
    from launcher.ollama_manager import is_running as ollama_running
    ollama = "✓ Running" if ollama_running() else "✗ Offline"
    backend = "✓ Running" if is_backend_running() else "✗ Offline"
    return f"Backend: {backend}\nOllama: {ollama}"


def restart() -> None:
    global _ollama_proc, _backend_proc
    logger.info("Restarting services...")
    stop_backend(_backend_proc)
    stop_ollama(_ollama_proc)
    time.sleep(1)
    startup()


def shutdown() -> None:
    logger.info("Shutting down NexusAI...")
    stop_backend(_backend_proc)
    # Only stop Ollama if we started it (don't kill a user's existing instance)
    if _ollama_proc is not None:
        stop_ollama(_ollama_proc)
    logger.info("Goodbye.")
    _shutdown_event.set()
    sys.exit(0)


# ── Entry point ───────────────────────────────────────────────────────────────

def main():
    # Start services
    startup()

    # Run tray (blocks until Quit is clicked)
    tray = TrayApp(
        on_quit=shutdown,
        on_restart=restart,
        get_status=get_status,
        frontend_url=get_frontend_url(),
    )
    tray.run()


if __name__ == "__main__":
    main()
