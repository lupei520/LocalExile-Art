@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="--check-ui" (
    python -B -X utf8 -m vfxbridge studio --check-ui
    exit /b
)
if "%~1"=="" (
    python -B -X utf8 -m vfxbridge studio
) else (
    python -B -X utf8 -m vfxbridge studio --input "%~f1"
)
if errorlevel 1 pause
