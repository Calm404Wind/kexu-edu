@echo off
setlocal
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0forms-preview.ps1" %*
if errorlevel 1 (
  pause
  exit /b 1
)
start "" "http://127.0.0.1:8792/#/documents/forms"
