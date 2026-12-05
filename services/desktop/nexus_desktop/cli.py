"""
CLI entry point for NexusAI Desktop Agent.

Provides commands:
- serve: Run the agent HTTP server
- register: Register nexus:// protocol
- unregister: Unregister nexus:// protocol
- pair: Pair with server using token
- status: Show agent status
- window: Open native window
"""

import sys
import argparse
import json
import time
from pathlib import Path
from typing import Optional

from .config import Config, get_config_dir, get_state_dir, apply_env_overrides
from .agent import NexusAgent, run_agent
from .protocol import register_protocol, unregister_protocol, handle_protocol_url
from .tray import create_tray_icon


def load_config() -> Config:
    """Load and apply environment overrides."""
    config = Config.load()
    return apply_env_overrides(config)


def cmd_serve(args) -> int:
    """Run the agent HTTP server."""
    config = load_config()
    
    print(f"Starting NexusAI Agent...")
    print(f"  Server: {config.server_base}")
    print(f"  Download dir: {config.download_dir}")
    print(f"  State dir: {config.state_dir}")
    print(f"  Cookie browser: {config.cookie_browser}")
    print(f"  Clipboard monitor: {config.clipboard_monitor}")
    print(f"  Watch folder: {config.watch_folder or 'disabled'}")
    
    if args.foreground:
        # Run in foreground (blocking)
        agent = run_agent(config, foreground=True)
    else:
        # Run in background
        agent = NexusAgent(config)
        agent.start_server()
        print(f"Agent running on http://127.0.0.1:47821")
        print("Press Ctrl+C to stop")
        try:
            while agent.running:
                time.sleep(1)
        except KeyboardInterrupt:
            agent.stop_server()
            print("\nAgent stopped")
    return 0


def cmd_register(args) -> int:
    """Register nexus:// protocol."""
    from .protocol import register_protocol
    success = register_protocol()
    if success:
        print("Protocol registered successfully")
    else:
        print("Failed to register protocol")
    return 0 if success else 1


def cmd_unregister(args) -> int:
    """Unregister nexus:// protocol."""
    from .protocol import unregister_protocol
    success = unregister_protocol()
    if success:
        print("Protocol unregistered successfully")
    else:
        print("Failed to unregister protocol")
    return 0 if success else 1


def cmd_pair(args) -> int:
    """Pair with server using pairing token."""
    config = load_config()
    
    if not args.token:
        print("Error: --token required")
        return 1
    
    import urllib.request
    url = f"{config.server_base}/api/v1/agent/pair/claim"
    data = json.dumps({"pair_token": args.token}).encode()
    
    try:
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode())
            device_token = result.get("device_token")
            if device_token:
                config.device_token = device_token
                config.save()
                print(f"Paired successfully! Device token saved.")
                print(f"Server: {result.get('server_base')}")
                return 0
            else:
                print("Pairing failed: no device token in response")
                return 1
    except Exception as e:
        print(f"Pairing failed: {e}")
        return 1


def cmd_status(args) -> int:
    """Show agent status."""
    config = load_config()
    
    print("NexusAI Desktop Agent Status")
    print("=" * 40)
    print(f"Config directory: {get_config_dir()}")
    print(f"State directory: {get_state_dir()}")
    print(f"Download directory: {config.download_dir}")
    print(f"Server: {config.server_base}")
    print(f"Paired: {'Yes' if config.device_token else 'No'}")
    if config.device_token:
        print(f"Device token: {config.device_token[:8]}...")
    print(f"Cookie browser: {config.cookie_browser}")
    print(f"Clipboard monitor: {config.clipboard_monitor}")
    print(f"Watch folder: {config.watch_folder or 'disabled'}")
    print(f"Idle timeout: {config.idle_timeout_minutes} minutes")
    print(f"Hotkey: {config.hotkey}")
    
    # Try to get server status
    if config.device_token:
        try:
            import urllib.request
            url = f"{config.server_base}/api/v1/agent/me"
            req = urllib.request.Request(
                url,
                headers={"X-Agent-Key": config.device_token},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                result = json.loads(resp.read().decode())
                print(f"\nServer Status:")
                print(f"  User: {result.get('user', {}).get('email', 'unknown')}")
                print(f"  Plan: {result.get('plan', 'unknown')}")
                print(f"  Usage (hour): {result.get('usage_hour', 0)}")
        except Exception:
            print("\nServer Status: Could not connect")
    
    return 0


def cmd_window(args) -> int:
    """Open native window."""
    try:
        from .window import create_window
    except ImportError:
        print("pywebview not available. Install with: pip install pywebview")
        return 1
    
    config = load_config()
    url = args.url or config.server_base
    
    window = create_window(
        title="NexusAI",
        url=url,
        width=args.width,
        height=args.height,
    )
    
    if not window:
        return 1
    
    # Set up callbacks
    def on_closing():
        # Minimize to tray instead of closing
        if args.minimize_to_tray:
            window.hide()
            return False
        return True
    
    window.set_callback("closing", on_closing)
    
    print(f"Opening window: {url}")
    window.run(debug=args.debug)
    return 0


def cmd_protocol(args) -> int:
    """Handle protocol URL (for nexus:// links)."""
    if not args.url:
        print("Error: URL required")
        return 1
    
    result = handle_protocol_url(args.url)
    print(json.dumps(result, indent=2))
    return 0


def cmd_tray(args) -> int:
    """Run system tray."""
    try:
        from .tray import create_tray_icon
    except ImportError:
        print("pystray not available. Install with: pip install pystray pillow")
        return 1
    
    config = load_config()
    
    # Create agent in background
    agent = NexusAgent(config)
    agent.start_server()
    
    def on_show():
        # Open window
        try:
            from .window import create_window
            window = create_window(url=config.server_base)
            if window:
                window.run_async()
        except Exception as e:
            print(f"Failed to open window: {e}")
    
    def on_quit():
        agent.stop_server()
        sys.exit(0)
    
    def on_settings():
        print("Settings requested")
    
    def get_status():
        return {
            "mode": "paired" if config.device_token else "unpaired",
            "active_jobs": len(agent.job_status),
            "sync_status": "running" if agent.current_job else "idle",
        }
    
    tray = create_tray_icon(
        name="NexusAI",
        on_show=on_show,
        on_quit=on_quit,
        on_settings=on_settings,
        get_status=get_status,
    )
    
    if tray:
        tray.run()
    else:
        print("System tray not available")
        # Keep agent running
        try:
            while agent.running:
                time.sleep(1)
        except KeyboardInterrupt:
            agent.stop_server()
    
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="nexus_desktop",
        description="NexusAI Desktop Agent",
    )
    parser.add_argument("-v", "--version", action="version", version="0.1.0")
    
    subparsers = parser.add_subparsers(dest="command", help="Commands")
    
    # serve
    serve_parser = subparsers.add_parser("serve", help="Run agent HTTP server")
    serve_parser.add_argument("-f", "--foreground", action="store_true", help="Run in foreground")
    
    # register
    subparsers.add_parser("register", help="Register nexus:// protocol")
    
    # unregister
    subparsers.add_parser("unregister", help="Unregister nexus:// protocol")
    
    # pair
    pair_parser = subparsers.add_parser("pair", help="Pair with server")
    pair_parser.add_argument("--token", required=True, help="Pairing token")
    
    # status
    subparsers.add_parser("status", help="Show agent status")
    
    # window
    window_parser = subparsers.add_parser("window", help="Open native window")
    window_parser.add_argument("--url", help="URL to load")
    window_parser.add_argument("--width", type=int, default=1280)
    window_parser.add_argument("--height", type=int, default=800)
    window_parser.add_argument("--debug", action="store_true")
    window_parser.add_argument("--minimize-to-tray", action="store_true")
    
    # protocol
    protocol_parser = subparsers.add_parser("protocol", help="Handle protocol URL")
    protocol_parser.add_argument("url", nargs="?", help="nexus:// URL")
    
    # tray
    subparsers.add_parser("tray", help="Run system tray")
    
    args = parser.parse_args()
    
    if not args.command:
        parser.print_help()
        return 1
    
    commands = {
        "serve": cmd_serve,
        "register": cmd_register,
        "unregister": cmd_unregister,
        "pair": cmd_pair,
        "status": cmd_status,
        "window": cmd_window,
        "protocol": cmd_protocol,
        "tray": cmd_tray,
    }
    
    return commands[args.command](args)


if __name__ == "__main__":
    sys.exit(main())