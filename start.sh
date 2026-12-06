#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 is not installed. Install Python 3.10+ or use Docker Compose."
  exit 1
fi

if ! python3 -c "import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)"; then
  echo "[ERROR] Python 3.10 or newer is required (found: $(python3 --version))."
  exit 1
fi

NEED_INSTALL=0
if [ ! -x ".venv/bin/pip" ]; then
  NEED_INSTALL=1
elif ! cmp -s "requirements.txt" ".venv/.installed_requirements.txt" 2>/dev/null; then
  NEED_INSTALL=1
fi

if [ "${NEED_INSTALL}" -eq 1 ]; then
  REQ_SHA=$(python3 -c "import hashlib,pathlib; print(hashlib.sha256(pathlib.Path('requirements.txt').read_bytes()).hexdigest())")
  echo "=============================================================================="
  echo "  QIDI Fleet Control - Local Dependency Setup"
  echo "=============================================================================="
  echo ""
  echo "Source: Official Python Package Index (https://pypi.org)"
  echo "Target: Isolated local folder $(pwd)/.venv"
  echo "        (Nothing is modified in your system Python installation.)"
  echo ""
  echo "Mandatory packages from requirements.txt (pinned versions):"
  echo "------------------------------------------------------------------------------"
  cat requirements.txt
  echo "------------------------------------------------------------------------------"
  echo "requirements.txt SHA-256: ${REQ_SHA}"
  echo ""
  echo "Note: pip will also install standard transitive dependencies (e.g. starlette,"
  echo "pydantic, anyio) from https://pypi.org and verify each wheel checksum."
  echo ""
  read -r -p "Proceed with installing these packages into local .venv? [y/N]: " CONFIRM
  if [[ ! "${CONFIRM}" =~ ^[Yy]([Ee][Ss])?$ ]]; then
    echo ""
    echo "[INFO] Installation cancelled by user. No packages were downloaded."
    echo "[INFO] You can inspect requirements.txt or run via Docker Compose instead."
    exit 0
  fi

  if [ ! -x ".venv/bin/pip" ]; then
    rm -rf .venv
    echo ""
    echo "[1/2] Creating isolated virtual environment in .venv..."
    if ! python3 -m venv .venv; then
      echo "[ERROR] Failed to create .venv. On Debian/Ubuntu install: sudo apt install python3-venv"
      rm -rf .venv
      exit 1
    fi
  fi

  echo ""
  echo "[2/2] Installing packages from https://pypi.org into .venv..."
  .venv/bin/pip install -r requirements.txt
  cp requirements.txt .venv/.installed_requirements.txt
  echo ""
fi

PORT=8080
BIND_HOST=127.0.0.1
if [ -f ".env" ]; then
  ENV_PORT=$(grep -E '^PANEL_PORT=' .env | tail -n 1 | cut -d '=' -f2 | tr -d '\r' || true)
  ENV_HOST=$(grep -E '^BIND_HOST=' .env | tail -n 1 | cut -d '=' -f2 | tr -d '\r' || true)
  [ -n "${ENV_PORT}" ] && PORT="${ENV_PORT}"
  [ -n "${ENV_HOST}" ] && BIND_HOST="${ENV_HOST}"
fi

echo "[INFO] Starting QIDI Fleet Control on http://${BIND_HOST}:${PORT}"
echo "[INFO] Open that address in your browser to configure your printers via Settings."
echo "[INFO] Press Ctrl+C to stop."
exec .venv/bin/uvicorn app:app --host "${BIND_HOST}" --port "${PORT}"
