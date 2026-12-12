@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
pushd "%~dp0"
where uv >nul 2>nul
if errorlevel 1 (
    echo 未找到 uv。请先按 README.md 安装 uv 和 Node.js。
    if not defined STUDYROOM_NONINTERACTIVE pause
    popd
    exit /b 1
)
uv run --frozen python -m server.launch %*
set "STATUS=%ERRORLEVEL%"
if not "%STATUS%"=="0" if not defined STUDYROOM_NONINTERACTIVE pause
popd
exit /b %STATUS%
