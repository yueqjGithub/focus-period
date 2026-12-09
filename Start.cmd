@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\pythonw.exe" (
    ".venv\Scripts\python.exe" -c "import PIL, psutil, pystray, tkinterdnd2" >nul 2>&1
    if not errorlevel 1 goto launch
)
set "UV_CACHE_DIR=%~dp0.uv-cache"
set "UV_PYTHON_INSTALL_DIR=%~dp0.uv-python"
uv sync --locked --no-dev
if errorlevel 1 (
    pause
    exit /b 1
)
:launch
start "" ".venv\Scripts\pythonw.exe" "%~dp0focus.py" %*
if errorlevel 1 (
    pause
    exit /b 1
)
