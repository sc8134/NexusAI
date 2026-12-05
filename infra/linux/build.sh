#!/usr/bin/env bash
# Linux Build Script for NexusAI Desktop App
# Creates onedir bundle and tarball

set -euo pipefail

# ─── Config ────────────────────────────────────────────────────────────────
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="$(cat "$REPO_ROOT/VERSION" | tr -d '[:space:]')"
DESKTOP_DIR="$REPO_ROOT/services/desktop"
OUT_DIR="$REPO_ROOT/dist"
APP_NAME="NexusAI"
BUNDLE_ID="com.nexusai.desktop"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
CYAN='\033[0;36m'
NC='\033[0m'

log() { echo -e "${CYAN}▶${NC} $*"; }
success() { echo -e "${GREEN}✅${NC} $*"; }
warn() { echo -e "${YELLOW}⚠${NC} $*"; }
error() { echo -e "${RED}❌${NC} $*"; exit 1; }

# ─── Clean ─────────────────────────────────────────────────────────────────
log "Cleaning previous builds..."
rm -rf "$OUT_DIR"
mkdir -p "$OUT_DIR"

# ─── Build Python Package ──────────────────────────────────────────────────
log "Building Python package..."
cd "$DESKTOP_DIR"
pip install -e ".[dev,linux]" > /dev/null

# ─── PyInstaller ───────────────────────────────────────────────────────────
log "Running PyInstaller..."

PYINSTALLER_ARGS=(
    pyinstaller
    --name "$APP_NAME"
    --version "$VERSION"
    --clean
    --noconfirm
    --onedir  # Use onedir for Linux (better startup, shared libs)
    --distpath "$OUT_DIR"
    --workpath "$OUT_DIR/build"
    --specpath "$OUT_DIR/build"
    --icon "$REPO_ROOT/assets/brand/icon.png"
    --add-data "$REPO_ROOT/assets/brand:assets/brand"
    --add-data "$DESKTOP_DIR/nexus_desktop/assets:nexus_desktop/assets"
    --hidden-import watchdog
    --hidden-import pystray
    --hidden-import PIL
    --hidden-import webview
    --hidden-import requests
    --hidden-import Xlib
    --hidden-import gi
    --hidden-import gi.repository.Gtk
    --hidden-import gi.repository.GLib
    --hidden-import gi.repository.Gio
    --exclude-module tkinter
    --exclude-module matplotlib
    --exclude-module numpy
    --exclude-module pandas
    --exclude-module scipy
    --exclude-module jupyter
    --exclude-module notebook
    --exclude-module IPython
    --entry-point "nexus_desktop.agent:run_agent"
    "nexus_desktop/agent.py"
)

# Use spec file if exists
SPEC_FILE="$DESKTOP_DIR/$APP_NAME.spec"
if [[ -f "$SPEC_FILE" ]]; then
    pyinstaller "$SPEC_FILE" --distpath "$OUT_DIR" --workpath "$OUT_DIR/build"
else
    "${PYINSTALLER_ARGS[@]}"
fi

# ─── Verify Build ──────────────────────────────────────────────────────────
APP_DIR="$OUT_DIR/$APP_NAME"
if [[ ! -d "$APP_DIR" ]]; then
    error "Build failed: $APP_DIR not found"
fi
EXECUTABLE="$APP_DIR/$APP_NAME"
if [[ ! -f "$EXECUTABLE" ]]; then
    error "Executable not found: $EXECUTABLE"
fi
success "Onedir bundle created: $APP_DIR"

# ─── Create .desktop File ──────────────────────────────────────────────────
log "Creating .desktop file..."
DESKTOP_FILE="$APP_DIR/$APP_NAME.desktop"
cat > "$DESKTOP_FILE" <<EOF
[Desktop Entry]
Type=Application
Name=NexusAI
GenericName=Personal Intelligence OS
Comment=Local-first AI workspace with file sync
Exec=$EXECUTABLE %u
Icon=$APP_NAME
Terminal=false
Categories=Office;Utility;Development;
StartupNotify=true
MimeType=x-scheme-handler/nexus;
EOF

# ─── Create AppRun (AppImage-style entry point) ────────────────────────────
log "Creating AppRun wrapper..."
cat > "$APP_DIR/AppRun" <<'EOF'
#!/usr/bin/env bash
# NexusAI AppRun - Entry point for the bundle

set -euo pipefail

HERE="$(dirname "$(readlink -f "$0")")"
export PATH="$HERE:$PATH"
export LD_LIBRARY_PATH="$HERE/lib:$LD_LIBRARY_PATH"
export PYTHONPATH="$HERE:$PYTHONPATH"

# XDG compliance
export XDG_DATA_DIRS="$HERE/share:$XDG_DATA_DIRS"
export XDG_CONFIG_DIRS="$HERE/etc/xdg:$XDG_CONFIG_DIRS"

# Fix for webview on Wayland
export WEBKIT_DISABLE_DMABUF_RENDERER=1

# Run the app
exec "$HERE/NexusAI" "$@"
EOF
chmod +x "$APP_DIR/AppRun"

# ─── Copy Icon ─────────────────────────────────────────────────────────────
log "Copying icon..."
ICON_SRC="$REPO_ROOT/assets/brand/icon.png"
if [[ -f "$ICON_SRC" ]]; then
    cp "$ICON_SRC" "$APP_DIR/$APP_NAME.png"
    # Also create hicolor theme icons
    for size in 16 32 48 64 128 256 512; do
        dir="$APP_DIR/share/icons/hicolor/${size}x${size}/apps"
        mkdir -p "$dir"
        convert "$ICON_SRC" -resize "${size}x${size}" "$dir/$APP_NAME.png" 2>/dev/null || \
            cp "$ICON_SRC" "$dir/$APP_NAME.png"
    done
    # Update icon cache
    gtk-update-icon-cache -f -t "$APP_DIR/share/icons/hicolor" 2>/dev/null || true
fi

# ─── Create Tarball ────────────────────────────────────────────────────────
log "Creating tarball..."
TARBALL="$OUT_DIR/$APP_NAME-$VERSION-linux-x86_64.tar.gz"
tar -czf "$TARBALL" -C "$OUT_DIR" "$APP_NAME"
success "Tarball created: $TARBALL"

# ─── Create AppImage (optional) ────────────────────────────────────────────
if command -v appimagetool &> /dev/null; then
    log "Creating AppImage..."
    APPIMAGE="$OUT_DIR/$APP_NAME-$VERSION-x86_64.AppImage"
    
    # Create AppDir structure
    APPDIR="$OUT_DIR/$APP_NAME.AppDir"
    rm -rf "$APPDIR"
    mkdir -p "$APPDIR"
    
    # Copy bundle contents
    cp -r "$APP_DIR"/* "$APPDIR/"
    
    # Ensure AppRun exists
    cp "$APP_DIR/AppRun" "$APPDIR/AppRun"
    chmod +x "$APPDIR/AppRun"
    
    # Create AppImage
    ARCH=x86_64 appimagetool "$APPDIR" "$APPIMAGE"
    
    if [[ -f "$APPIMAGE" ]]; then
        success "AppImage created: $APPIMAGE"
    else
        warn "AppImage creation failed"
    fi
else
    warn "appimagetool not found, skipping AppImage (install with: wget https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage)"
fi

# ─── Checksums ─────────────────────────────────────────────────────────────
log "Generating checksums..."
CHECKSUM_FILE="$OUT_DIR/SHA256SUMS.txt"
{
    sha256sum "$EXECUTABLE"
    sha256sum "$TARBALL"
    if [[ -f "$APPIMAGE" ]]; then
        sha256sum "$APPIMAGE"
    fi
} > "$CHECKSUM_FILE"
success "Checksums written to $CHECKSUM_FILE"

# ─── Summary ───────────────────────────────────────────────────────────────
echo
echo "╔══════════════════════════════════════════════════════════╗"
echo "║  Build Complete v$VERSION"
echo "╠══════════════════════════════════════════════════════════╣"
echo "║  Bundle:      $APP_DIR"
echo "║  Executable:  $EXECUTABLE"
echo "║  Tarball:     $TARBALL"
if [[ -f "$APPIMAGE" ]]; then
    echo "║  AppImage:    $APPIMAGE"
fi
echo "║  Checksums:   $CHECKSUM_FILE"
echo "╚══════════════════════════════════════════════════════════╝"

# ─── Install Instructions ──────────────────────────────────────────────────
echo
echo "Installation:"
echo "  1. Extract tarball: tar -xzf $TARBALL"
echo "  2. Run: ./$APP_NAME/AppRun"
echo "  3. Or install .desktop file: cp $APP_DIR/$APP_NAME.desktop ~/.local/share/applications/"
echo "  4. Register protocol: nexus_desktop --register"