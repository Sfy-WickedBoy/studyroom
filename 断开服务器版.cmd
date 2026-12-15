@echo off
setlocal
pwsh.exe -NoProfile -File "%~dp0deploy\tunnel.ps1" -Disconnect
if errorlevel 1 (
    pause
    exit /b 1
)
