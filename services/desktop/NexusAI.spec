# PyInstaller Spec File for NexusAI Desktop
# Auto-generated - customize as needed

block_cipher = None

# Collect data files
import os
import sys
from pathlib import Path

# When running from spec file, __file__ is not defined.
# Use the current working directory or sys.argv[0] to find the repo root.
# PyInstaller runs the spec from the directory where pyinstaller is invoked.
SPEC_DIR = Path(os.path.dirname(os.path.abspath(sys.argv[0])))
REPO_ROOT = SPEC_DIR.parent.parent
DESKTOP_DIR = SPEC_DIR
ASSETS_DIR = REPO_ROOT / "assets" / "brand"
DESKTOP_ASSETS = DESKTOP_DIR / "nexus_desktop" / "assets"

datas = [
    (str(ASSETS_DIR), "assets/brand"),
    (str(DESKTOP_ASSETS), "nexus_desktop/assets"),
]

# Hidden imports
hiddenimports = [
    # Standard lib
    "json", "threading", "time", "uuid", "pathlib", "dataclasses",
    "datetime", "urllib.parse", "urllib.request", "hashlib",
    "subprocess", "tempfile", "shutil", "sqlite3", "configparser",
    "collections", "typing", "dataclasses", "enum", "functools",
    
    # Third party
    "requests",
    "pystray",
    "PIL",
    "PIL.Image",
    "PIL.ImageDraw",
    "webview",
    "watchdog",
    "watchdog.observers",
    "watchdog.events",
    
    # Platform specific
    "win32api",
    "win32con",
    "win32gui",
    "win32clipboard",
    "pywintypes",
]

# Platform-specific additions
if sys.platform == "win32":
    hiddenimports += [
        "win10toast",
        "win32com",
        "win32com.client",
        "pythoncom",
    ]
    datas += [
        (str(REPO_ROOT / "assets" / "brand" / "icon.ico"), "."),
    ]
elif sys.platform == "darwin":
    hiddenimports += [
        "AppKit",
        "Foundation",
        "Cocoa",
        "LaunchServices",
        "pyobjc",
    ]
    datas += [
        (str(ASSETS_DIR / "icon.icns"), "."),
    ]
else:
    hiddenimports += [
        "gi",
        "gi.repository.Gtk",
        "gi.repository.GLib",
        "gi.repository.Gio",
        "Xlib",
        "Xlib.display",
    ]
    datas += [
        (str(ASSETS_DIR / "icon.png"), "."),
    ]

# Exclude heavy modules
excludes = [
    "tkinter",
    "matplotlib",
    "numpy",
    "pandas",
    "scipy",
    "jupyter",
    "notebook",
    "IPython",
    "pytest",
    "setuptools",
    "pip",
    "wheel",
    "sphinx",
    "docutils",
    "test",
    "unittest",
    "doctest",
]

a = Analysis(
    ["nexus_desktop/agent.py"],
    pathex=[str(DESKTOP_DIR)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

if sys.platform == "win32":
    # Windows: single executable
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name="NexusAI",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=str(ASSETS_DIR / "icon.ico"),
        version="0.1.0",
    )
elif sys.platform == "darwin":
    # macOS: .app bundle
    app = BUNDLE(
        EXE(
            pyz,
            a.scripts,
            a.binaries,
            a.zipfiles,
            a.datas,
            [],
            name="NexusAI",
            debug=False,
            bootloader_ignore_signals=False,
            strip=False,
            upx=True,
            upx_exclude=[],
            runtime_tmpdir=None,
            console=False,
            disable_windowed_traceback=False,
            argv_emulation=False,
            target_arch=None,
            codesign_identity=None,
            entitlements_file=str(REPO_ROOT / "infra" / "macos" / "entitlements.plist"),
            icon=str(ASSETS_DIR / "icon.icns"),
        ),
        name="NexusAI.app",
        icon=str(ASSETS_DIR / "icon.icns"),
        bundle_identifier="com.nexusai.desktop",
        info_plist={
            "CFBundleShortVersionString": "0.1.0",
            "CFBundleVersion": "0.1.0",
            "CFBundleIdentifier": "com.nexusai.desktop",
            "LSMinimumSystemVersion": "10.15",
            "CFBundleURLTypes": [{
                "CFBundleURLName": "NexusAI",
                "CFBundleURLSchemes": ["nexus"],
            }],
        },
    )
else:
    # Linux: onedir
    exe = EXE(
        pyz,
        a.scripts,
        a.binaries,
        a.zipfiles,
        a.datas,
        [],
        name="NexusAI",
        debug=False,
        bootloader_ignore_signals=False,
        strip=False,
        upx=True,
        upx_exclude=[],
        runtime_tmpdir=None,
        console=False,
        disable_windowed_traceback=False,
        argv_emulation=False,
        target_arch=None,
        codesign_identity=None,
        entitlements_file=None,
        icon=str(ASSETS_DIR / "icon.png"),
    )