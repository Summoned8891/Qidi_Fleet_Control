# QIDI Fleet Control

A lightweight, self-hosted **Klipper / Moonraker fleet dashboard** built for **QIDI Q2** (and other Klipper/Moonraker 3D printers), with native support for **QIDI Box**, **Spoolman**, **go2rtc** camera offloading, **3D Bed Mesh**, **Shake&Tune** auto-detection, **live system & temperature charts**, and **timelapse archiving**.

Configure everything **directly in your browser** (no Python setup scripts required). Run it via **Docker Compose** (recommended, prebuilt multi-arch images on GHCR) or locally on **Windows / macOS / Linux** without Docker.

![QIDI Fleet Control Dashboard](docs/screenshots/dashboard-fleet.png)

---

## Screenshots

| Interactive 3D Bed Mesh & Calibration | Browser-Based Fleet Setup & Settings |
| :---: | :---: |
| ![3D Bed Mesh](docs/screenshots/calibration-bedmesh.png) | ![Fleet Setup & Settings](docs/screenshots/settings-setup.png) |

---

## Table of Contents

- [Important Disclaimers & Safety Warnings](#important-disclaimers--safety-warnings)
- [Transparency: What This App Touches](#transparency-what-this-app-touches)
- [Features](#features)
- [Prerequisites & Preparation](#prerequisites--preparation)
- [Quick Start — Option A: Docker Compose (Recommended)](#quick-start--option-a-docker-compose-recommended)
- [Quick Start — Option B: Localhost on Your PC (No Docker)](#quick-start--option-b-localhost-on-your-pc-no-docker)
- [Spoolman Integration (Bundled vs. Existing vs. Disabled)](#spoolman-integration-bundled-vs-existing-vs-disabled)
- [Optional: Installing Klippain Shake&Tune](#optional-installing-klippain-shaketune)
- [Optional: On-Demand Printer Process Inspection (SSH)](#optional-on-demand-printer-process-inspection-ssh)
- [Configuration Reference](#configuration-reference)
- [Troubleshooting & FAQ](#troubleshooting--faq)
- [License](#license)

---

## Important Disclaimers & Safety Warnings

> [!CAUTION]
> **Read carefully before using this software with physical 3D printers:**
>
> 1. **Unofficial Community Project:** QIDI Fleet Control is an independent open-source project and is **not affiliated with, endorsed by, or supported by QIDI Tech, Klipper, Moonraker, Spoolman, or Klippain**.
> 2. **Physical Hardware & Fire Safety:** This panel sends live G-code commands to your printers (homing, axis jogging, bed mesh probing, QIDI Box heater presets, cancelling prints, and Emergency Stop). Always verify the build plate is clear before running motion or calibration routines, and **never leave heating printers unattended** without proper safety precautions.
> 3. **Network Security — DO NOT Expose Directly to the Public Internet:** QIDI Fleet Control and Moonraker have **no built-in login/authentication**. Run this dashboard **only on your trusted local network (LAN)** or access it remotely through a private VPN such as **WireGuard** or **Tailscale**. Do **not** port-forward port `8080`, `7125`, `7912`, or `1984` to the public internet.
> 4. **QIDI Q2 Low-RAM Warning (~487 MB RAM):** QIDI Q2 mainboards have limited RAM. When running **Shake&Tune**, always keep `FREQ_END <= 150 Hz` (enforced by this panel) and avoid running heavy tasks while printing.
> 5. **Back Up Your Printer Configs First:** Before editing `moonraker.conf` or `printer.cfg` (for Spoolman or Shake&Tune), always download a backup copy of your printer's `config/` folder from Fluidd.
> 6. **Timelapse Deletion Flag:** `TIMELAPSE_DELETE_SOURCE` is `false` by default (copy-only). Only enable source deletion after verifying that timelapses are safely archived in your storage directory.
> 7. **Use at Your Own Risk:** Provided "AS IS" under the MIT License without warranty of any kind.

---

## Transparency: What This App Touches

- **Zero telemetry, zero analytics, zero cloud connections.** The frontend loads no external CDNs, scripts, or web fonts.
- **Outbound connections go strictly to the IPs you configure:** your printers' Moonraker API (`:7125`), camera streams, and optionally your Spoolman server (`:7912`).
- **All settings are stored in plain JSON** inside `./config/printers.json` and `./config/settings.json` — inspect or edit them anytime.
- **Built-in CSRF protection:** all `POST` API endpoints require the `X-Fleet-Control: 1` header and same-origin verification so malicious websites in other browser tabs cannot trigger E-Stop or Cancel on your LAN.
- **Localhost mode binds to `127.0.0.1` by default** (no Windows Firewall prompt, accessible only from your own PC unless you explicitly set `BIND_HOST=0.0.0.0`).
- **Docker images are built publicly via GitHub Actions** ([`.github/workflows/docker-publish.yml`](.github/workflows/docker-publish.yml)) and run as a non-root user (`appuser`).

---

## Features

- **In-Browser Fleet Setup & Settings UI:** Add or edit printers by IP, test Moonraker connectivity with one click, toggle camera mode, Spoolman, and timelapse archiving — applied live without restarting.
- **Multi-Printer Fleet Overview:** Monitor 1 to 20+ Klipper/Moonraker printers on a single responsive dashboard (desktop & mobile friendly).
- **Live Print Control:** Progress bar, elapsed time, ETA, nozzle/bed/chamber/QIDI Box temperatures, Pause, Resume, Cancel Print (with confirmation), and Emergency Stop (with confirmation).
- **QIDI Box Visual Rack & Filament Sync:**
  - Displays humidity, box temperature, drying status, and all 4 spool slots with color swatches.
  - Built-in QIDI Box heater presets (`OFF`, `45°C`, `55°C`, `65°C`).
  - Click any slot to link a **Spoolman** spool — automatically writes validated slot color and OrcaSlicer filament ID, and syncs Moonraker's active `spool_id` when the loaded slot changes.
- **Light & Fan Controls:** Toggle chamber light (`caselight`) and adjust Part, Aux, and Chamber fans via sliders or quick toggles.
- **Dual Camera Modes:**
  - **Direct mode (default):** Streams MJPEG directly from each printer's webcam endpoint — zero extra services required.
  - **go2rtc mode (optional Docker profile):** Offloads MJPEG streams from your printers and re-streams via WebRTC/MSE/MJPEG to save printer CPU & RAM.
  - Cameras start **paused by default** to save bandwidth and printer CPU; toggle with one click.
- **Calibration & Motion Page (`/printer/{id}`):**
  - Toolhead coordinates, Homing (`G28`, X/Y, Z), Motors Off (`M84`), and safe X/Y/Z jogging (`SAVE_GCODE_STATE` / `RESTORE_GCODE_STATE`, blocked while printing or unhomed).
  - **Interactive 3D Bed Mesh Viewer:** Drag-to-rotate 3D surface rendered on Canvas, profile switcher, `BED_MESH_CALIBRATE`, `BED_MESH_CLEAR`, and `SAVE_CONFIG`.
  - **Shake&Tune Auto-Detection:** Queries Moonraker's registered G-code commands. If Shake&Tune is installed, unlocks Input Shaper, CoreXY Belts (`FREQ_END <= 150 Hz`), and Vibrations runners plus a chart gallery with lightbox. If not installed, controls are **gracefully greyed out** with setup guidance.
- **System & Resource Monitoring (Collapsible):**
  - Cross-platform host telemetry (CPU, RAM, disk usage, network RX/TX, top processes — works on Linux, Windows, and macOS).
  - Per-printer telemetry via Moonraker `/machine/proc_stats` (CPU, per-core load, RAM, Moonraker usage, SoC temp, uptime, network) + optional on-demand SSH process list.
- **Live 1-Hour Temperature History Charts (Collapsible):** Nozzle, Bed, Chamber, and QIDI Box curves per printer.
- **Automatic Timelapse Archiving (Collapsible, Optional):** Periodically copies `.mp4`/`.mkv`/`.webm` timelapses from each printer to local storage.
- **Connection Speed & Latency Test:** Built-in ping/jitter/download/upload test between your browser and the Fleet Control host.
- **8 Built-In UI Themes:** Midnight Slate, Workshop Carbon, Industrial CNC, Neon Cyberdeck, Nordic Frost, Tactical Olive, Clean Daylight, and CRT Terminal.

---

## Prerequisites & Preparation

1. **Assign Static IP Addresses to Your Printers:**
   Create a **DHCP reservation** (static IP) on your router for each printer (e.g. `192.168.1.51`, `192.168.1.52`) so their addresses do not change after a reboot.
2. **Verify Moonraker & Fluidd Reachability:**
   Confirm you can reach each printer from the machine running the dashboard:
   - QIDI Q2 defaults: Fluidd on `http://<PRINTER_IP>:10088`, Moonraker API on `http://<PRINTER_IP>:7125`.
   - Standard Klipper/Mainsail/Fluidd: Web UI on port `80`, Moonraker on port `7125`.

---

## Quick Start — Option A: Docker Compose (Recommended)

Works on any Linux server, Raspberry Pi (ARM64), NAS, or PC with [Docker](https://docs.docker.com/get-docker/). No Python or `git` required.

1. Download [`docker-compose.yml`](docker-compose.yml) into an empty folder (or clone this repo):
   ```bash
   mkdir qidi-fleet-control && cd qidi-fleet-control
   curl -fsSLO https://raw.githubusercontent.com/Summoned8891/Qidi_Fleet_Control/main/docker-compose.yml
   ```
2. Start the dashboard:
   ```bash
   # Core dashboard only (direct cameras, no Spoolman)
   docker compose up -d

   # OR include bundled go2rtc + Spoolman:
   docker compose --profile go2rtc --profile spoolman up -d
   ```
3. Open **`http://localhost:8080`** (or `http://<SERVER_IP>:8080`), click **Configure Fleet Now** (or **Settings**), enter your printer IP(s), click **Test Connection**, and hit **Save & Apply**.

> [!TIP]
> **Building locally instead of pulling from GHCR:** clone the repo and run `docker compose up -d --build`.
>
> **Linux physical host metrics (CPU, RAM, thermals, disk):** add the optional override file:
> ```bash
> docker compose -f docker-compose.yml -f docker-compose.linux-host.yml up -d
> ```

---

## Quick Start — Option B: Localhost on Your PC (No Docker)

Don't have a homelab server or Docker? You can run QIDI Fleet Control directly from source on **Windows, macOS, or Linux** with **Python 3.10+**.

### Standard Manual Launch (Recommended for Transparency)

```bash
git clone https://github.com/Summoned8891/Qidi_Fleet_Control.git
cd Qidi_Fleet_Control

python -m venv .venv
# Windows PowerShell: .\.venv\Scripts\Activate.ps1
# Linux / macOS:      source .venv/bin/activate

pip install -r requirements.txt
uvicorn app:app --host 127.0.0.1 --port 8080
```

Then open **`http://127.0.0.1:8080`** in your browser and add your printers in **Settings**.

*(Convenience launchers `start.bat` for Windows and `start.sh` for Linux/macOS are also included — they simply run the exact commands above and bind to `127.0.0.1:8080`.)*

---

## Spoolman Integration (Bundled vs. Existing vs. Disabled)

QIDI Fleet Control supports three Spoolman setups — switchable anytime in the **Settings** modal:

1. **Bundled Spoolman (Docker):**
   - Start with `docker compose --profile spoolman up -d` (Spoolman UI runs on port `7912`).
   - In **Settings -> Spoolman Internal URL**, enter `http://spoolman:8000` (leave Browser URL blank to auto-link `http://<host>:7912`).
2. **Existing Spoolman Server:**
   - In **Settings -> Spoolman Internal URL**, enter your existing server's LAN URL (e.g. `http://192.168.1.10:7912`) and optionally set the same value in **Spoolman Browser URL**.
   - *(Note: if running inside Docker, use the host's LAN IP or `host.docker.internal:7912`, not `localhost`.)*
3. **Disabled:**
   - Leave **Spoolman Internal URL** empty. The Spoolman header link and spool bars stay cleanly hidden, and QIDI Box slots remain visible in read-only mode.

### Configuring Moonraker on Your Printers for Spoolman

Open **Fluidd -> Configuration -> `moonraker.conf`** on each printer and add (see [`examples/moonraker-spoolman.conf`](examples/moonraker-spoolman.conf)):

```ini
[spoolman]
server: http://<SPOOLMAN_HOST_IP>:7912
sync_rate: 5
```

Save and restart Moonraker. Clicking any **QIDI Box** slot in QIDI Fleet Control will now let you assign a Spoolman spool (syncing color, material, optional `orca_id` extra field, and active spool tracking).

---

## Optional: Installing Klippain Shake&Tune

If Shake&Tune is **not** installed on a printer, QIDI Fleet Control detects this via Moonraker and **greys out** the Shake&Tune buttons on `/printer/{id}` while showing an informational banner.

To install the official [Klippain Shake&Tune](https://github.com/Frix-x/klippain-shaketune) plugin on your printer over SSH:

1. Copy [`scripts/install-shaketune.sh`](scripts/install-shaketune.sh) to the printer and run it:
   ```bash
   scp scripts/install-shaketune.sh mks@<PRINTER_IP>:~/
   ssh mks@<PRINTER_IP>
   chmod +x ~/install-shaketune.sh
   ./install-shaketune.sh
   ```
2. The script creates a `.tar.gz` backup of `~/printer_data/config` before invoking the official Klippain Shake&Tune installer (`Frix-x/klippain-shaketune`).
3. Verify `[shaketune]` is in `printer.cfg`, restart Klipper & Moonraker, and refresh `/printer/{id}` — the controls unlock automatically.

> [!WARNING]
> Compatibility with custom vendor Klipper forks (including QIDI firmware updates) depends on upstream Klippain Shake&Tune. Always keep a config backup and keep `FREQ_END <= 150 Hz` on 487 MB RAM boards.

---

## Optional: On-Demand Printer Process Inspection (SSH)

Inside **System & Resource Monitoring**, each printer card has a **Show Processes** button that runs `ps -eo pid,rss,%cpu,comm --sort=-rss | head -n 10` on demand over SSH.

1. Generate an SSH key on the Fleet Control host: `ssh-keygen -t ed25519`
2. Authorize it on each printer: `ssh-copy-id mks@<PRINTER_IP>`
3. In Docker on Linux, uncomment the SSH key mount in `docker-compose.linux-host.yml`. On localhost, `~/.ssh/id_ed25519` (or `SSH_KEY_PATH`) is used automatically.

Everything else in the dashboard works normally without SSH keys.

---

## Configuration Reference

Settings saved via the browser **Settings** UI are persisted to `./config/printers.json` and `./config/settings.json`. You can also pre-populate them manually using [`printers.example.json`](printers.example.json) and [`.env.example`](.env.example).

| Variable (`.env`) | Default | Description |
| --- | --- | --- |
| `PANEL_PORT` | `8080` | HTTP port for the dashboard |
| `BIND_HOST` | `127.0.0.1` | Bind address for local scripts (`start.bat` / `start.sh`) |
| `CAMERA_MODE` | `direct` | `direct` (MJPEG from printer) or `go2rtc` (WebRTC/MSE offload) |
| `SPOOLMAN_URL` | *(empty)* | Backend URL to Spoolman (`http://spoolman:8000` when bundled, or `http://<IP>:7912`) |
| `SPOOLMAN_PUBLIC_PORT` | `7912` | Public port used for the Spoolman header link |
| `SPOOLMAN_PUBLIC_URL` | *(empty)* | Optional full browser URL override for Spoolman |
| `GO2RTC_PUBLIC_PORT` | `1984` | Public port for go2rtc streams |
| `TIMELAPSE_ENABLED` | `true` | Enable periodic `.mp4`/`.mkv`/`.webm` archiving from Moonraker |
| `TIMELAPSE_DELETE_SOURCE` | `false` | Delete timelapse from printer after verified copy (keep `false` until verified) |
| `COMPOSE_PROFILES` | *(empty)* | Optional Docker profiles (`go2rtc`, `spoolman`, or `go2rtc,spoolman`) |

---

## Troubleshooting & FAQ

- **Printer shows `OFFLINE`:**
  - Verify Moonraker is reachable from the Fleet Control host: open `http://<PRINTER_IP>:7125/printer/info` in a browser or click **Test Connection** inside **Settings**.
- **Cameras don't load in `go2rtc` mode:**
  - Ensure `go2rtc` was started with `--profile go2rtc` and that `config/go2rtc/go2rtc.yaml` was generated (clicking **Save & Apply** in Settings automatically writes it).
  - If accessing over HTTPS via a reverse proxy (Caddy/Nginx), proxy `/go2rtc/*` to `http://localhost:1984`.
- **Can I use this with non-QIDI Klipper printers (Voron, RatRig, Creality/Ender with Klipper, etc.)?**
  - Yes! All standard Moonraker/Klipper features (status, temperatures, fans, pause/resume/cancel/E-stop, homing/jogging, 3D bed mesh, Shake&Tune, Spoolman, telemetry, timelapses) work with any Moonraker printer. QIDI Box sections simply remain hidden when `box_extras` is not present.

---

## License

This project is licensed under the [MIT License](LICENSE).
