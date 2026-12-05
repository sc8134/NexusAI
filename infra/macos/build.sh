#!/usr/bin/env bash
# macOS Build Script for NexusAI Desktop App
# Creates .app bundle, DMG, and optional notarization

set -euo pipefail

# ─── Config ────────────────────────────────────────────────────────────────
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
VERSION="$(cat "$REPO_ROOT/VERSION" | tr -d '[:space:]')"
DESKTOP_DIR="$REPO_ROOT/services/desktop"
OUT_DIR="$REPO_ROOT/dist"
APP_NAME="NexusAI"
BUNDLE_ID="com.nexusai.desktop"
SIGN_IDENTITY="${MACOS_SIGN_IDENTITY:-}"
NOTARY_PROFILE="${NOTARY_PROFILE:-}"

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
pip install -e ".[dev,macos]" > /dev/null

# ─── PyInstaller ───────────────────────────────────────────────────────────
log "Running PyInstaller..."

PYINSTALLER_ARGS=(
    pyinstaller
    --name "$APP_NAME"
    --version "$VERSION"
    --clean
    --noconfirm
    --windowed
    --distpath "$OUT_DIR"
    --workpath "$OUT_DIR/build"
    --specpath "$OUT_DIR/build"
    --icon "$REPO_ROOT/assets/brand/icon.icns"
    --add-data "$REPO_ROOT/assets/brand:assets/brand"
    --add-data "$DESKTOP_DIR/nexus_desktop/assets:nexus_desktop/assets"
    --hidden-import watchdog
    --hidden-import pystray
    --hidden-import PIL
    --hidden-import webview
    --hidden-import requests
    --hidden-import pyobjc
    --hidden-import AppKit
    --hidden-import Foundation
    --exclude-module tkinter
    --exclude-module matplotlib
    --exclude-module numpy
    --exclude-module pandas
    --exclude-module scipy
    --exclude-module jupyter
    --exclude-module notebook
    --exclude-module IPython
    --osx-bundle-identifier "$BUNDLE_ID"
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
APP_PATH="$OUT_DIR/$APP_NAME.app"
if [[ ! -d "$APP_PATH" ]]; then
    error "Build failed: $APP_PATH not found"
fi
success "App bundle created: $APP_PATH"

# ─── Fix Bundle Structure ──────────────────────────────────────────────────
log "Fixing bundle structure..."

# Ensure Info.plist has correct values
PLIST="$APP_PATH/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :CFBundleShortVersionString $VERSION" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Set :CFBundleVersion $VERSION" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Set :CFBundleIdentifier $BUNDLE_ID" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Set :LSMinimumSystemVersion 10.15" "$PLIST" 2>/dev/null || true

# Add URL scheme handler
/usr/libexec/PlistBuddy -c "Add :CFBundleURLTypes array" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :CFBundleURLTypes:0 dict" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :CFBundleURLTypes:0:CFBundleURLName string $APP_NAME" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes array" "$PLIST" 2>/dev/null || true
/usr/libexec/PlistBuddy -c "Add :CFBundleURLTypes:0:CFBundleURLSchemes:0 string nexus" "$PLIST" 2>/dev/null || true

# ─── Code Signing ──────────────────────────────────────────────────────────
if [[ -n "$SIGN_IDENTITY" ]]; then
    log "Code signing app bundle..."
    
    # Sign nested frameworks/binaries first
    find "$APP_PATH" -name "*.so" -o -name "*.dylib" -o -name "*.pyc" | while read -r file; do
        codesign --force --options runtime --sign "$SIGN_IDENTITY" "$file" 2>/dev/null || true
    done
    
    # Sign the app bundle
    codesign --force --options runtime --sign "$SIGN_IDENTITY" \
        --entitlements "$REPO_ROOT/infra/macos/entitlements.plist" \
        "$APP_PATH"
    
    # Verify signature
    codesign --verify --deep --strict --verbose=2 "$APP_PATH"
    success "App bundle signed and verified"
else
    warn "No MACOS_SIGN_IDENTITY provided, skipping code signing"
fi

# ─── Create DMG ────────────────────────────────────────────────────────────
log "Creating DMG..."
DMG_PATH="$OUT_DIR/$APP_NAME-$VERSION.dmg"
DMG_TEMP="$OUT_DIR/dmg_temp"
mkdir -p "$DMG_TEMP"

# Create symlink to Applications
ln -s /Applications "$DMG_TEMP/Applications"

# Copy app
cp -R "$APP_PATH" "$DMG_TEMP/"

# Create DMG
hdiutil create -volname "$APP_NAME $VERSION" \
    -srcfolder "$DMG_TEMP" \
    -ov -format UDZO \
    "$DMG_PATH"

rm -rf "$DMG_TEMP"
success "DMG created: $DMG_PATH"

# ─── Sign DMG ──────────────────────────────────────────────────────────────
if [[ -n "$SIGN_IDENTITY" ]]; then
    log "Signing DMG..."
    codesign --force --sign "$SIGN_IDENTITY" "$DMG_PATH"
    success "DMG signed"
fi

# ─── Notarization ──────────────────────────────────────────────────────────
if [[ -n "$NOTARY_PROFILE" && -n "$SIGN_IDENTITY" ]]; then
    log "Submitting for notarization..."
    
    # Submit
    SUBMISSION=$(xcrun notarytool submit "$DMG_PATH" \
        --keychain-profile "$NOTARY_PROFILE" \
        --wait \
        --output-format json)
    
    if echo "$SUBMISSION" | grep -q '"status": "Accepted"'; then
        success "Notarization successful"
        
        # Staple
        log "Stapling notarization..."
        xcrun stapler staple "$DMG_PATH"
        xcrun stapler staple "$APP_PATH"
        success "Notarization stapled"
    else
        error "Notarization failed: $SUBMISSION"
    fi
else
    warn "Notarization skipped (set NOTARY_PROFILE and MACOS_SIGN_IDENTITY to enable)"
fi

# ─── Checksums ─────────────────────────────────────────────────────────────
log "Generating checksums..."
CHECKSUM_FILE="$OUT_DIR/SHA256SUMS.txt"
{
    shasum -a 256 "$APP_PATH/Contents/MacOS/$APP_NAME"
    shasum -a 256 "$DMG_PATH"
} > "$CHECKSUM_FILE"
success "Checksums written to $CHECKSUM_FILE"

# ─── Summary ───────────────────────────────────────────────────────────────
echo
echo "╔══════════════════════════════════════════════════════════╗"
echo "║  Build Complete v$VERSION"
echo "╠══════════════════════════════════════════════════════════╣"
echo "║  App Bundle:  $APP_PATH"
echo "║  DMG:         $DMG_PATH"
echo "║  Checksums:   $CHECKSUM_FILE"
echo "╚══════════════════════════════════════════════════════════╝"