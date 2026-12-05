<#
.SYNOPSIS
    Build NexusAI Desktop App for Windows

.DESCRIPTION
    Creates portable app, self-extracting setup, and Inno Setup installer.
    Reads version from root VERSION file.

.PARAMETER Sign
    Enable code signing (requires certificate)
.PARAMETER CertificatePath
    Path to .pfx certificate file
.PARAMETER CertificatePassword
    Password for .pfx certificate
.PARAMETER CertificateThumbprint
    Thumbprint of certificate in Windows store
.PARAMETER CertificateSubject
    Subject of certificate in Windows store
.PARAMETER TimestampUrl
    Timestamp server URL (default: DigiCert)
.PARAMETER NoInno
    Skip Inno Setup installer creation
.PARAMETER OutputDir
    Output directory (default: dist)

.EXAMPLE
    .\build.ps1

.EXAMPLE
    .\build.ps1 -Sign -CertificatePath C:\keys\nexus.pfx -CertificatePassword "secret"

.EXAMPLE
    .\build.ps1 -Sign -CertificateThumbprint "ABC123..."
#>

param(
    [switch]$Sign,
    [string]$CertificatePath,
    [string]$CertificatePassword,
    [string]$CertificateThumbprint,
    [string]$CertificateSubject,
    [string]$TimestampUrl = "http://timestamp.digicert.com",
    [switch]$NoInno,
    [string]$OutputDir = "dist"
)

# ─── Strict mode ───────────────────────────────────────────────────────────
Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

# ─── Paths ─────────────────────────────────────────────────────────────────
$RepoRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$Version  = (Get-Content "$RepoRoot\VERSION" -Raw).Trim()
$DesktopDir = "$RepoRoot\services\desktop"
$OutDir = "$RepoRoot\$OutputDir"
$AppName = "NexusAI"
$ExeName = "$AppName.exe"

Write-Host "╔══════════════════════════════════════════════════════════╗"
Write-Host "║  NexusAI Desktop Build v$Version"
Write-Host "╚══════════════════════════════════════════════════════════╝"

# ─── Helpers ───────────────────────────────────────────────────────────────
function Invoke-Cmd {
    param([string]$Cmd, [string]$Desc = "")
    if ($Desc) { Write-Host "▶ $Desc" -ForegroundColor Cyan }
    Write-Host "  $Cmd" -ForegroundColor Gray
    $result = Invoke-Expression $Cmd
    if ($LASTEXITCODE -ne 0) {
        throw "Command failed with exit code $LASTEXITCODE"
    }
    return $result
}

function Get-SignTool {
    # Try PATH, then Windows SDK
    $paths = @(
        "signtool.exe",
        "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\signtool.exe",
        "${env:ProgramFiles}\Windows Kits\10\bin\*\x64\signtool.exe"
    )
    foreach ($p in $paths) {
        $resolved = Resolve-Path $p -ErrorAction SilentlyContinue
        if ($resolved) { return $resolved.Path }
    }
    throw "signtool.exe not found. Install Windows SDK or add to PATH."
}

# ─── Clean ──────────────────────────────────────────────────────────────────
Write-Host "`n🧹 Cleaning previous builds..."
if (Test-Path $OutDir) { Remove-Item $OutDir -Recurse -Force }
New-Item -ItemType Directory -Path $OutDir | Out-Null

# ─── Build Python package ───────────────────────────────────────────────────
Write-Host "`n📦 Building Python package..."
Push-Location $DesktopDir
Invoke-Cmd "pip install -e .[dev,windows]" "Install desktop package with Windows deps"
Pop-Location

# ─── PyInstaller ────────────────────────────────────────────────────────────
Write-Host "`n🔨 Running PyInstaller..."

$PyInstallerArgs = @(
    "pyinstaller",
    "--name", $AppName,
    "--version", $Version,
    "--clean",
    "--noconfirm",
    "--windowed",
    "--distpath", "$OutDir\$AppName",
    "--workpath", "$OutDir\build",
    "--specpath", "$OutDir\build",
    "--icon", "$RepoRoot\assets\brand\icon.ico",
    "--add-data", "$RepoRoot\assets\brand;assets/brand",
    "--add-data", "$DesktopDir\nexus_desktop\assets;nexus_desktop/assets",
    "--hidden-import", "win32api",
    "--hidden-import", "win32con",
    "--hidden-import", "win32gui",
    "--hidden-import", "win32clipboard",
    "--hidden-import", "pystray",
    "--hidden-import", "PIL",
    "--hidden-import", "webview",
    "--hidden-import", "watchdog",
    "--hidden-import", "requests",
    "--exclude-module", "tkinter",
    "--exclude-module", "matplotlib",
    "--exclude-module", "numpy",
    "--exclude-module", "pandas",
    "--exclude-module", "scipy",
    "--exclude-module", "jupyter",
    "--exclude-module", "notebook",
    "--exclude-module", "IPython",
    "--entry-point", "nexus_desktop.agent:run_agent",
    "nexus_desktop/agent.py"
)

# If we have a custom spec file, use it
$SpecFile = "$DesktopDir\$AppName.spec"
if (Test-Path $SpecFile) {
    Invoke-Cmd "pyinstaller $SpecFile --distpath $OutDir\$AppName --workpath $OutDir\build"
} else {
    Invoke-Cmd ($PyInstallerArgs -join " ") "PyInstaller build"
}

# ─── Verify build ───────────────────────────────────────────────────────────
$ExePath = "$OutDir\$AppName\$ExeName"
if (-not (Test-Path $ExePath)) {
    throw "Build failed: $ExePath not found"
}
Write-Host "✅ Portable app built: $ExePath" -ForegroundColor Green

# ─── Code Signing ───────────────────────────────────────────────────────────
if ($Sign) {
    Write-Host "`n🔐 Code signing..."
    $signtool = Get-SignTool
    
    $signArgs = @("/sign", "/fd", "sha256", "/tr", $TimestampUrl, "/td", "sha256")
    
    if ($CertificatePath) {
        $signArgs += @("/f", $CertificatePath)
        if ($CertificatePassword) { $signArgs += @("/p", $CertificatePassword) }
    } elseif ($CertificateThumbprint) {
        $signArgs += @("/sha1", $CertificateThumbprint)
    } elseif ($CertificateSubject) {
        $signArgs += @("/n", $CertificateSubject)
    } else {
        throw "Signing requested but no certificate specified. Use -CertificatePath, -CertificateThumbprint, or -CertificateSubject."
    }
    
    # Sign the exe
    Invoke-Cmd "& '$signtool' $($signArgs -join ' ') '$ExePath'" "Sign executable"
    
    # Verify signature
    Invoke-Cmd "& '$signtool' verify /pa /v '$ExePath'" "Verify signature"
}

# ─── Create Installer ────────────────────────────────────────────────────────
if (-not $NoInno) {
    $ISScript = "$RepoRoot\infra\windows\installer.iss"
    if (Test-Path $ISScript) {
        Write-Host "`n📦 Creating Inno Setup installer..."
        $InnoCmd = "ISCC.exe `"$ISScript`" /DAppVersion=$Version /DOutputDir=`"$OutDir\installer`""
        Invoke-Cmd $InnoCmd "Inno Setup compiler"
        
        $InstallerPath = "$OutDir\installer\$AppName-Setup-$Version.exe"
        if (Test-Path $InstallerPath) {
            if ($Sign) {
                Invoke-Cmd "& '$signtool' $($signArgs -join ' ') '$InstallerPath'" "Sign installer"
                Invoke-Cmd "& '$signtool' verify /pa /v '$InstallerPath'" "Verify installer signature"
            }
            Write-Host "✅ Installer created: $InstallerPath" -ForegroundColor Green
        }
    } else {
        Write-Host "⚠ Inno Setup script not found at $ISScript, skipping installer" -ForegroundColor Yellow
    }
}

# ─── Self-extracting setup (7zip SFX) ───────────────────────────────────────
Write-Host "`n📦 Creating self-extracting setup..."
$SevenZip = "7z.exe"
if (Get-Command $SevenZip -ErrorAction SilentlyContinue) {
    $SfxConfig = @"
;!@Install@!UTF-8!
Title="$AppName Setup"
BeginPrompt="Install $AppName v$Version?"
RunProgram="$ExeName"
AutoInstall="--silent --no-autostart"
GUIMode="2"
;!@InstallEnd@!
"@
    $SfxConfigPath = "$OutDir\sfx_config.txt"
    [IO.File]::WriteAllText($SfxConfigPath, $SfxConfig)
    
    $SfxModule = "$env:ProgramFiles\7-Zip\7zS.sfx"
    if (-not (Test-Path $SfxModule)) { $SfxModule = "$env:ProgramFiles(x86)\7-Zip\7zS.sfx" }
    
    if (Test-Path $SfxModule) {
        $SfxOut = "$OutDir\installer\$AppName-Setup-$Version.exe"
        New-Item -ItemType Directory -Path "$OutDir\installer" -Force | Out-Null
        
        # Create 7z archive
        Invoke-Cmd "& '$SevenZip' a -t7z -mx=9 '$OutDir\app.7z' '$OutDir\$AppName\*'" "Create 7z archive"
        
        # Combine SFX module + config + archive
        Invoke-Cmd "cmd /c copy /b '$SfxModule' + '$SfxConfigPath' + '$OutDir\app.7z' '$SfxOut'" "Create SFX installer"
        
        if ($Sign -and (Test-Path $SfxOut)) {
            Invoke-Cmd "& '$signtool' $($signArgs -join ' ') '$SfxOut'" "Sign SFX installer"
            Invoke-Cmd "& '$signtool' verify /pa /v '$SfxOut'" "Verify SFX signature"
        }
        
        Write-Host "✅ Self-extracting installer: $SfxOut" -ForegroundColor Green
    }
}

# ─── Checksums ──────────────────────────────────────────────────────────────
Write-Host "`n🔍 Generating checksums..."
$ChecksumFile = "$OutDir\SHA256SUMS.txt"
$Files = Get-ChildItem "$OutDir\$AppName", "$OutDir\installer" -File -ErrorAction SilentlyContinue
$Hashes = @()
foreach ($File in $Files) {
    $Hash = (Get-FileHash $File.FullName -Algorithm SHA256).Hash
    $Hashes += "$Hash  $($File.Name)"
}
[IO.File]::WriteAllText($ChecksumFile, ($Hashes -join "`n"))
Write-Host "✅ Checksums written to $ChecksumFile" -ForegroundColor Green

# ─── Summary ────────────────────────────────────────────────────────────────
Write-Host "`n╔══════════════════════════════════════════════════════════╗"
Write-Host "║  Build Complete v$Version"
Write-Host "╠══════════════════════════════════════════════════════════╣"
Write-Host "║  Portable:     $OutDir\$AppName\$ExeName"
if (Test-Path "$OutDir\installer\$AppName-Setup-$Version.exe") {
    Write-Host "║  Installer:    $OutDir\installer\$AppName-Setup-$Version.exe"
}
Write-Host "║  Checksums:    $ChecksumFile"
Write-Host "╚══════════════════════════════════════════════════════════╝"