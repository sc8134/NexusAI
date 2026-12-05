# NexusAI Desktop Companion

Local desktop agent for NexusAI providing:
- File synchronization with NexusAI workspaces
- Folder watching and clipboard link detection
- Native system tray integration
- Protocol handler (`nexus://`) for web-to-desktop communication
- Browser cookie extraction for authenticated downloads
- Offline-capable with outbox replay

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                      NexusAI Desktop Agent                       │
│  ┌─────────────────┐    ┌─────────────────────────────────────┐ │
│  │  HTTP Server    │◄───│  nexus:// protocol handler          │ │
│  │  (127.0.0.1:    │    │  (registers on all platforms)       │ │
│  │   47821)        │    └─────────────────────────────────────┘ │
│  └────────┬────────┘                              ▲             │
│           │                                       │ IPC         │
│           ▼                                       │             │
│  ┌─────────────────┐    ┌─────────────────────────────────────┐ │
│  │  Native Window  │    │  System Tray                        │ │
│  │  (WebView)      │    │  - Status display                   │ │
│  └─────────────────┘    │  - Pause/Resume sync                │ │
│                         │  - Settings                         │ │
│                         │  - Quit                             │ │
│                         └─────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
                              │
                    ┌─────────┴─────────┐
                    ▼                   ▼
            ┌───────────────┐   ┌───────────────┐
            │ Clipboard     │   │ Watch Folder  │
            │ Monitor       │   │ Monitor       │
            └───────────────┘   └───────────────┘
```

## Quick Start

### Development
```bash
cd services/desktop
pip install -e ".[dev]"
nexus-desktop serve --foreground
```

### Register Protocol
```bash
nexus-desktop register
```

### Pair with Server
```bash
# Get pairing token from web UI, then:
nexus-desktop pair --token <pair_token>
```

### Run with Tray
```bash
nexus-desktop tray
```

## Commands

| Command | Description |
|---------|-------------|
| `serve` | Run HTTP agent server |
| `register` | Register `nexus://` protocol |
| `unregister` | Unregister protocol |
| `pair` | Pair with server using token |
| `status` | Show agent status |
| `window` | Open native window |
| `tray` | Run system tray |
| `protocol` | Parse `nexus://` URL |

## Configuration

Stored in platform-appropriate config directory:
- **Windows**: `%APPDATA%\NexusAI\config.json`
- **macOS**: `~/Library/Application Support/NexusAI/config.json`
- **Linux**: `~/.config/nexus-ai/config.json`

```json
{
  "server_base": "http://127.0.0.1:8000",
  "download_dir": "~/Downloads/NexusAI",
  "cookie_browser": "auto",
  "allowed_origins": [
    "http://127.0.0.1:8000",
    "http://localhost:8000",
    "http://127.0.0.1:5173",
    "http://localhost:5173"
  ],
  "idle_timeout_minutes": 30,
  "state_dir": "~/.local/state/nexus-ai",
  "hotkey": "ctrl+alt+s",
  "clipboard_monitor": false,
  "watch_folder": "",
  "device_token": "",
  "pairing_token": "",
  "config_version": 1
}
```

Environment variable overrides:
- `NEXUS_SERVER` → `server_base`
- `NEXUS_DOWNLOAD_DIR` → `download_dir`
- `NEXUS_ALLOWED_ORIGINS` → `allowed_origins` (comma-separated)
- `NEXUS_HOTKEY` → `hotkey`
- `NEXUS_CLIPBOARD` → `clipboard_monitor` (1/true/yes/on)
- `NEXUS_WATCH_FOLDER` → `watch_folder`

## Protocol Handler

The `nexus://` protocol enables web-to-desktop communication:

```
nexus://run?job_id=xxx&url=yyy&workspace_id=zzz&pair_token=aaa
```

| Parameter | Description |
|-----------|-------------|
| `job_id` | Unique job identifier |
| `url` | URL to process |
| `workspace_id` | Target workspace |
| `pair_token` | Pairing token (optional) |

## Building

### Windows
```powershell
# Requires: Python 3.11+, PyInstaller, Inno Setup (optional)
.\infra\windows\build.ps1

# With code signing
.\infra\windows\build.ps1 -Sign -CertificatePath C:\keys\nexus.pfx -CertificatePassword "secret"
```

### macOS
```bash
# Requires: Python 3.11+, PyInstaller, create-dmg
./infra/macos/build.sh

# With signing/notarization
export MACOS_SIGN_IDENTITY="Developer ID Application: Your Name"
export NOTARY_PROFILE="notary-profile"
./infra/macos/build.sh
```

### Linux
```bash
# Requires: Python 3.11+, PyInstaller, appimagetool (optional)
./infra/linux/build.sh
```

### CI/CD
Automated builds on tag push via GitHub Actions:
```yaml
# Push a version tag
git tag v0.1.0
git push origin v0.1.0
```

## Development

### Project Structure
```
services/desktop/
├── nexus_desktop/
│   ├── __init__.py          # Package exports
│   ├── cli.py               # CLI entry point
│   ├── config.py            # Configuration management
│   ├── agent.py             # HTTP agent server
│   ├── cookies.py           # Browser cookie extraction
│   ├── watcher.py           # Clipboard & folder watchers
│   ├── activity.py          # Activity log
│   ├── outbox.py            # Offline outbox
│   ├── tray.py              # System tray
│   ├── window.py            # Native window (WebView)
│   ├── protocol.py          # Protocol handler
│   └── assets/              # Icons, images
├── pyproject.toml           # Package config
├── NexusAI.spec             # PyInstaller spec
└── README.md
```

### Testing
```bash
cd services/desktop
pip install -e ".[dev]"
pytest tests/
```

### Adding a New Platform
1. Add platform-specific code in `tray.py`, `window.py`, `protocol.py`
2. Add dependencies to `pyproject.toml` optional dependencies
3. Create build script in `infra/<platform>/build.sh|.ps1`
4. Update GitHub Actions workflow

## Security

- Agent only binds to `127.0.0.1` (not `0.0.0.0`)
- Origin validation on all HTTP endpoints
- Device token required for privileged operations
- DNS rebinding protection via Host header check
- Cookies stored in per-job temp files (mode 0600)
- Cookies deleted when job completes
- Pairing tokens single-use with 5-minute TTL

## License

Proprietary, all rights reserved. See [LICENSE](../LICENSE).