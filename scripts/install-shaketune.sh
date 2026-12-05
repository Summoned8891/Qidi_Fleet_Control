#!/usr/bin/env bash
# ==============================================================================
# Klippain Shake&Tune Helper Installer (for QIDI / Klipper Printers)
# ==============================================================================
# Run this script ON THE PRINTER over SSH (e.g. ssh mks@<PRINTER_IP>).
#
# DISCLAIMER:
# - Installs the third-party community plugin: https://github.com/Frix-x/klippain-shaketune
# - Always back up your printer_data/config directory before installing.
# - QIDI Q2 boards have ~487 MB RAM. Keep MAX_FREQ <= 150 Hz when running tests
#   to avoid out-of-memory (OOM) freezes!
# - Use at your own risk.
# ==============================================================================

set -euo pipefail

echo "============================================================"
echo "  Klippain Shake&Tune Installer Helper"
echo "============================================================"
echo ""
echo "IMPORTANT SAFETY NOTES:"
echo "  1. This script must be run directly on your Klipper printer via SSH."
echo "  2. Do NOT run while a print is in progress."
echo "  3. QIDI Q2 has ~487 MB RAM: after installation, always keep MAX_FREQ <= 150."
echo ""

CONFIG_DIR="${HOME}/printer_data/config"
if [ ! -d "${CONFIG_DIR}" ]; then
  echo "[WARN] ${CONFIG_DIR} was not found."
  echo "       Are you running this script on your printer (via SSH)?"
  read -r -p "Continue anyway? (y/N): " confirm
  if [[ ! "${confirm}" =~ ^[Yy]$ ]]; then
    echo "Aborted."
    exit 1
  fi
else
  BACKUP_FILE="${HOME}/printer_config_backup_$(date +%Y%m%d_%H%M%S).tar.gz"
  echo "[1/3] Creating config backup: ${BACKUP_FILE}"
  tar -czf "${BACKUP_FILE}" -C "${HOME}/printer_data" config
  echo "      Backup saved."
fi

echo ""
echo "[2/3] Launching official Klippain Shake&Tune installer..."
echo "      Source: https://github.com/Frix-x/klippain-shaketune"
echo ""
read -r -p "Proceed with official installer? (y/N): " proceed
if [[ ! "${proceed}" =~ ^[Yy]$ ]]; then
  echo "Aborted."
  exit 0
fi

wget -O - https://raw.githubusercontent.com/Frix-x/klippain-shaketune/main/install.sh | bash

echo ""
echo "[3/3] Post-install checklist:"
echo "  1. Verify [shaketune] is present in ${CONFIG_DIR}/printer.cfg"
echo "     Example:"
echo "       [shaketune]"
echo "       result_folder: ~/printer_data/config/ShakeTune_results"
echo "       number_of_results_to_keep: 5"
echo "       keep_raw_data: False"
echo "  2. Restart Klipper & Moonraker."
echo "  3. Refresh QIDI Fleet Control -> Calibration & Motion -> Shake&Tune."
echo "     The Shake&Tune controls will automatically unlock once detected."
