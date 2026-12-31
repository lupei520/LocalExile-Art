@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="--check-ui" (
    python -B -X utf8 gallery.py --check-ui
    exit /b
)
python -B -X utf8 gallery.py --open
if errorlevel 1 pause
