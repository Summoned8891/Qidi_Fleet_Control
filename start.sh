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

if [ ! -x ".venv/bin/pip" ]; then
  rm -rf .venv
  echo "[INFO] Creating Python virtual environment in .venv..."
  if ! python3 -m venv .venv; then
    echo "[ERROR] Failed to create .venv. On Debian/Ubuntu install: sudo apt install python3-venv"
    rm -rf .venv
    exit 1
  fi
fi

echo "[INFO] Installing / verifying dependencies..."
.venv/bin/pip install -q -r requirements.txt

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
