@echo off
setlocal
chcp 65001 >nul
set "PYTHONUTF8=1"
pushd "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Studyroom 尚未初始化。
    popd
    exit /b 0
)
".venv\Scripts\python.exe" -m server.launch --stop %*
set "STATUS=%ERRORLEVEL%"
popd
exit /b %STATUS%
