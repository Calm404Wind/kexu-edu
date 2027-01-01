@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0portal-preview.ps1" -Stop
if errorlevel 1 (
  pause
  exit /b 1
)
