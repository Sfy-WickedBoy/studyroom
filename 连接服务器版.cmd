@echo off
setlocal
pwsh.exe -NoProfile -File "%~dp0deploy\tunnel.ps1" %*
if errorlevel 1 (
    if "%~1"=="" pause
    exit /b 1
)
