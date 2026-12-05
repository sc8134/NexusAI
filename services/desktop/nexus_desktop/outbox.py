"""
Outbox for NexusAI Desktop Agent.

Stores usage reports locally when server is unreachable and replays them periodically.
Uses JSONL format with idempotency keys to prevent double-counting.
"""

import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional
from datetime import datetime
from dataclasses import dataclass, asdict


@dataclass
class OutboxEntry:
    """Single outbox entry."""
    id: str
    payload: Dict[str, Any]
    created_at: str
    attempts: int = 0
    last_attempt: Optional[str] = None
    idempotency_key: str = ""  # For deduplication


class Outbox:
    """Thread-safe outbox with periodic replay."""
    
    def __init__(
        self,
        state_dir: str,
        max_entries: int = 1000,
        replay_interval: int = 60,  # seconds
    ):
        self.state_dir = Path(state_dir)
        self.state_dir.mkdir(parents=True, exist_ok=True)
        self.outbox_file = self.state_dir / "outbox.jsonl"
        self.max_entries = max_entries
        self.replay_interval = replay_interval
        self._lock = threading.Lock()
        self._entries: List[OutboxEntry] = []
        self._replay_thread: Optional[threading.Thread] = None
        self._stop_replay = threading.Event()
        self._replay_callback: Optional[callable] = None
        self._load()
    
    def set_replay_callback(self, callback: callable) -> None:
        """Set callback function to send entries to server."""
        self._replay_callback = callback
    
    def start_replay(self) -> None:
        """Start background replay thread."""
        if self._replay_thread and self._replay_thread.is_alive():
            return
        self._stop_replay.clear()
        self._replay_thread = threading.Thread(target=self._replay_loop, daemon=True)
        self._replay_thread.start()
    
    def stop_replay(self) -> None:
        """Stop background replay thread."""
        self._stop_replay.set()
        if self._replay_thread:
            self._replay_thread.join(timeout=5)
    
    def _replay_loop(self) -> None:
        """Background loop to replay pending entries."""
        while not self._stop_replay.is_set():
            time.sleep(self.replay_interval)
            if not self._stop_replay.is_set():
                self.replay()
    
    def _load(self) -> None:
        """Load outbox entries from file."""
        if not self.outbox_file.exists():
            return
        try:
            with open(self.outbox_file, "r", encoding="utf-8") as f:
                for line in f:
                    try:
                        data = json.loads(line)
                        entry = OutboxEntry(**data)
                        self._entries.append(entry)
                    except Exception:
                        pass
        except Exception:
            pass
    
    def _save(self) -> None:
        """Save all entries to file."""
        with self._lock:
            with open(self.outbox_file, "w", encoding="utf-8") as f:
                for entry in self._entries:
                    f.write(json.dumps(asdict(entry)) + "\n")
    
    def add(self, payload: Dict[str, Any], idempotency_key: Optional[str] = None) -> str:
        """Add entry to outbox."""
        if idempotency_key is None:
            # Generate from payload for deduplication
            import hashlib
            key_data = json.dumps(payload, sort_keys=True).encode()
            idempotency_key = hashlib.sha256(key_data).hexdigest()[:16]
        
        # Check for existing entry with same idempotency key
        with self._lock:
            for entry in self._entries:
                if entry.idempotency_key == idempotency_key:
                    return entry.id  # Already exists
        
        entry = OutboxEntry(
            id=str(uuid.uuid4()),
            payload=payload,
            created_at=datetime.now().isoformat(),
            idempotency_key=idempotency_key,
        )
        
        with self._lock:
            self._entries.append(entry)
            self._save()
            self._rotate_if_needed()
        
        return entry.id
    
    def _rotate_if_needed(self) -> None:
        """Remove old entries if exceeding max."""
        if len(self._entries) > self.max_entries:
            # Keep most recent
            self._entries = self._entries[-self.max_entries:]
            self._save()
    
    def get_pending(self) -> List[OutboxEntry]:
        """Get all pending entries."""
        with self._lock:
            return [e for e in self._entries if e.attempts < 10]  # Max 10 retries
    
    def mark_sent(self, entry_id: str) -> bool:
        """Mark entry as successfully sent (remove from outbox)."""
        with self._lock:
            self._entries = [e for e in self._entries if e.id != entry_id]
            self._save()
            return True
    
    def mark_failed(self, entry_id: str) -> bool:
        """Increment attempt count for failed entry."""
        with self._lock:
            for entry in self._entries:
                if entry.id == entry_id:
                    entry.attempts += 1
                    entry.last_attempt = datetime.now().isoformat()
                    self._save()
                    return True
        return False
    
    def replay(self) -> int:
        """Attempt to send all pending entries."""
        if not self._replay_callback:
            return 0
        
        sent = 0
        pending = self.get_pending()
        
        for entry in pending:
            try:
                success = self._replay_callback(entry.payload)
                if success:
                    self.mark_sent(entry.id)
                    sent += 1
                else:
                    self.mark_failed(entry.id)
            except Exception as e:
                print(f"Outbox replay failed for {entry.id}: {e}")
                self.mark_failed(entry.id)
        
        return sent
    
    def clear(self) -> None:
        """Clear all entries."""
        with self._lock:
            self._entries.clear()
            if self.outbox_file.exists():
                self.outbox_file.unlink()
    
    def stats(self) -> Dict[str, int]:
        """Get outbox statistics."""
        with self._lock:
            pending = sum(1 for e in self._entries if e.attempts < 10)
            failed = sum(1 for e in self._entries if e.attempts >= 10)
            return {
                "total": len(self._entries),
                "pending": pending,
                "failed": failed,
            }