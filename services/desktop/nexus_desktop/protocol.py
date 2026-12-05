"""
Protocol handler registration for NexusAI Desktop Agent.

Registers nexus:// protocol on Windows, macOS, and Linux.
"""

import os
import sys
import json
import subprocess
import winreg
from pathlib import Path
from typing import Optional


PROTOCOL = "nexus"
PROTOCOL_DESCRIPTION = "NexusAI Desktop Agent"


def get_executable_path() -> str:
    """Get path to the executable (Python script or compiled binary)."""
    # When running from source
    if getattr(sys, "frozen", False):
        # PyInstaller bundle
        return sys.executable
    else:
        # Running from source
        return f'"{sys.executable}" -m nexus_desktop.agent'


def register_windows() -> bool:
    """Register nexus:// protocol on Windows (HKCU - no admin required)."""
    try:
        exe_path = get_executable_path()
        
        # Create protocol key
        key_path = rf"Software\Classes\{PROTOCOL}"
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValue(key, "", winreg.REG_SZ, f"URL:{PROTOCOL_DESCRIPTION}")
            winreg.SetValueEx(key, "URL Protocol", 0, winreg.REG_SZ, "")
            
            # Default icon
            with winreg.CreateKey(key, "DefaultIcon") as icon_key:
                winreg.SetValue(icon_key, "", winreg.REG_SZ, f"{exe_path},1")
            
            # Shell open command
            with winreg.CreateKey(key, r"shell\open\command") as cmd_key:
                # Pass URL as argument
                cmd = f'{exe_path} --protocol "%1"'
                winreg.SetValue(cmd_key, "", winreg.REG_SZ, cmd)
        
        print(f"Registered {PROTOCOL}:// protocol on Windows")
        return True
    except Exception as e:
        print(f"Failed to register protocol on Windows: {e}")
        return False


def unregister_windows() -> bool:
    """Unregister nexus:// protocol on Windows."""
    try:
        key_path = rf"Software\Classes\{PROTOCOL}"
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{key_path}\shell\open\command")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"{key_path}\DefaultIcon")
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, key_path)
        print(f"Unregistered {PROTOCOL}:// protocol on Windows")
        return True
    except FileNotFoundError:
        print(f"Protocol {PROTOCOL}:// not registered")
        return True
    except Exception as e:
        print(f"Failed to unregister protocol on Windows: {e}")
        return False


def register_macos() -> bool:
    """Register nexus:// protocol on macOS."""
    try:
        # Create a small .app bundle or use the existing one
        # For source runs, create a wrapper app
        app_path = Path.home() / "Applications" / f"{PROTOCOL.capitalize()}.app"
        
        if getattr(sys, "frozen", False):
            # Running from PyInstaller bundle
            bundle_path = Path(sys.executable).parent.parent.parent
            if bundle_path.name.endswith(".app"):
                app_path = bundle_path
        
        if not app_path.exists():
            # Create wrapper app
            create_macos_wrapper_app(app_path)
        
        # Register with LSRegister
        result = subprocess.run([
            "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister",
            "-f", str(app_path)
        ], capture_output=True, text=True)
        
        if result.returncode == 0:
            print(f"Registered {PROTOCOL}:// protocol on macOS")
            return True
        else:
            print(f"lsregister failed: {result.stderr}")
            return False
    except Exception as e:
        print(f"Failed to register protocol on macOS: {e}")
        return False


def create_macos_wrapper_app(app_path: Path) -> bool:
    """Create a minimal .app bundle for protocol handling."""
    try:
        contents = app_path / "Contents"
        macos = contents / "MacOS"
        resources = contents / "Resources"
        
        contents.mkdir(parents=True, exist_ok=True)
        macos.mkdir(parents=True, exist_ok=True)
        resources.mkdir(parents=True, exist_ok=True)
        
        # Info.plist
        plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleExecutable</key>
    <string>{PROTOCOL}</string>
    <key>CFBundleIdentifier</key>
    <key>CFBundleName</key>
    <string>NexusAI</string>
    <key>CFBundleDisplayName</key>
    <string>NexusAI</string>
    <key>CFBundleVersion</key>
    <string>0.1.0</string>
    <key>CFBundleShortVersionString</key>
    <string>0.1.0</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleSignature</key>
    <string>NXAI</string>
    <key>LSMinimumSystemVersion</key>
    <string>10.13</string>
    <key>CFBundleURLTypes</key>
    <array>
        <dict>
            <key>CFBundleURLName</key>
            <string>{PROTOCOL}</string>
            <key>CFBundleURLSchemes</key>
            <array>
                <string>{PROTOCOL}</string>
            </array>
        </dict>
    </array>
    <key>LSBackgroundOnly</key>
    <true/>
</dict>
</plist>"""
        
        (contents / "Info.plist").write_text(plist)
        
        # Executable script
        exe_path = get_executable_path()
        script = f"""#!/bin/bash
exec {exe_path} --protocol "$1"
"""
        executable = macos / PROTOCOL
        executable.write_text(script)
        executable.chmod(0o755)
        
        print(f"Created macOS wrapper app at {app_path}")
        return True
    except Exception as e:
        print(f"Failed to create macOS wrapper app: {e}")
        return False


def unregister_macos() -> bool:
    """Unregister nexus:// protocol on macOS."""
    try:
        app_path = Path.home() / "Applications" / f"{PROTOCOL.capitalize()}.app"
        if app_path.exists():
            subprocess.run([
                "/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister",
                "-u", str(app_path)
            ], check=True)
            import shutil
            shutil.rmtree(app_path)
        print(f"Unregistered {PROTOCOL}:// protocol on macOS")
        return True
    except Exception as e:
        print(f"Failed to unregister protocol on macOS: {e}")
        return False


def register_linux() -> bool:
    """Register nexus:// protocol on Linux (freedesktop.org standard)."""
    try:
        # Create .desktop file
        applications_dir = Path.home() / ".local" / "share" / "applications"
        applications_dir.mkdir(parents=True, exist_ok=True)
        
        desktop_file = applications_dir / f"{PROTOCOL}.desktop"
        
        exe_path = get_executable_path()
        icon_path = ""  # Will use default
        
        desktop_content = f"""[Desktop Entry]
Type=Application
Name=NexusAI
Exec={exe_path} --protocol %u
Terminal=false
Categories=Network;
MimeType=x-scheme-handler/{PROTOCOL};
StartupNotify=true
"""
        if icon_path:
            desktop_content += f"Icon={icon_path}\n"
        
        desktop_file.write_text(desktop_content)
        
        # Update MIME database
        subprocess.run(["update-desktop-database", str(applications_dir)], check=False)
        subprocess.run(["xdg-mime", "default", f"{PROTOCOL}.desktop", f"x-scheme-handler/{PROTOCOL}"], check=False)
        
        print(f"Registered {PROTOCOL}:// protocol on Linux")
        return True
    except Exception as e:
        print(f"Failed to register protocol on Linux: {e}")
        return False


def unregister_linux() -> bool:
    """Unregister nexus:// protocol on Linux."""
    try:
        desktop_file = Path.home() / ".local" / "share" / "applications" / f"{PROTOCOL}.desktop"
        if desktop_file.exists():
            desktop_file.unlink()
        
        applications_dir = Path.home() / ".local" / "share" / "applications"
        subprocess.run(["update-desktop-database", str(applications_dir)], check=False)
        
        print(f"Unregistered {PROTOCOL}:// protocol on Linux")
        return True
    except Exception as e:
        print(f"Failed to unregister protocol on Linux: {e}")
        return False


def register_protocol() -> bool:
    """Register protocol for current platform."""
    if sys.platform == "win32":
        return register_windows()
    elif sys.platform == "darwin":
        return register_macos()
    else:
        return register_linux()


def unregister_protocol() -> bool:
    """Unregister protocol for current platform."""
    if sys.platform == "win32":
        return unregister_windows()
    elif sys.platform == "darwin":
        return unregister_macos()
    else:
        return unregister_linux()


def handle_protocol_url(url: str) -> dict:
    """Parse nexus:// URL and extract parameters."""
    # nexus://run?job_id=xxx&url=yyy&workspace_id=zzz&pair_token=aaa
    if not url.startswith(f"{PROTOCOL}://"):
        return {}
    
    from urllib.parse import urlparse, parse_qs
    
    parsed = urlparse(url)
    action = parsed.netloc or parsed.path.lstrip("/")
    params = parse_qs(parsed.query)
    
    # Flatten single-item lists
    flat_params = {k: v[0] if v else "" for k, v in params.items()}
    
    return {
        "action": action,
        "params": flat_params,
    }


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="NexusAI Protocol Handler")
    parser.add_argument("--register", action="store_true", help="Register protocol")
    parser.add_argument("--unregister", action="store_true", help="Unregister protocol")
    parser.add_argument("--protocol", help="Handle protocol URL")
    
    args = parser.parse_args()
    
    if args.register:
        success = register_protocol()
        sys.exit(0 if success else 1)
    elif args.unregister:
        success = unregister_protocol()
        sys.exit(0 if success else 1)
    elif args.protocol:
        result = handle_protocol_url(args.protocol)
        print(json.dumps(result))
    else:
        parser.print_help()