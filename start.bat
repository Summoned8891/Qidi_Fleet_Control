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

set NEED_INSTALL=0
if not exist ".venv\Scripts\python.exe" set NEED_INSTALL=1
if "%NEED_INSTALL%"=="0" (
    fc /b "requirements.txt" ".venv\.installed_requirements.txt" >nul 2>nul
    if errorlevel 1 set NEED_INSTALL=1
)

if "%NEED_INSTALL%"=="0" goto :start_server

echo ==============================================================================
echo  QIDI Fleet Control - Local Dependency Setup
echo ==============================================================================
echo.
echo Source: Official Python Package Index (https://pypi.org)
echo Target: Isolated local folder %CD%\.venv
echo         (Nothing is modified in your system Python installation.)
echo.
echo Mandatory packages from requirements.txt (pinned versions):
echo ------------------------------------------------------------------------------
type requirements.txt
echo ------------------------------------------------------------------------------
for /f "delims=" %%H in ('python -c "import hashlib,pathlib; print(hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest())"') do (
    echo requirements.txt SHA-256: %%H
)
echo.
echo Note: pip will also install standard transitive dependencies (e.g. starlette,
echo pydantic, anyio) from https://pypi.org and verify each wheel checksum.
echo.
set CONFIRM=
set /p CONFIRM="Proceed with installing these packages into local .venv? [y/N]: "
if /i "%CONFIRM%"=="y" goto :do_install
if /i "%CONFIRM%"=="yes" goto :do_install

echo.
echo [INFO] Installation cancelled by user. No packages were downloaded.
echo [INFO] You can inspect requirements.txt or run via Docker Compose instead.
pause
exit /b 0

:do_install
if not exist ".venv\Scripts\python.exe" (
    echo.
    echo [1/2] Creating isolated virtual environment in .venv...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
)

echo.
echo [2/2] Installing packages from https://pypi.org into .venv...
.venv\Scripts\pip.exe install -r requirements.txt
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies.
    pause
    exit /b 1
)
copy /y "requirements.txt" ".venv\.installed_requirements.txt" >nul
echo.

:start_server
set PORT=8080
set BIND_HOST=127.0.0.1
if exist ".env" (
    for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
        if /i "%%A"=="PANEL_PORT" set PORT=%%B
        if /i "%%A"=="BIND_HOST" set BIND_HOST=%%B
    )
)

echo [INFO] Starting QIDI Fleet Control on http://%BIND_HOST%:%PORT%
echo [INFO] Open that address in your browser to configure your printers via Settings.
echo [INFO] Press Ctrl+C to stop.
echo.
.venv\Scripts\uvicorn.exe app:app --host %BIND_HOST% --port %PORT%
if errorlevel 1 pause
