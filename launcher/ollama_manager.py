"""
Ollama lifecycle manager.

Finds Ollama on the machine, starts it if not running,
ensures required models are pulled, and stops it on shutdown.
"""
import os
import subprocess
import time
import logging
import urllib.request
import urllib.error
from pathlib import Path

logger = logging.getLogger("nexusai.ollama")

# Models NexusAI needs
REQUIRED_MODELS = ["nomic-embed-text", "qwen3:8b"]
OLLAMA_PORT = 11434
OLLAMA_BASE_URL = f"http://localhost:{OLLAMA_PORT}"

# Common install locations on Windows
_SEARCH_PATHS = [
    Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe",
    Path("C:/Program Files/Ollama/ollama.exe"),
    Path("C:/Program Files (x86)/Ollama/ollama.exe"),
]


def find_ollama() -> Path | None:
    """Return the path to ollama.exe or None if not installed."""
    # Check PATH first
    import shutil
    found = shutil.which("ollama")
    if found:
        return Path(found)
    # Check known locations
    for p in _SEARCH_PATHS:
        if p.exists():
            return p
    return None


def is_running() -> bool:
    """Return True if Ollama is already serving on port 11434."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_BASE_URL}/api/tags", timeout=2) as resp:
            return resp.status == 200
    except Exception:
        return False


def start(ollama_path: Path | None = None) -> subprocess.Popen | None:
    """
    Start Ollama serve in the background.
    Returns the Popen handle or None if already running / can't find Ollama.
    """
    if is_running():
        logger.info("Ollama already running on port %s", OLLAMA_PORT)
        return None

    path = ollama_path or find_ollama()
    if not path:
        logger.warning("Ollama not found — install from https://ollama.com")
        return None

    logger.info("Starting Ollama from %s", path)
    proc = subprocess.Popen(
        [str(path), "serve"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )

    # Wait up to 15s for Ollama to be ready
    for _ in range(30):
        if is_running():
            logger.info("Ollama started (pid=%s)", proc.pid)
            return proc
        time.sleep(0.5)

    logger.warning("Ollama did not respond in time")
    return proc


def ensure_models(ollama_path: Path | None = None) -> None:
    """Pull any required models that are not yet downloaded."""
    if not is_running():
        logger.warning("Ollama not running — skipping model check")
        return

    path = ollama_path or find_ollama()
    if not path:
        return

    # Get list of installed models
    try:
        import json
        with urllib.request.urlopen(f"{OLLAMA_BASE_URL}/api/tags", timeout=5) as resp:
            data = json.loads(resp.read())
        installed = {m["name"].split(":")[0] for m in data.get("models", [])}
    except Exception:
        installed = set()

    for model in REQUIRED_MODELS:
        model_name = model.split(":")[0]
        if model_name in installed:
            logger.info("Model %s already installed", model)
            continue
        logger.info("Pulling model %s (this may take a few minutes)...", model)
        try:
            subprocess.run(
                [str(path), "pull", model],
                timeout=600,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            logger.info("Model %s pulled successfully", model)
        except subprocess.TimeoutExpired:
            logger.warning("Timed out pulling %s", model)
        except Exception as exc:
            logger.warning("Failed to pull %s: %s", model, exc)


def stop(proc: subprocess.Popen | None) -> None:
    """Terminate the Ollama process we started."""
    if proc and proc.poll() is None:
        logger.info("Stopping Ollama (pid=%s)", proc.pid)
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
