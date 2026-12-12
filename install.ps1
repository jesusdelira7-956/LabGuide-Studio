<#
.SYNOPSIS
    LabGuide Studio v3.0.0 Windows 11 Bootstrapper (Jesse in the Lab).
.DESCRIPTION
    100% local, zero-telemetry Windows 11 installer. Binds Web UI strictly to 127.0.0.1,
    runs Kokoro-82M neural TTS strictly on CPU (0 MB VRAM), and maintains >= 1200 MB
    free GPU VRAM headroom for local Ollama (keep_alive="0").
#>
[CmdletBinding()]
param(
    [string]$InstallDir = "$env:USERPROFILE\LabGuide-Studio",
    [string]$RepoUrl = "https://github.com/jesusdelira7-956/LabGuide-Studio.git",
    [switch]$WithKokoro,
    [switch]$SkipKokoro,
    [switch]$SkipShortcut,
    [switch]$NoLaunch,
    [switch]$Offline
)

$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host "  LabGuide Studio v3.0.0 - Jesse in the Lab (PowerShell Bootstrap)" -ForegroundColor Cyan
Write-Host "  100% Local | 127.0.0.1 Loopback | 0 MB VRAM CPU TTS | MIT License" -ForegroundColor DarkCyan
Write-Host "========================================================================" -ForegroundColor Cyan
Write-Host ""

$pythonCmd = Get-Command python -ErrorAction SilentlyContinue
if (-not $pythonCmd) {
    throw "Python 3.11+ was not found on PATH. Install Python 3.11+ and re-run install.ps1."
}

$scriptRoot = $PSScriptRoot
if ($scriptRoot -and (Test-Path (Join-Path $scriptRoot "launcher.py")) -and (Test-Path (Join-Path $scriptRoot "requirements.txt"))) {
    $TargetRoot = $scriptRoot
    Write-Host "[OK] Using existing LabGuide Studio directory: $TargetRoot"
} else {
    $TargetRoot = $InstallDir
    if (-not (Test-Path $TargetRoot)) {
        $gitCmd = Get-Command git -ErrorAction SilentlyContinue
        if (-not $gitCmd) {
            throw "Git is required to clone $RepoUrl into $TargetRoot."
        }
        Write-Host "[1/5] Cloning LabGuide Studio into $TargetRoot ..."
        & git clone $RepoUrl $TargetRoot
        if ($LASTEXITCODE -ne 0) { throw "git clone failed with exit code $LASTEXITCODE." }
    } else {
        Write-Host "[OK] Using existing directory: $TargetRoot"
    }
}

$workspaceVenv = Join-Path (Split-Path (Split-Path $TargetRoot -Parent) -Parent) ".venv\Scripts\python.exe"
$localVenv = Join-Path $TargetRoot ".venv\Scripts\python.exe"
if ((Split-Path (Split-Path $TargetRoot -Parent) -Leaf) -eq "projects" -and (Test-Path $workspaceVenv)) {
    $PyExe = $workspaceVenv
    Write-Host "[OK] Using workspace .venv: $PyExe"
} else {
    if (-not (Test-Path $localVenv)) {
        Write-Host "[2/5] Creating virtual environment in $TargetRoot\.venv ..."
        & python -m venv (Join-Path $TargetRoot ".venv")
        if ($LASTEXITCODE -ne 0) { throw "Failed to create .venv." }
    }
    $PyExe = $localVenv
}

if (-not $Offline) {
    Write-Host "[3/5] Installing Python dependencies..."
    & $PyExe -m pip install --upgrade pip | Out-Null
    & $PyExe -m pip install -r (Join-Path $TargetRoot "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "pip install failed." }
} else {
    Write-Host "[3/5] Skipping pip install (-Offline)."
}

if (-not $SkipShortcut) {
    Write-Host "[4/5] Installing Desktop shortcut..."
    & $PyExe (Join-Path $TargetRoot "create_desktop_shortcut.py")
}

Write-Host "[5/5] Checking optional Kokoro-82M CPU neural voices (0 MB VRAM)..."
& $PyExe -c "import sys; sys.path.insert(0, r'$TargetRoot'); import tts_engine; sys.exit(0 if tts_engine.get_kokoro_status()['kokoro_ready'] else 1)"
if ($LASTEXITCODE -eq 0) {
    Write-Host "[OK] Kokoro-82M CPU voice weights already installed (0 MB VRAM)." -ForegroundColor Green
} elseif ($WithKokoro) {
    & $PyExe (Join-Path $TargetRoot "launcher.py") --download-kokoro
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "Kokoro download failed; Windows SAPI fallback remains active (0 MB VRAM)."
    }
} elseif (-not $SkipKokoro -and -not $Offline) {
    $ans = Read-Host "Download optional Kokoro-82M neural voices (~115-310 MB, CPU-only, 0 MB VRAM)? (Y/N)"
    if ($ans -match "^[Yy]$") {
        & $PyExe (Join-Path $TargetRoot "launcher.py") --download-kokoro
        if ($LASTEXITCODE -ne 0) {
            Write-Warning "Kokoro download failed; Windows SAPI fallback remains active (0 MB VRAM)."
        }
    } else {
        Write-Host "[INFO] Skipping Kokoro download; Windows SAPI fallback is active."
    }
}

& $PyExe (Join-Path $TargetRoot "launcher.py") --check-only --no-auto-install

if (-not $NoLaunch) {
    $launch = Read-Host "Launch LabGuide Studio Web UI on http://127.0.0.1:8897 now? (Y/N)"
    if ($launch -match "^[Yy]$") {
        & $PyExe (Join-Path $TargetRoot "launcher.py") --port 8897
    }
}
