# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec for NexusAI system app
# Build with: pyinstaller nexusai.spec

import sys
from pathlib import Path

ROOT = Path(SPECPATH)
BACKEND = ROOT / "backend"

a = Analysis(
    [str(ROOT / "app.py")],
    pathex=[str(ROOT), str(BACKEND)],
    binaries=[],
    datas=[
        # Include the entire backend (routes, models, engine, etc.)
        (str(BACKEND / "api"),        "backend/api"),
        (str(BACKEND / "core"),       "backend/core"),
        (str(BACKEND / "models"),     "backend/models"),
        (str(BACKEND / "engine"),     "backend/engine"),
        (str(BACKEND / "workers"),    "backend/workers"),
        (str(BACKEND / "services"),   "backend/services"),
        (str(BACKEND / "ai"),         "backend/ai"),
        (str(BACKEND / "mock"),       "backend/mock"),
        (str(BACKEND / "main.py"),    "backend"),
        (str(BACKEND / ".env"),       "backend"),
        # Launcher
        (str(ROOT / "launcher"),      "launcher"),
        # Engine agents
        (str(ROOT / "engine"),        "engine"),
        # Frontend built files (run `npm run build` first)
        (str(ROOT / "frontend" / "dist"), "frontend/dist"),
        # Brand assets
        (str(ROOT / "assets"),        "assets"),
    ],
    hiddenimports=[
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.lifespan",
        "uvicorn.lifespan.on",
        "aiosqlite",
        "sqlalchemy.dialects.sqlite",
        "pystray._win32",
        "PIL._tkinter_finder",
        "winreg",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "numpy", "pandas"],
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="NexusAI",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,           # No console window — system tray app
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ROOT / "assets" / "brand" / "icon.ico") if (ROOT / "assets" / "brand" / "icon.ico").exists() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="NexusAI",
)
