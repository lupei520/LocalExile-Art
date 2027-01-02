@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="--check-ui" (
    python -B -X utf8 -m vfxbridge desktop --check-ui
    exit /b
)
python -B -X utf8 -c "import tkinter, vfxbridge.desktop"
if errorlevel 1 (
    echo Please check Python, Tk and the project files.
    pause
    exit /b 1
)
where pythonw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pythonw.exe -B -X utf8 -m vfxbridge desktop
    exit /b 0
)
python -B -X utf8 -m vfxbridge desktop
if errorlevel 1 pause
