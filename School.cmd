@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start.ps1" -School %*
if errorlevel 1 (
    echo.
    pause
    exit /b 1
)
