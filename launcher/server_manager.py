"""
Backend and frontend server lifecycle manager.

Starts uvicorn (FastAPI backend) and optionally serves the built
React frontend as static files from the same process.
"""
import os
import sys
import subprocess
import time
import logging
import urllib.request
from pathlib import Path

logger = logging.getLogger("nexusai.server")

BACKEND_PORT = 8000
BACKEND_URL = f"http://localhost:{BACKEND_PORT}"


def find_backend_dir() -> Path:
    """Return the backend directory regardless of how the app was launched."""
    # When running as PyInstaller bundle
    if getattr(sys, "frozen", False):
        base = Path(sys._MEIPASS)
    else:
        base = Path(__file__).parent.parent
    return base / "backend"


def find_venv_python() -> Path:
    """Return the Python executable inside the venv, or sys.executable."""
    backend = find_backend_dir()
    candidates = [
        backend / ".venv" / "Scripts" / "python.exe",   # Windows venv
        backend / ".venv" / "bin" / "python",            # Unix venv
    ]
    for c in candidates:
        if c.exists():
            return c
    return Path(sys.executable)


def is_backend_running() -> bool:
    """Return True if the backend is already responding."""
    try:
        with urllib.request.urlopen(f"{BACKEND_URL}/api/v1/health", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def start_backend() -> subprocess.Popen | None:
    """Start the FastAPI backend with uvicorn."""
    if is_backend_running():
        logger.info("Backend already running on port %s", BACKEND_PORT)
        return None

    backend_dir = find_backend_dir()
    python = find_venv_python()

    logger.info("Starting backend from %s", backend_dir)
    env = os.environ.copy()
    env["PYTHONPATH"] = str(backend_dir)

    proc = subprocess.Popen(
        [
            str(python), "-m", "uvicorn",
            "main:app",
            "--host", "127.0.0.1",
            "--port", str(BACKEND_PORT),
            "--log-level", "warning",
        ],
        cwd=str(backend_dir),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )

    # Wait up to 20s for backend to be ready
    for _ in range(40):
        if is_backend_running():
            logger.info("Backend started (pid=%s)", proc.pid)
            return proc
        time.sleep(0.5)

    logger.warning("Backend did not respond in time (pid=%s)", proc.pid)
    return proc


def stop_backend(proc: subprocess.Popen | None) -> None:
    """Terminate the backend process."""
    if proc and proc.poll() is None:
        logger.info("Stopping backend (pid=%s)", proc.pid)
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()


def get_frontend_url() -> str:
    """Return the URL where the frontend is served."""
    # In production build the React app is served as static files by FastAPI.
    # In development it runs on 5173 via Vite.
    return BACKEND_URL
