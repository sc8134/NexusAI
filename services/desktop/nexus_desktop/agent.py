"""
NexusAI Desktop Agent - Local HTTP Server.

Runs on 127.0.0.1:47821 and provides:
- Job execution (file sync, folder scanning)
- Browser cookie extraction
- System status and health
- Activity log
- Settings management
- Pairing with main NexusAI server
"""

import json
import os
import sys
import time
import uuid
import threading
import subprocess
import webbrowser
from pathlib import Path
from typing import Any, Dict, List, Optional
from dataclasses import dataclass, asdict
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs
import socket

from .config import Config, get_config_dir, get_state_dir, apply_env_overrides
from .cookies import extract_cookies_for_url
from .watcher import ClipboardMonitor, WatchFolderMonitor
from .activity import ActivityLog
from .outbox import Outbox


@dataclass
class JobRequest:
    """Request to run a local job."""
    job_id: str
    url: str
    workspace_id: str
    preset: str = "default"
    cookies: Optional[str] = None


@dataclass
class JobStatus:
    """Job status response."""
    job_id: str
    status: str  # pending, running, completed, failed
    progress: float = 0.0
    message: str = ""
    file_path: Optional[str] = None
    error: Optional[str] = None


class NexusAgent:
    """Main desktop agent class."""
    
    def __init__(self, config: Optional[Config] = None):
        self.config = config or Config.load()
        self.config = apply_env_overrides(self.config)
        
        # State
        self.running = False
        self.server: Optional[HTTPServer] = None
        self.server_thread: Optional[threading.Thread] = None
        self.current_job: Optional[JobRequest] = None
        self.job_status: Dict[str, JobStatus] = {}
        self.last_activity = time.time()
        
        # Components
        self.activity_log = ActivityLog(self.config.state_dir)
        self.outbox = Outbox(self.config.state_dir)
        self.clipboard_monitor: Optional[ClipboardMonitor] = None
        self.watch_folder_monitor: Optional[WatchFolderMonitor] = None
        
        # Ensure directories exist
        Path(self.config.download_dir).mkdir(parents=True, exist_ok=True)
        Path(self.config.state_dir).mkdir(parents=True, exist_ok=True)
        
        # Start link detection if enabled
        if self.config.clipboard_monitor:
            self._start_clipboard_monitor()
        if self.config.watch_folder:
            self._start_watch_folder()
    
    def _start_clipboard_monitor(self) -> None:
        """Start clipboard monitoring."""
        try:
            self.clipboard_monitor = ClipboardMonitor(
                callback=self._on_link_detected,
                interval=2.0,
            )
            self.clipboard_monitor.start()
        except Exception as e:
            print(f"Failed to start clipboard monitor: {e}")
    
    def _start_watch_folder(self) -> None:
        """Start watch folder monitoring."""
        try:
            self.watch_folder_monitor = WatchFolderMonitor(
                folder=self.config.watch_folder,
                callback=self._on_link_detected,
                state_dir=self.config.state_dir,
            )
            self.watch_folder_monitor.start()
        except Exception as e:
            print(f"Failed to start watch folder monitor: {e}")
    
    def _on_link_detected(self, url: str, source: str) -> None:
        """Callback when a link is detected."""
        # Store pending link for UI to pick up
        pending_file = Path(self.config.state_dir) / "pending_links.json"
        pending = []
        if pending_file.exists():
            try:
                pending = json.loads(pending_file.read_text())
            except Exception:
                pass
        
        pending.append({
            "url": url,
            "source": source,
            "timestamp": datetime.now().isoformat(),
        })
        
        # Keep last 50
        pending = pending[-50:]
        
        pending_file.write_text(json.dumps(pending, indent=2))
        
        # Notify via activity log
        self.activity_log.add({
            "type": "link_detected",
            "url": url,
            "source": source,
            "timestamp": datetime.now().isoformat(),
        })
        
        # Try to show notification
        self._notify(f"Link detected from {source}", url[:100])
    
    def _notify(self, title: str, body: str) -> None:
        """Show system notification."""
        try:
            if sys.platform == "win32":
                from win10toast import ToastNotifier
                toaster = ToastNotifier()
                toaster.show_toast(title, body, duration=5, threaded=True)
            elif sys.platform == "darwin":
                subprocess.run([
                    "osascript", "-e",
                    f'display notification "{body}" with title "{title}"'
                ])
            else:
                subprocess.run(["notify-send", title, body])
        except Exception:
            pass
    
    def start_server(self, host: str = "127.0.0.1", port: int = 47821) -> None:
        """Start the HTTP server."""
        if self.running:
            return
        
        self.running = True
        self.server = HTTPServer((host, port), self._make_handler())
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        print(f"NexusAI Agent listening on http://{host}:{port}")
    
    def stop_server(self) -> None:
        """Stop the HTTP server."""
        self.running = False
        if self.server:
            self.server.shutdown()
            self.server.server_close()
        if self.clipboard_monitor:
            self.clipboard_monitor.stop()
        if self.watch_folder_monitor:
            self.watch_folder_monitor.stop()
    
    def _make_handler(self):
        """Create request handler with access to agent."""
        agent = self
        config = self.config
        
        class AgentHandler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args) -> None:
                # Suppress default logging
                pass
            
            def _check_origin(self) -> bool:
                """Check Origin header against allowed origins."""
                origin = self.headers.get("Origin", "")
                if not origin:
                    return True  # Allow non-browser requests
                return origin in config.allowed_origins
            
            def _check_host(self) -> bool:
                """Check Host header (DNS rebinding protection)."""
                host = self.headers.get("Host", "")
                if not host:
                    return True
                # Allow localhost variants
                allowed = ["127.0.0.1", "localhost", "::1"]
                host_part = host.split(":")[0]
                return host_part in allowed
            
            def _require_agent_key(self) -> bool:
                """Check for valid agent key (device token)."""
                if not config.device_token:
                    return False  # Not paired yet
                
                # Check header
                key = self.headers.get("X-Agent-Key")
                if key == config.device_token:
                    return True
                
                # Check query param
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                if query.get("key", [""])[0] == config.device_token:
                    return True
                
                return False
            
            def _send_json(self, status: int, data: Any) -> None:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(json.dumps(data).encode())
            
            def _send_error(self, status: int, code: str, message: str) -> None:
                self._send_json(status, {"error": {"code": code, "message": message}})
            
            def do_OPTIONS(self) -> None:
                self.send_response(200)
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
                self.send_header("Access-Control-Allow-Headers", "Content-Type, X-Agent-Key")
                self.end_headers()
            
            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path
                
                # CORS preflight
                if path == "/health":
                    self._send_json(200, {"status": "ok", "version": "0.1.0"})
                    return
                
                # Public endpoints (no auth required)
                if path == "/v1/me":
                    if not self._check_host():
                        self._send_error(403, "host_forbidden", "Invalid Host header")
                        return
                    self._send_json(200, {
                        "device_token": bool(config.device_token),
                        "paired": bool(config.device_token),
                        "server_base": config.server_base,
                        "download_dir": config.download_dir,
                        "version": "0.1.0",
                    })
                    return
                
                if path == "/v1/pending":
                    if not self._check_host() or not self._check_origin():
                        self._send_error(403, "forbidden", "Origin not allowed")
                        return
                    pending_file = Path(config.state_dir) / "pending_links.json"
                    pending = []
                    if pending_file.exists():
                        try:
                            pending = json.loads(pending_file.read_text())
                        except Exception:
                            pass
                    self._send_json(200, {"links": pending})
                    return
                
                # Protected endpoints (require device token)
                if not self._require_agent_key():
                    self._send_error(401, "unauthorized", "Invalid or missing device token")
                    return
                
                if path == "/v1/jobs":
                    self._send_json(200, {
                        "jobs": [asdict(s) for s in agent.job_status.values()]
                    })
                    return
                
                if path.startswith("/v1/jobs/"):
                    job_id = path.split("/")[-1]
                    if job_id in agent.job_status:
                        self._send_json(200, asdict(agent.job_status[job_id]))
                    else:
                        self._send_error(404, "not_found", "Job not found")
                    return
                
                if path == "/v1/activity":
                    limit = int(parse_qs(parsed.query).get("limit", ["50"])[0])
                    self._send_json(200, {"activities": agent.activity_log.get_recent(limit)})
                    return
                
                if path == "/v1/activity/reveal":
                    job_id = parse_qs(parsed.query).get("job_id", [""])[0]
                    if job_id and job_id in agent.job_status:
                        job = agent.job_status[job_id]
                        if job.file_path and Path(job.file_path).exists():
                            if sys.platform == "win32":
                                subprocess.run(["explorer", "/select,", job.file_path])
                            elif sys.platform == "darwin":
                                subprocess.run(["open", "-R", job.file_path])
                            else:
                                subprocess.run(["xdg-open", str(Path(job.file_path).parent)])
                            self._send_json(200, {"success": True})
                        else:
                            self._send_error(404, "not_found", "File not found")
                    else:
                        self._send_error(400, "bad_request", "Missing job_id")
                    return
                
                if path == "/v1/settings":
                    self._send_json(200, asdict(config))
                    return
                
                self._send_error(404, "not_found", "Endpoint not found")
            
            def do_POST(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path
                
                # Read body
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length).decode() if content_length > 0 else "{}"
                try:
                    data = json.loads(body)
                except json.JSONDecodeError:
                    data = {}
                
                # Public pairing endpoint
                if path == "/v1/pair/claim":
                    if not self._check_host() or not self._check_origin():
                        self._send_error(403, "forbidden", "Origin not allowed")
                        return
                    
                    pair_token = data.get("pair_token", "")
                    if pair_token != config.pairing_token:
                        self._send_error(400, "invalid_token", "Invalid pairing token")
                        return
                    
                    # Generate device token
                    device_token = uuid.uuid4().hex
                    config.device_token = device_token
                    config.pairing_token = ""
                    config.save()
                    
                    self._send_json(200, {
                        "device_token": device_token,
                        "server_base": config.server_base,
                    })
                    return
                
                # Protected endpoints
                if not self._require_agent_key():
                    self._send_error(401, "unauthorized", "Invalid or missing device token")
                    return
                
                if path == "/v1/run":
                    job_id = data.get("job_id") or uuid.uuid4().hex
                    url = data.get("url", "")
                    workspace_id = data.get("workspace_id", "")
                    preset = data.get("preset", "default")
                    cookies = data.get("cookies")
                    
                    if not url or not workspace_id:
                        self._send_error(400, "bad_request", "Missing url or workspace_id")
                        return
                    
                    job = JobRequest(
                        job_id=job_id,
                        url=url,
                        workspace_id=workspace_id,
                        preset=preset,
                        cookies=cookies,
                    )
                    
                    # Run job in background
                    threading.Thread(target=agent._run_job, args=(job,), daemon=True).start()
                    
                    self._send_json(200, {"job_id": job_id, "status": "pending"})
                    return
                
                if path == "/v1/pending/clear":
                    pending_file = Path(config.state_dir) / "pending_links.json"
                    if pending_file.exists():
                        pending_file.unlink()
                    self._send_json(200, {"success": True})
                    return
                
                if path == "/v1/detected":
                    # Manual link detection trigger
                    url = data.get("url", "")
                    source = data.get("source", "manual")
                    if url:
                        agent._on_link_detected(url, source)
                        self._send_json(200, {"success": True})
                    else:
                        self._send_error(400, "bad_request", "Missing url")
                    return
                
                self._send_error(404, "not_found", "Endpoint not found")
            
            def do_PUT(self) -> None:
                parsed = urlparse(self.path)
                path = parsed.path
                
                if not self._require_agent_key():
                    self._send_error(401, "unauthorized", "Invalid or missing device token")
                    return
                
                content_length = int(self.headers.get("Content-Length", 0))
                body = self.rfile.read(content_length).decode() if content_length > 0 else "{}"
                try:
                    data = json.loads(body)
                except json.JSONDecodeError:
                    data = {}
                
                if path.startswith("/v1/jobs/"):
                    job_id = path.split("/")[-1]
                    if job_id in agent.job_status:
                        job = agent.job_status[job_id]
                        job.status = data.get("status", job.status)
                        job.progress = data.get("progress", job.progress)
                        job.message = data.get("message", job.message)
                        job.file_path = data.get("file_path", job.file_path)
                        job.error = data.get("error", job.error)
                        self._send_json(200, asdict(job))
                    else:
                        self._send_error(404, "not_found", "Job not found")
                    return
                
                if path == "/v1/settings":
                    # Update settings
                    for key, value in data.items():
                        if hasattr(config, key):
                            setattr(config, key, value)
                    config.save()
                    
                    # Restart monitors if needed
                    if config.clipboard_monitor and not agent.clipboard_monitor:
                        agent._start_clipboard_monitor()
                    elif not config.clipboard_monitor and agent.clipboard_monitor:
                        agent.clipboard_monitor.stop()
                        agent.clipboard_monitor = None
                    
                    if config.watch_folder and not agent.watch_folder_monitor:
                        agent._start_watch_folder()
                    elif not config.watch_folder and agent.watch_folder_monitor:
                        agent.watch_folder_monitor.stop()
                        agent.watch_folder_monitor = None
                    
                    self._send_json(200, asdict(config))
                    return
                
                self._send_error(404, "not_found", "Endpoint not found")
        
        return AgentHandler
    
    def _run_job(self, job: JobRequest) -> None:
        """Execute a local job (file sync, folder scan, etc.)."""
        self.current_job = job
        status = JobStatus(job_id=job.job_id, status="running", progress=0.1, message="Starting...")
        self.job_status[job.job_id] = status
        
        try:
            # Reserve quota with server
            if not self._reserve_quota(job):
                raise Exception("Failed to reserve quota with server")
            
            status.progress = 0.3
            status.message = "Quota reserved, preparing download..."
            
            # Extract cookies if needed
            cookie_file = None
            if job.cookies:
                cookie_file = self._write_cookies(job.job_id, job.cookies)
            elif self.config.cookie_browser != "off":
                cookie_file = self._extract_browser_cookies(job.url)
            
            status.progress = 0.5
            status.message = "Downloading..."
            
            # For now, simulate the job (replace with actual sync logic)
            # In production, this would call the file sync / document processing
            time.sleep(2)  # Simulate work
            
            # Create a dummy result file
            output_dir = Path(self.config.download_dir) / job.workspace_id
            output_dir.mkdir(parents=True, exist_ok=True)
            output_file = output_dir / f"{job.job_id}_result.txt"
            output_file.write_text(f"Job {job.job_id} completed for {job.url}\nWorkspace: {job.workspace_id}\nPreset: {job.preset}")
            
            status.progress = 1.0
            status.status = "completed"
            status.message = "Completed successfully"
            status.file_path = str(output_file)
            
            # Report usage to server
            self._report_usage(job, "completed", output_file.stat().st_size)
            
        except Exception as e:
            status.status = "failed"
            status.error = str(e)
            status.message = f"Failed: {e}"
            self._report_usage(job, "failed", 0)
        finally:
            self.current_job = None
            # Clean up cookie file
            if 'cookie_file' in locals() and cookie_file and Path(cookie_file).exists():
                try:
                    Path(cookie_file).unlink()
                except Exception:
                    pass
    
    def _reserve_quota(self, job: JobRequest) -> bool:
        """Reserve quota with main server before starting job."""
        try:
            import urllib.request
            url = f"{self.config.server_base}/api/v1/agent/jobs"
            data = json.dumps({
                "job_id": job.job_id,
                "url": job.url,
                "workspace_id": job.workspace_id,
                "preset": job.preset,
            }).encode()
            
            req = urllib.request.Request(
                url,
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "X-Agent-Key": self.config.device_token,
                },
                method="POST",
            )
            
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status == 200
        except Exception as e:
            print(f"Quota reservation failed: {e}")
            return False
    
    def _report_usage(self, job: JobRequest, status: str, size: int) -> None:
        """Report job completion to server (with outbox for offline support)."""
        payload = {
            "job_id": job.job_id,
            "status": status,
            "size": size,
            "timestamp": datetime.now().isoformat(),
        }
        
        # Try to send immediately
        try:
            import urllib.request
            url = f"{self.config.server_base}/api/v1/agent/jobs/{job.job_id}"
            data = json.dumps(payload).encode()
            
            req = urllib.request.Request(
                url,
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "X-Agent-Key": self.config.device_token,
                },
                method="PUT",
            )
            
            with urllib.request.urlopen(req, timeout=10) as resp:
                if resp.status == 200:
                    return  # Success
        except Exception:
            pass  # Will retry via outbox
        
        # Queue in outbox for retry
        self.outbox.add(payload)
    
    def _write_cookies(self, job_id: str, cookies: str) -> str:
        """Write cookies to temporary file for yt-dlp."""
        work_dir = Path(self.config.state_dir) / "jobs" / job_id
        work_dir.mkdir(parents=True, exist_ok=True)
        cookie_file = work_dir / "cookies.txt"
        cookie_file.write_text(cookies)
        cookie_file.chmod(0o600)
        return str(cookie_file)
    
    def _extract_browser_cookies(self, url: str) -> Optional[str]:
        """Extract cookies from browser for the given URL."""
        try:
            cookie_file = extract_cookies_for_url(
                url,
                browser=self.config.cookie_browser,
                state_dir=self.config.state_dir,
            )
            return cookie_file
        except Exception as e:
            print(f"Cookie extraction failed: {e}")
            return None


def run_agent(config: Optional[Config] = None, foreground: bool = False) -> NexusAgent:
    """Run the agent (blocking if foreground=True)."""
    agent = NexusAgent(config)
    agent.start_server()
    
    if foreground:
        try:
            while agent.running:
                time.sleep(1)
        except KeyboardInterrupt:
            agent.stop_server()
    
    return agent