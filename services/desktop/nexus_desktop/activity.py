"""
Activity log for NexusAI Desktop Agent.

Stores recent activity (downloads, link detections, errors) in a JSONL file.
"""

import json
import threading
from pathlib import Path
from typing import Any, Dict, List, Optional
from datetime import datetime
from collections import deque


class ActivityLog:
    """Thread-safe activity log with JSONL storage."""
    
    def __init__(self, state_dir: str, max_entries: int = 1000):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.log_file = self.state_dir / "activity.jsonl"
        self.max_entries = max_entries
        self._lock = threading.Lock()
        self._recent_cache: deque = deque(maxlen=100)
        self._load_cache()
    
    def _load_cache(self) -> None:
        """Load recent entries into memory cache."""
        if not self.log_file.exists():
            return
        try:
            with open(self.log_file, "r", encoding="utf-8") as f:
                lines = f.readlines()
                # Load last 100 entries
                for line in lines[-100:]:
                    try:
                        self._recent_cache.append(json.loads(line))
                    except Exception:
                        pass
        except Exception:
            pass
    
    def add(self, entry: Dict[str, Any]) -> None:
        """Add an activity entry."""
        # Add timestamp if not present
        if "timestamp" not in entry:
            entry["timestamp"] = datetime.now().isoformat()
        
        # Add unique ID
        if "id" not in entry:
            entry["id"] = f"act_{datetime.now().timestamp()}"
        
        with self._lock:
            # Write to JSONL file
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry) + "\n")
            
            # Update cache
            self._recent_cache.append(entry)
            
            # Rotate if too large
            self._rotate_if_needed()
    
    def _rotate_if_needed(self) -> None:
        """Rotate log file if it exceeds max entries."""
        try:
            with open(self.log_file, "r", encoding="utf-8") as f:
                line_count = sum(1 for _ in f)
            
            if line_count > self.max_entries:
                # Read all, keep last max_entries
                with open(self.log_file, "r", encoding="utf-8") as f:
                    lines = f.readlines()
                
                keep_lines = lines[-self.max_entries:]
                
                with open(self.log_file, "w", encoding="utf-8") as f:
                    f.writelines(keep_lines)
        except Exception:
            pass
    
    def get_recent(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get recent activity entries (newest first)."""
        with self._lock:
            return list(reversed(list(self._recent_cache)))[-limit:]
    
    def get_all(self) -> List[Dict[str, Any]]:
        """Get all activity entries from file (newest first)."""
        if not self.log_file.exists():
            return []
        try:
            with open(self.log_file, "r", encoding="utf-8") as f:
                entries = []
                for line in f:
                    try:
                        entries.append(json.loads(line))
                    except Exception:
                        pass
                return list(reversed(entries))
        except Exception:
            return []
    
    def clear(self) -> None:
        """Clear all activity."""
        with self._lock:
            if self.log_file.exists():
                self.log_file.unlink()
            self._recent_cache.clear()


# Convenience functions for common activity types
def log_download_started(activity: ActivityLog, job_id: str, url: str, workspace_id: str) -> None:
    activity.add({
        "type": "download_started",
        "job_id": job_id,
        "url": url,
        "workspace_id": workspace_id,
    })


def log_download_completed(activity: ActivityLog, job_id: str, file_path: str, size: int) -> None:
    activity.add({
        "type": "download_completed",
        "job_id": job_id,
        "file_path": file_path,
        "size": size,
    })


def log_download_failed(activity: ActivityLog, job_id: str, error: str) -> None:
    activity.add({
        "type": "download_failed",
        "job_id": job_id,
        "error": error,
    })


def log_link_detected(activity: ActivityLog, url: str, source: str) -> None:
    activity.add({
        "type": "link_detected",
        "url": url,
        "source": source,
    })


def log_agent_started(activity: ActivityLog) -> None:
    activity.add({"type": "agent_started"})


def log_agent_stopped(activity: ActivityLog) -> None:
    activity.add({"type": "agent_stopped"})


def log_pairing(activity: ActivityLog, success: bool) -> None:
    activity.add({
        "type": "pairing",
        "success": success,
    })


def log_sync_started(activity: ActivityLog, folder_count: int) -> None:
    activity.add({
        "type": "sync_started",
        "folder_count": folder_count,
    })


def log_sync_completed(activity: ActivityLog, synced: int, failed: int) -> None:
    activity.add({
        "type": "sync_completed",
        "synced": synced,
        "failed": failed,
    })