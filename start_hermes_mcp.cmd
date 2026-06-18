@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion

REM Hermes Memory MCP Server starter
REM Auto-detect Python and start the server with proper env

set "SCRIPT_DIR=%~dp0"
set "PROJECT_ROOT=%SCRIPT_DIR%"

set "PYTHON_EXE="

if exist "C:\Python314\python.exe" (
    set "PYTHON_EXE=C:\Python314\python.exe"
    goto :found
)

for /f "tokens=*" %%i in ('py -3 -c "import sys;print(sys.executable)" 2^>nul') do (
    set "PY_CANDIDATE=%%i"
    if exist "!PY_CANDIDATE!" (
        set "PYTHON_EXE=!PY_CANDIDATE!"
        goto :found
    )
)

where python >nul 2>&1
if not errorlevel 1 (
    for /f "tokens=*" %%i in ('where python') do (
        set "PY_CANDIDATE=%%i"
        if exist "!PY_CANDIDATE!" (
            set "PYTHON_EXE=!PY_CANDIDATE!"
            goto :found
        )
    )
)

echo [ERROR] Python not found. Install Python 3.10+ and run: pip install -r requirements.txt
exit /b 1

:found
echo [Hermes MCP] Python: %PYTHON_EXE%
echo [Hermes MCP] Project: %PROJECT_ROOT%

set "PYTHONIOENCODING=utf-8"
set "PYTHONPATH=%PROJECT_ROOT%"
set "PYTHONUNBUFFERED=1"
set "HERMES_USE_REAL_EMBED=0"

"%PYTHON_EXE%" -c "import mcp" 2>nul
if errorlevel 1 (
    echo [ERROR] mcp package not installed. Run: %PYTHON_EXE% -m pip install -r "%PROJECT_ROOT%requirements.txt"
    exit /b 1
)

cd /d "%PROJECT_ROOT%"
"%PYTHON_EXE%" "%PROJECT_ROOT%hermes_memory_mcp_server.py"
