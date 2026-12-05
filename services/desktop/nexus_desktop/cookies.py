"""
Browser cookie extraction for NexusAI Desktop Agent.

Supports Firefox, Chrome, Edge, Brave on Windows, macOS, Linux.
Automatically detects browser and extracts cookies for a given URL.
"""

import os
import sys
import sqlite3
import shutil
import tempfile
from pathlib import Path
from typing import Optional, List, Tuple
from urllib.parse import urlparse


def get_browser_paths(browser: str) -> List[Path]:
    """Get possible cookie database paths for a browser."""
    paths = []
    home = Path.home()
    
    if sys.platform == "win32":
        appdata = Path(os.environ.get("APPDATA", ""))
        localappdata = Path(os.environ.get("LOCALAPPDATA", ""))
        
        if browser in ("firefox", "auto"):
            # Firefox: profiles.ini -> profile directory -> cookies.sqlite
            profiles_ini = appdata / "Mozilla" / "Firefox" / "profiles.ini"
            if profiles_ini.exists():
                import configparser
                cp = configparser.ConfigParser()
                cp.read(profiles_ini)
                for section in cp.sections():
                    if cp.has_option(section, "Path"):
                        profile_path = Path(cp[section]["Path"])
                        if not profile_path.is_absolute():
                            profile_path = appdata / "Mozilla" / "Firefox" / profile_path
                        cookie_db = profile_path / "cookies.sqlite"
                        if cookie_db.exists():
                            paths.append(cookie_db)
        
        if browser in ("chrome", "auto"):
            paths.append(localappdata / "Google" / "Chrome" / "User Data" / "Default" / "Network" / "Cookies")
            # Also check other profiles
            chrome_base = localappdata / "Google" / "Chrome" / "User Data"
            if chrome_base.exists():
                for profile in chrome_base.iterdir():
                    if profile.is_dir() and (profile.name.startswith("Profile") or profile.name == "Default"):
                        cookie_db = profile / "Network" / "Cookies"
                        if cookie_db.exists():
                            paths.append(cookie_db)
        
        if browser in ("edge", "auto"):
            paths.append(localappdata / "Microsoft" / "Edge" / "User Data" / "Default" / "Network" / "Cookies")
            edge_base = localappdata / "Microsoft" / "Edge" / "User Data"
            if edge_base.exists():
                for profile in edge_base.iterdir():
                    if profile.is_dir() and (profile.name.startswith("Profile") or profile.name == "Default"):
                        cookie_db = profile / "Network" / "Cookies"
                        if cookie_db.exists():
                            paths.append(cookie_db)
        
        if browser in ("brave", "auto"):
            paths.append(localappdata / "BraveSoftware" / "Brave-Browser" / "User Data" / "Default" / "Network" / "Cookies")
            brave_base = localappdata / "BraveSoftware" / "Brave-Browser" / "User Data"
            if brave_base.exists():
                for profile in brave_base.iterdir():
                    if profile.is_dir() and (profile.name.startswith("Profile") or profile.name == "Default"):
                        cookie_db = profile / "Network" / "Cookies"
                        if cookie_db.exists():
                            paths.append(cookie_db)
    
    elif sys.platform == "darwin":
        if browser in ("firefox", "auto"):
            firefox_base = home / "Library" / "Application Support" / "Firefox" / "Profiles"
            if firefox_base.exists():
                for profile in firefox_base.iterdir():
                    if profile.is_dir():
                        cookie_db = profile / "cookies.sqlite"
                        if cookie_db.exists():
                            paths.append(cookie_db)
        
        if browser in ("chrome", "auto"):
            paths.append(home / "Library" / "Application Support" / "Google" / "Chrome" / "Default" / "Network" / "Cookies")
            chrome_base = home / "Library" / "Application Support" / "Google" / "Chrome"
            if chrome_base.exists():
                for profile in chrome_base.iterdir():
                    if profile.is_dir() and (profile.name.startswith("Profile") or profile.name == "Default"):
                        cookie_db = profile / "Network" / "Cookies"
                        if cookie_db.exists():
                            paths.append(cookie_db)
        
        if browser in ("edge", "auto"):
            paths.append(home / "Library" / "Application Support" / "Microsoft Edge" / "Default" / "Network" / "Cookies")
        
        if browser in ("brave", "auto"):
            paths.append(home / "Library" / "Application Support" / "BraveSoftware" / "Brave-Browser" / "Default" / "Network" / "Cookies")
    
    else:  # Linux
        if browser in ("firefox", "auto"):
            firefox_base = home / ".mozilla" / "firefox"
            if firefox_base.exists():
                for profile in firefox_base.iterdir():
                    if profile.is_dir():
                        cookie_db = profile / "cookies.sqlite"
                        if cookie_db.exists():
                            paths.append(cookie_db)
        
        if browser in ("chrome", "auto"):
            paths.append(home / ".config" / "google-chrome" / "Default" / "Network" / "Cookies")
            chrome_base = home / ".config" / "google-chrome"
            if chrome_base.exists():
                for profile in chrome_base.iterdir():
                    if profile.is_dir() and (profile.name.startswith("Profile") or profile.name == "Default"):
                        cookie_db = profile / "Network" / "Cookies"
                        if cookie_db.exists():
                            paths.append(cookie_db)
        
        if browser in ("edge", "auto"):
            paths.append(home / ".config" / "microsoft-edge" / "Default" / "Network" / "Cookies")
        
        if browser in ("brave", "auto"):
            paths.append(home / ".config" / "BraveSoftware" / "Brave-Browser" / "Default" / "Network" / "Cookies")
    
    return paths


def extract_cookies_firefox(cookie_db: Path, domain: str) -> List[Tuple[str, str, str, str, bool, bool, int]]:
    """Extract cookies from Firefox SQLite database."""
    cookies = []
    # Copy to avoid lock
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        shutil.copy2(cookie_db, tmp_path)
        conn = sqlite3.connect(tmp_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Firefox schema: moz_cookies (name, value, host, path, expiry, isSecure, isHttpOnly)
        cursor.execute("""
            SELECT name, value, host, path, expiry, isSecure, isHttpOnly
            FROM moz_cookies
            WHERE host LIKE ?
        """, (f"%{domain}%",))
        
        for row in cursor.fetchall():
            cookies.append((
                row["name"],
                row["value"],
                row["host"],
                row["path"],
                bool(row["isSecure"]),
                bool(row["isHttpOnly"]),
                row["expiry"] or 0,
            ))
        conn.close()
    finally:
        try:
            tmp_path.unlink()
        except Exception:
            pass
    return cookies


def extract_cookies_chromium(cookie_db: Path, domain: str) -> List[Tuple[str, str, str, str, bool, bool, int]]:
    """Extract cookies from Chromium-based browser (Chrome, Edge, Brave)."""
    cookies = []
    # Copy to avoid lock
    with tempfile.NamedTemporaryFile(suffix=".sqlite", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        shutil.copy2(cookie_db, tmp_path)
        conn = sqlite3.connect(tmp_path)
        conn.row_factory = sqlite3.Row
        cursor = conn.cursor()
        
        # Chromium schema: cookies (name, value, host_key, path, expires_utc, is_secure, is_httponly)
        # expires_utc is in microseconds since Windows epoch (1601-01-01)
        cursor.execute("""
            SELECT name, value, host_key, path, expires_utc, is_secure, is_httponly
            FROM cookies
            WHERE host_key LIKE ?
        """, (f"%{domain}%",))
        
        for row in cursor.fetchall():
            # Convert Windows FILETIME to Unix timestamp
            expires = row["expires_utc"]
            if expires:
                # Windows epoch to Unix epoch: (FILETIME / 1_000_000) - 11644473600
                expires = (expires // 1_000_000) - 11644473600
            else:
                expires = 0
            
            cookies.append((
                row["name"],
                row["value"],
                row["host_key"],
                row["path"],
                bool(row["is_secure"]),
                bool(row["is_httponly"]),
                expires,
            ))
        conn.close()
    finally:
        try:
            tmp_path.unlink()
        except Exception:
            pass
    return cookies


def write_netscape_cookies(cookies: List[Tuple], output_path: Path) -> None:
    """Write cookies in Netscape format (compatible with yt-dlp)."""
    lines = ["# Netscape HTTP Cookie File", "# This file is generated by NexusAI Desktop Agent", ""]
    
    for name, value, domain, path, secure, httponly, expires in cookies:
        # Netscape format: domain, flag, path, secure, expiration, name, value
        flag = "TRUE" if domain.startswith(".") else "FALSE"
        secure_str = "TRUE" if secure else "FALSE"
        expires_str = str(expires) if expires else "0"
        lines.append(f"{domain}\t{flag}\t{path}\t{secure_str}\t{expires_str}\t{name}\t{value}")
    
    output_path.write_text("\n".join(lines) + "\n")
    output_path.chmod(0o600)


def extract_cookies_for_url(
    url: str,
    browser: str = "auto",
    state_dir: Optional[str] = None,
) -> Optional[str]:
    """
    Extract cookies for a given URL from the specified browser.
    
    Returns path to cookies.txt file in Netscape format, or None if extraction fails.
    """
    parsed = urlparse(url)
    domain = parsed.netloc.lower()
    if domain.startswith("www."):
        domain = domain[4:]
    
    # Try browsers in order
    browsers_to_try = []
    if browser == "auto":
        browsers_to_try = ["firefox", "chrome", "edge", "brave"]
    else:
        browsers_to_try = [browser]
    
    all_cookies = []
    
    for b in browsers_to_try:
        try:
            paths = get_browser_paths(b)
            for cookie_db in paths:
                if not cookie_db.exists():
                    continue
                
                if b == "firefox":
                    cookies = extract_cookies_firefox(cookie_db, domain)
                else:
                    cookies = extract_cookies_chromium(cookie_db, domain)
                
                if cookies:
                    all_cookies.extend(cookies)
        except Exception as e:
            print(f"Cookie extraction from {b} failed: {e}")
            continue
    
    if not all_cookies:
        return None
    
    # Deduplicate by (domain, name, path)
    seen = set()
    unique_cookies = []
    for cookie in all_cookies:
        key = (cookie[2], cookie[0], cookie[3])  # domain, name, path
        if key not in seen:
            seen.add(key)
            unique_cookies.append(cookie)
    
    # Write to temp file
    if state_dir:
        output_dir = Path(state_dir) / "cookies"
    else:
        output_dir = Path(tempfile.gettempdir()) / "nexus-ai-cookies"
    output_dir.mkdir(parents=True, exist_ok=True)
    
    output_file = output_dir / f"cookies_{domain.replace('.', '_')}.txt"
    write_netscape_cookies(unique_cookies, output_file)
    
    return str(output_file)


def get_available_browsers() -> List[str]:
    """Get list of browsers that have cookie databases available."""
    available = []
    for browser in ["firefox", "chrome", "edge", "brave"]:
        paths = get_browser_paths(browser)
        if any(p.exists() for p in paths):
            available.append(browser)
    return available