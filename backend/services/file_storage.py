"""
Local file storage service.

Saves uploaded files to STORAGE_LOCAL_PATH/<workspace_id>/<doc_id>.<ext>
and returns the relative storage path.  Provides read-back for processing.
"""
import hashlib
import os
from pathlib import Path
from typing import Optional

from core.config import settings


def _storage_root() -> Path:
    root = Path(settings.STORAGE_LOCAL_PATH).resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def save_upload(
    content: bytes,
    workspace_id: str,
    doc_id: str,
    filename: str,
) -> tuple[str, str]:
    """
    Write *content* to disk.

    Returns:
        (storage_path, sha256_hex) — storage_path is relative to STORAGE_LOCAL_PATH
    """
    ext = Path(filename).suffix.lower()
    relative = f"{workspace_id}/{doc_id}{ext}"
    target = _storage_root() / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)

    sha256 = hashlib.sha256(content).hexdigest()
    return relative, sha256


def read_file(storage_path: str) -> Optional[bytes]:
    """
    Read a file from storage.  Returns None if the file does not exist.
    """
    target = _storage_root() / storage_path
    if not target.exists():
        return None
    return target.read_bytes()


def delete_file(storage_path: str) -> bool:
    """Delete a stored file.  Returns True if deleted, False if not found."""
    target = _storage_root() / storage_path
    if target.exists():
        target.unlink()
        return True
    return False


def file_exists(storage_path: str) -> bool:
    return (_storage_root() / storage_path).exists()
