@echo off
setlocal
cd /d "%~dp0"

where python >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.10+ was not found in PATH.
    echo         Install Python from https://www.python.org/downloads/ or use Docker Compose.
    pause
    exit /b 1
)

python -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)" >nul 2>nul
if errorlevel 1 (
    echo [ERROR] Python 3.10 or newer is required.
    python --version
    pause
    exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
    echo [INFO] Creating Python virtual environment in .venv...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

echo [INFO] Installing / verifying dependencies...
.venv\Scripts\pip.exe install -q -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies.
    pause
    exit /b 1
)

set PORT=8080
set BIND_HOST=127.0.0.1
if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
        if /i "%%A"=="PANEL_PORT" set PORT=%%B
        if /i "%%A"=="BIND_HOST" set BIND_HOST=%%B
    )
)

echo.
echo [INFO] Starting QIDI Fleet Control on http://%BIND_HOST%:%PORT%
echo [INFO] Open that address in your browser to configure your printers via Settings.
echo [INFO] Press Ctrl+C to stop.
echo.
.venv\Scripts\uvicorn.exe app:app --host %BIND_HOST% --port %PORT%
if errorlevel 1 pause
