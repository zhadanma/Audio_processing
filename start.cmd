@echo off
rem Launch with the bundled runtime (no system Python / conda needed).
rem Double-click this file, or run it from a terminal.
cd /d "%~dp0"

if not exist "runtime\python\python.exe" (
    echo Missing bundled runtime: runtime\python\python.exe
    echo See docs\05-runtime.md to rebuild, or use run.ps1
    pause
    exit /b 1
)

if not exist "models\roformer\sw6\model.ckpt" (
    echo Note: separation model not found. App starts, but cannot separate.
    echo Check "Settings - Model status", or docs\model-manifest.md
)

"runtime\python\python.exe" -m app.main
if errorlevel 1 (
    echo.
    echo App exited with code %errorlevel%
    echo Log: %LOCALAPPDATA%\AudioProcessing\logs\app.log
    pause
)
