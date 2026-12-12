@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "WITH_KOKORO=0"
set "SKIP_KOKORO=0"
set "OFFLINE_MODE=0"
for %%A in (%*) do (
    if /I "%%~A"=="--with-kokoro" set "WITH_KOKORO=1"
    if /I "%%~A"=="--skip-kokoro" set "SKIP_KOKORO=1"
    if /I "%%~A"=="--offline" set "OFFLINE_MODE=1"
)

echo.
echo ========================================================================
echo   LabGuide Studio v3.0.0 - Jesse in the Lab (Windows 11 Installer)
echo ========================================================================
echo.

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.11+ was not found on PATH.
    echo Install Python 3.11+ from https://www.python.org/downloads/ and re-run Install.cmd.
    pause
    exit /b 1
)

if exist "%~dp0..\..\.venv\Scripts\python.exe" (
    set "PY_EXE=%~dp0..\..\.venv\Scripts\python.exe"
    echo [OK] Using workspace virtual environment: %PY_EXE%
) else (
    set "PY_EXE=%~dp0.venv\Scripts\python.exe"
    if not exist "%PY_EXE%" (
        echo [Step 1/5] Creating standalone virtual environment in .venv ...
        python -m venv "%~dp0.venv"
        if errorlevel 1 (
            echo [ERROR] Failed to create .venv.
            pause
            exit /b 1
        )
    )
)

echo [Step 2/5] Installing / verifying Python dependencies...
if "%OFFLINE_MODE%"=="1" (
    echo [OFFLINE] Skipping pip install (--offline specified).
) else (
    "%PY_EXE%" -m pip install --upgrade pip >nul 2>nul
    "%PY_EXE%" -m pip install -r "%~dp0requirements.txt"
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies from requirements.txt.
        pause
        exit /b 1
    )
)

echo [Step 3/5] Installing Desktop shortcut with Jesse in the Lab icon...
"%PY_EXE%" "%~dp0create_desktop_shortcut.py"
if errorlevel 1 (
    echo [WARN] Could not create Desktop shortcut automatically.
)

echo [Step 4/5] Checking optional Kokoro-82M CPU neural voice weights (0 MB VRAM)...
"%PY_EXE%" -c "import sys; sys.path.insert(0, r'%~dp0'); import tts_engine; sys.exit(0 if tts_engine.get_kokoro_status()['kokoro_ready'] else 1)"
if not errorlevel 1 (
    echo [OK] Kokoro-82M CPU voice weights already installed (0 MB VRAM).
) else (
    if "%WITH_KOKORO%"=="1" (
        "%PY_EXE%" "%~dp0launcher.py" --download-kokoro
        if errorlevel 1 (
            echo [WARN] Kokoro download failed; Windows SAPI fallback remains active.
        )
    ) else if "%SKIP_KOKORO%"=="0" if "%OFFLINE_MODE%"=="0" (
        set /p DL_KOKORO="Download optional Kokoro-82M neural voices (~115-310 MB, CPU-only, 0 MB VRAM)? Windows SAPI fallback works offline. (Y/N): "
        if /I "!DL_KOKORO!"=="Y" (
            "%PY_EXE%" "%~dp0launcher.py" --download-kokoro
            if errorlevel 1 (
                echo [WARN] Kokoro download failed; Windows SAPI fallback remains active.
            )
        ) else (
            echo [INFO] Skipping Kokoro download; Windows SAPI fallback is ready.
        )
    ) else (
        echo [INFO] Skipping Kokoro download; Windows SAPI fallback is ready.
    )
)

echo [Step 5/5] Running dependency pre-flight check (Ollama, FFmpeg, Kokoro)...
"%PY_EXE%" "%~dp0launcher.py" --check-only --no-auto-install

echo.
echo [DONE] LabGuide Studio is ready!
echo Launch via Desktop shortcut "LabGuide Studio" or Run_LabGuide_Studio.bat.
echo.
set /p LAUNCH_NOW="Launch LabGuide Studio Web UI now? (Y/N): "
if /I "%LAUNCH_NOW%"=="Y" (
    "%PY_EXE%" "%~dp0launcher.py" --port 8897
)
endlocal
